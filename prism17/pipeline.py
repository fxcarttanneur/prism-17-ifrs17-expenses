"""Monthly close: validate -> allocate -> control -> analyse -> forecast -> write the Audit Pack.

    python -m prism17.pipeline --data data/synthetic --month 2026-09 --out output
    python -m prism17.pipeline --data data/synthetic --year 2026 --out output   # all 12 months

Each month gets a folder ``output/<month>/`` holding:

    allocation_ledger.csv        every posting's split, with the rule applied
    bucket_by_cost_center.csv    cost centre x IFRS 17 bucket
    groups_of_contracts.csv      attributable cost by product x cohort x profitability group
    stage1_cascade.csv           Facilities and HR step-down flows
    exceptions.json              postings sent to P&L by the conservative default rule
    controls.json                reconciliation, staleness and drift results
    variance.csv                 three-way A/E decomposition
    forecast.csv                 rolling four-quarter maintenance unit-cost forecast
    run_manifest.json            status, totals, input hashes

A failed reconciliation stops the run (exit code 2): no Audit Pack is written for
a ledger that does not balance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd

from . import __version__
from .allocator import keys_as_shares, keys_for_month, plan_keys
from .config import Bucket
from .controls_and_forecast import drift_alerts, reconcile, rolling_forecast, run_ae, staleness_alerts
from .schemas import load_inputs, validate_inputs


class ReconciliationError(Exception):
    pass


def _write_csv(df: pd.DataFrame, path: Path) -> None:
    df.to_csv(path, index=True if df.index.name else False, lineterminator="\n")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def locked_overrides(out_dir: Path, month: str) -> dict[str, str] | None:
    """Reclassifications a controller approved when ``month`` was locked, if it was."""
    lock = out_dir / month / "final" / "lock_manifest.json"
    if not lock.exists():
        return None
    decisions = json.loads(lock.read_text()).get("decisions", {})
    return {pid: d for pid, d in decisions.items() if d != Bucket.NON_ATTR.value} or None


def close_month(data_dir: Path, month: str, out_dir: Path, inputs=None,
                overrides: dict[str, str] | None = None, folder: Path | None = None) -> dict:
    """Close one month. ``overrides`` are approved reclassifications (see prism17.lock);
    ``folder`` overrides where the Audit Pack is written (default ``out_dir/<month>``)."""
    inputs = inputs or load_inputs(data_dir)
    validate_inputs(inputs, month)

    year = int(month[:4])
    pk = plan_keys(inputs.attribution_keys, year)

    # A/E for every month closed so far this year (needed for the forecast base)
    history = []
    result = None
    for m in sorted(inputs.gl_trial_balance["month"].unique()):
        if not (m.startswith(str(year)) and m <= month):
            continue
        ka = keys_as_shares(keys_for_month(inputs.attribution_keys, m))
        res, var = run_ae(inputs, ka, pk, m, overrides if m == month else locked_overrides(out_dir, m))
        history.append(var)
        if m == month:
            result = res
    variance_hist = pd.concat(history, ignore_index=True)
    variance = variance_hist[variance_hist["month"] == month]

    controls = reconcile(result) + staleness_alerts(inputs.attribution_keys, month) + drift_alerts(
        inputs.attribution_keys, month)
    failed = [c for c in controls if c.status == "fail"]
    if failed:
        raise ReconciliationError("; ".join(f"{c.control}: {c.detail} (diff {c.value})" for c in failed))

    forecast = rolling_forecast(variance_hist, month)

    folder = folder or (out_dir / month)
    folder.mkdir(parents=True, exist_ok=True)
    _write_csv(result.ledger, folder / "allocation_ledger.csv")
    _write_csv(result.bucket_by_cc, folder / "bucket_by_cost_center.csv")
    _write_csv(result.groups, folder / "groups_of_contracts.csv")
    _write_csv(result.stage1, folder / "stage1_cascade.csv")
    _write_csv(variance, folder / "variance.csv")
    _write_csv(forecast, folder / "forecast.csv")
    (folder / "exceptions.json").write_text(json.dumps(result.exceptions, indent=2) + "\n")
    (folder / "controls.json").write_text(json.dumps([c.to_dict() for c in controls], indent=2) + "\n")

    alerts = [c for c in controls if c.status == "alert"]
    totals = {b.value: str(v) for b, v in result.bucket_totals().items()}
    input_manifest = (inputs.source / "manifest.json") if inputs.source else None
    manifest = {
        "month": month,
        "status": "needs_review" if (alerts or result.exceptions) else "clean",
        "engine_version": __version__,
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "gl_total": str(result.gl_total),
        "bucket_totals": totals,
        "n_postings": result.meta["n_postings"],
        "n_exceptions": len(result.exceptions),
        "n_approved_reclassifications": len(overrides or {}),
        "exceptions_amount": str(sum((Decimal(e["amount"]) for e in result.exceptions), Decimal("0.00"))),
        "alerts": [f"{a.control}:{a.subject}" for a in alerts],
        "input_manifest_sha256": _sha256(input_manifest) if input_manifest and input_manifest.exists() else None,
        "outputs": {p.name: _sha256(p) for p in sorted(folder.iterdir()) if p.name != "run_manifest.json"},
    }
    (folder / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run the Prism-17 monthly IFRS 17 expense close.")
    ap.add_argument("--data", type=Path, default=Path("data/synthetic"))
    ap.add_argument("--out", type=Path, default=Path("output"))
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--month", help="YYYY-MM")
    g.add_argument("--year", type=int)
    args = ap.parse_args(argv)

    months = [args.month] if args.month else [f"{args.year}-{m:02d}" for m in range(1, 13)]
    inputs = load_inputs(args.data)
    try:
        for m in months:
            man = close_month(args.data, m, args.out, inputs)
            acq, maint, non = (Decimal(man["bucket_totals"][b.value]) for b in Bucket)
            print(f"{m}  {man['status']:12s} GL {Decimal(man['gl_total']):>14,.2f}  "
                  f"acq {acq:>13,.2f}  maint {maint:>13,.2f}  P&L {non:>13,.2f}  "
                  f"exceptions {man['n_exceptions']:>2}  alerts {', '.join(man['alerts']) or '-'}")
    except ReconciliationError as e:
        print(f"RUN STOPPED - reconciliation failed: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
