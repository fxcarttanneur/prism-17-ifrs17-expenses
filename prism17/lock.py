"""Human-in-the-loop lock: apply the controller's decisions and produce the final CSM input.

    python -m prism17.lock --pack output/2026-07 --data data/synthetic

Refuses to run while any decision is still "pending" or no approver is named.
Re-runs the full close with the approved reclassifications (all controls again,
reconciliation to the cent), writes ``<pack>/final/`` with ``csm_input.csv`` and
``lock_manifest.json``, and records each decision in the approved-mapping register
so the agent can reuse it next month. A locked month cannot be locked again.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from .agent_reviewer import CHOICES
from .config import Bucket
from .pipeline import ReconciliationError, close_month


class LockError(Exception):
    pass


def read_decisions(pack: Path) -> tuple[dict[str, str], str]:
    path = pack / "review" / "decisions.json"
    if not path.exists():
        raise LockError(f"{path} not found: run the review agent first")
    d = json.loads(path.read_text())
    approver = str(d.get("approved_by", "")).strip()
    if not approver:
        raise LockError("approved_by is empty: a named controller must approve the close")
    out, problems = {}, []
    for pid, entry in d.get("decisions", {}).items():
        decision = entry.get("decision")
        if decision == "pending":
            problems.append(f"{pid} is still pending")
        elif decision not in CHOICES:
            problems.append(f"{pid}: {decision!r} is not one of {CHOICES}")
        else:
            out[pid] = decision
    proposals_path = pack / "review" / "proposals.json"
    if proposals_path.exists():
        expected = {q["posting_id"] for q in json.loads(proposals_path.read_text())}
        given = set(d.get("decisions", {}))
        problems += [f"{pid} has no decision" for pid in sorted(expected - given)]
        problems += [f"{pid} is not one of this month's exceptions" for pid in sorted(given - expected)]
    if problems:
        raise LockError("; ".join(problems))
    return out, approver


def lock(pack: Path, data_dir: Path, register: Path) -> dict:
    final = pack / "final"
    if (final / "lock_manifest.json").exists():
        raise LockError(f"{pack.name} is already locked")
    decisions, approver = read_decisions(pack)
    month = json.loads((pack / "run_manifest.json").read_text())["month"]
    overrides = {pid: d for pid, d in decisions.items() if d != Bucket.NON_ATTR.value}

    reviewed = json.loads((pack / "run_manifest.json").read_text())
    manifest = close_month(data_dir, month, pack.parent, overrides=overrides, folder=final)
    if manifest["input_manifest_sha256"] != reviewed["input_manifest_sha256"]:
        shutil.rmtree(final)
        raise LockError("input data differ from the data the controller reviewed "
                        f"(input manifest {manifest['input_manifest_sha256']} vs {reviewed['input_manifest_sha256']})")
    (final / "csm_input.csv").write_bytes((final / "groups_of_contracts.csv").read_bytes())

    proposals = {p["posting_id"]: p for p in json.loads((pack / "review" / "proposals.json").read_text())}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    lock_manifest = {
        "month": month,
        "locked_at": now,
        "approved_by": approver,
        "decisions": decisions,
        "agent_agreement": sum(proposals[p]["proposed"] == d for p, d in decisions.items() if p in proposals),
        "reclassified": len(overrides),
        "bucket_totals": manifest["bucket_totals"],
        "gl_total": manifest["gl_total"],
        "csm_input_sha256": hashlib.sha256((final / "csm_input.csv").read_bytes()).hexdigest(),
        "run_manifest_sha256": hashlib.sha256((final / "run_manifest.json").read_bytes()).hexdigest(),
    }
    (final / "lock_manifest.json").write_text(json.dumps(lock_manifest, indent=2) + "\n")

    register.parent.mkdir(parents=True, exist_ok=True)
    new_file = not register.exists()
    with register.open("a", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        if new_file:
            w.writerow(["cost_center", "vendor", "description", "decision", "approved_by", "approved_at", "month"])
        for pid, d in decisions.items():
            p = proposals.get(pid)
            if p:
                w.writerow([p["cost_center"], p["vendor"], p["description"], d, approver, now, month])
    return lock_manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Lock a reviewed month")
    ap.add_argument("--pack", type=Path, required=True)
    ap.add_argument("--data", type=Path, default=Path("data/synthetic"))
    ap.add_argument("--register", type=Path, default=Path("governance/approved_mappings.csv"))
    ap.add_argument("--check", action="store_true", help="only validate decisions.json (used as a PR check)")
    args = ap.parse_args(argv)
    if args.check:
        try:
            decisions, approver = read_decisions(args.pack)
        except LockError as e:
            print(f"NOT READY: {e}", file=sys.stderr)
            return 1
        print(f"ready: {len(decisions)} decision(s) approved by {approver}")
        return 0
    try:
        m = lock(args.pack, args.data, args.register)
    except (LockError, ReconciliationError, ValueError) as e:
        print(f"LOCK REFUSED: {e}", file=sys.stderr)
        return 2
    print(json.dumps({k: m[k] for k in ("month", "approved_by", "reclassified", "bucket_totals")}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
