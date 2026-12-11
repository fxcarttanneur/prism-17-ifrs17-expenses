"""Q1-Q4 2026 case study for the white paper.

Runs the full monthly cycle twelve times (close -> review agent -> simulated controller
-> lock), times each stage, and runs two counterfactuals:

* **No fallback rule**: vague grey-area postings are split by the hybrid keys instead of
  going to P&L, i.e. what a mapping workbook that ignores descriptions would do.
* **Undetected key drift**: the Actuarial key shift of Q3 measured as allocation drift, and
  its illustrative effect on the maintenance unit cost used in the fulfilment cash flows.

The controller is *simulated*: it accepts the agent's recommendation when the agent
recommends a reclassification and keeps the P&L default otherwise. This isolates the
mechanics; it says nothing about how often a real controller would agree.

    python case_study/run_case_study.py            # writes docs/case_study/
"""

from __future__ import annotations

import json
import platform
import shutil
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from prism17 import agent_reviewer, lock  # noqa: E402
from prism17.allocator import allocate_month, keys_as_shares, keys_for_month, plan_keys  # noqa: E402
from prism17.config import Bucket  # noqa: E402
from prism17.controls_and_forecast import run_ae  # noqa: E402
from prism17.pipeline import close_month  # noqa: E402
from prism17.schemas import load_inputs  # noqa: E402

DATA = ROOT / "data" / "synthetic"
OUT = ROOT / "docs" / "case_study"
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]
D = Decimal
ZERO = D("0.00")

# Illustrative valuation assumptions for the unit-cost sensitivity (not from IFRS 17)
REMAINING_YEARS = 12
DISCOUNT_RATE = D("0.02")


def annuity(years: int, rate: Decimal) -> Decimal:
    v = 1 / (1 + rate)
    return sum((v ** t for t in range(1, years + 1)), D(0))


def simulated_controller(pack: Path) -> None:
    path = pack / "review" / "decisions.json"
    d = json.loads(path.read_text())
    d["approved_by"] = "Simulated controller (case study)"
    for entry in d["decisions"].values():
        entry["decision"] = entry["agent_proposal"] if entry["agent_recommendation"] == "reclassify" \
            else Bucket.NON_ATTR.value
    path.write_text(json.dumps(d, indent=2))


def run_cycle(work: Path) -> pd.DataFrame:
    inputs = load_inputs(DATA)
    register = work / "approved_mappings.csv"
    rows = []
    for m in MONTHS:
        t0 = time.perf_counter()
        man = close_month(DATA, m, work, inputs)
        t1 = time.perf_counter()
        agent = agent_reviewer.review(work / m, DATA, "offline", register)
        t2 = time.perf_counter()
        simulated_controller(work / m)
        locked = lock.lock(work / m, DATA, register)
        t3 = time.perf_counter()
        controls = json.loads((work / m / "final" / "controls.json").read_text())
        recon = [c for c in controls if c["control"].startswith("reconciliation")]
        rows.append({
            "month": m,
            "gl_total": D(man["gl_total"]),
            "acq_before": D(man["bucket_totals"]["attributable_acquisition"]),
            "maint_before": D(man["bucket_totals"]["attributable_maintenance"]),
            "pnl_before": D(man["bucket_totals"]["non_attributable"]),
            "acq_final": D(locked["bucket_totals"]["attributable_acquisition"]),
            "maint_final": D(locked["bucket_totals"]["attributable_maintenance"]),
            "pnl_final": D(locked["bucket_totals"]["non_attributable"]),
            "n_postings": man["n_postings"],
            "n_exceptions": man["n_exceptions"],
            "exceptions_amount": D(man["exceptions_amount"]),
            "agent_reclassify": agent["n_reclassify"],
            "reclassified": locked["reclassified"],
            "alerts": "; ".join(man["alerts"]),
            "recon_checks": len(recon),
            "recon_max_abs_diff": max(abs(D(c["value"])) for c in recon),
            "t_close_s": round(t1 - t0, 3),
            "t_agent_s": round(t2 - t1, 3),
            "t_lock_s": round(t3 - t2, 3),
        })
    return pd.DataFrame(rows)


def counterfactual_no_fallback() -> pd.DataFrame:
    inp = load_inputs(DATA)
    rows = []
    for m in MONTHS:
        k = keys_as_shares(keys_for_month(inp.attribution_keys, m))
        with_rule = allocate_month(inp.gl_trial_balance, inp.support_drivers, k, inp.portfolio, m).bucket_totals()
        without = allocate_month(inp.gl_trial_balance, inp.support_drivers, k, inp.portfolio, m,
                                 apply_fallback=False).bucket_totals()
        attr = lambda t: t[Bucket.ATTR_ACQ] + t[Bucket.ATTR_MAINT]  # noqa: E731
        rows.append({"month": m, "attributable_with_rule": attr(with_rule), "attributable_without_rule": attr(without),
                     "unevidenced_attributable": attr(without) - attr(with_rule)})
    return pd.DataFrame(rows)


def variance_table() -> pd.DataFrame:
    inp = load_inputs(DATA)
    pk = plan_keys(inp.attribution_keys, 2026)
    out = []
    for m in MONTHS:
        _, var = run_ae(inp, keys_as_shares(keys_for_month(inp.attribution_keys, m)), pk, m)
        out.append(var)
    return pd.concat(out, ignore_index=True)


def drift_sensitivity(var: pd.DataFrame) -> dict:
    """How much the Q3 key shift moves the maintenance unit cost, and an illustrative PV."""
    mt = var[var["bucket"] == Bucket.ATTR_MAINT.value]
    q3q4 = mt[mt["month"] >= "2026-07"]
    drift = sum(q3q4["allocation_drift"], ZERO)
    policies = sum(q3q4["volume_actual"])
    du = drift / policies  # CHF per policy per month
    year_end_if = int(mt[mt["month"] == "2026-12"]["volume_actual"].iloc[0])
    pv = du * 12 * year_end_if * annuity(REMAINING_YEARS, DISCOUNT_RATE)
    return {
        "q3_q4_maintenance_allocation_drift": str(drift.quantize(D("0.01"))),
        "unit_cost_effect_per_policy_month": str(du.quantize(D("0.0001"))),
        "year_end_policies_in_force": year_end_if,
        "illustrative_years": REMAINING_YEARS,
        "illustrative_discount_rate": str(DISCOUNT_RATE),
        "illustrative_pv_of_future_maintenance_cost_change": str(pv.quantize(D("1"))),
        "note": "Illustrative only: flat in-force, no lapses, constant unit cost. Shows the order of magnitude a "
                "4-point key change carries into the expense assumption behind the fulfilment cash flows.",
    }


# --------------------------------------------------------------------------- #
# Figures
# --------------------------------------------------------------------------- #
def fig_buckets(df: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 4.2))
    x = range(len(df))
    acq = [float(v) / 1e6 for v in df["acq_final"]]
    mnt = [float(v) / 1e6 for v in df["maint_final"]]
    pnl = [float(v) / 1e6 for v in df["pnl_final"]]
    ax.bar(x, acq, label="Attributable: acquisition", color="#2f5d8a")
    ax.bar(x, mnt, bottom=acq, label="Attributable: maintenance", color="#6f9fcf")
    ax.bar(x, pnl, bottom=[a + b for a, b in zip(acq, mnt)], label="Non-attributable (P&L)", color="#c9a227")
    ax.set_xticks(list(x), [m[5:] for m in df["month"]])
    ax.set_xlabel("2026 month")
    ax.set_ylabel("CHF million")
    ax.set_title("Monthly expenses by IFRS 17 bucket after sign-off")
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.15))
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def fig_variance(var: pd.DataFrame, path: Path) -> None:
    mt = var[var["bucket"] == Bucket.ATTR_MAINT.value].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(9, 4.2))
    x = list(range(len(mt)))
    comps = [("volume_variance", "Volume", "#7a7a7a"), ("unit_cost_variance", "Unit cost", "#2f5d8a"),
             ("allocation_drift", "Allocation drift (keys)", "#c0392b")]
    pos_base = [0.0] * len(mt)
    neg_base = [0.0] * len(mt)
    for col, label, color in comps:
        vals = [float(v) / 1e3 for v in mt[col]]
        bottoms = [pos_base[i] if v >= 0 else neg_base[i] for i, v in enumerate(vals)]
        ax.bar(x, vals, bottom=bottoms, label=label, color=color)
        for i, v in enumerate(vals):
            if v >= 0:
                pos_base[i] += v
            else:
                neg_base[i] += v
    ax.plot(x, [float(v) / 1e3 for v in mt["total_variance"]], "k_", markersize=18, label="Total A - E")
    ax.axhline(0, color="black", linewidth=0.6)
    ax.axvspan(5.5, 8.5, color="#c0392b", alpha=0.06)
    ax.text(7, ax.get_ylim()[0] * 0.92, "Q3: Actuarial key +4 points", ha="center", va="bottom", fontsize=8, color="#c0392b")
    ax.set_xticks(x, [m[5:] for m in mt["month"]])
    ax.set_xlabel("2026 month")
    ax.set_ylabel("CHF thousand (positive = adverse)")
    ax.set_title("Attributable maintenance: three-way actual vs expected")
    ax.legend(frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.15))
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def fig_runtime(df: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 3.6))
    x = list(range(len(df)))
    c, a, lk = df["t_close_s"].tolist(), df["t_agent_s"].tolist(), df["t_lock_s"].tolist()
    ax.bar(x, c, label="Close (validate, allocate, control, A/E)", color="#2f5d8a")
    ax.bar(x, a, bottom=c, label="Review agent (offline)", color="#6f9fcf")
    ax.bar(x, lk, bottom=[i + j for i, j in zip(c, a)], label="Lock after sign-off", color="#c9a227")
    ax.set_xticks(x, [m[5:] for m in df["month"]])
    ax.set_xlabel("2026 month")
    ax.set_ylabel("seconds")
    ax.set_title("Machine time per monthly cycle")
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.2), fontsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def md_table(df: pd.DataFrame, cols: list[str], money: set[str] = frozenset()) -> str:
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    body = ""
    for _, r in df[cols].iterrows():
        cells = [f"{D(str(r[c])):,.2f}" if c in money else str(r[c]) for c in cols]
        body += "| " + " | ".join(cells) + " |\n"
    return head + body


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="prism17_case_"))
    try:
        t0 = time.perf_counter()
        cycle = run_cycle(work)
        total_seconds = time.perf_counter() - t0
    finally:
        shutil.rmtree(work, ignore_errors=True)
    nofb = counterfactual_no_fallback()
    var = variance_table()
    sens = drift_sensitivity(var)

    cycle.to_csv(OUT / "monthly_cycle.csv", index=False)
    nofb.to_csv(OUT / "counterfactual_no_fallback.csv", index=False)
    var.to_csv(OUT / "variance.csv", index=False)
    fig_buckets(cycle, OUT / "fig_buckets.png")
    fig_variance(var, OUT / "fig_variance_maintenance.png")
    fig_runtime(cycle, OUT / "fig_runtime.png")

    summary = {
        "environment": {"python": platform.python_version(), "machine": platform.machine(),
                        "system": platform.system()},
        "months": len(cycle),
        "postings": int(cycle["n_postings"].sum()),
        "gl_total": str(sum(cycle["gl_total"], ZERO)),
        "total_machine_seconds_12_cycles": round(total_seconds, 2),
        "max_machine_seconds_one_cycle": round(float((cycle["t_close_s"] + cycle["t_agent_s"] + cycle["t_lock_s"]).max()), 2),
        "reconciliation_checks": int(cycle["recon_checks"].sum()) * 2,  # before and after lock
        "reconciliation_max_abs_diff": str(max(cycle["recon_max_abs_diff"])),
        "exceptions": int(cycle["n_exceptions"].sum()),
        "exceptions_amount": str(sum(cycle["exceptions_amount"], ZERO)),
        "agent_recommended_reclassifications": int(cycle["agent_reclassify"].sum()),
        "reclassified_amount": str(sum(cycle["pnl_before"] - cycle["pnl_final"], ZERO)),
        "unevidenced_attributable_without_fallback": str(sum(nofb["unevidenced_attributable"], ZERO)),
        "alerts": {m: a for m, a in zip(cycle["month"], cycle["alerts"]) if a},
        "drift_sensitivity": sens,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    md = ["# Case study results (generated)", "",
          "Produced by `python case_study/run_case_study.py`. Do not edit by hand.", "",
          "## Summary", "", "```json", json.dumps(summary, indent=2), "```", "",
          "## Monthly cycle", "",
          md_table(cycle, ["month", "gl_total", "acq_final", "maint_final", "pnl_final", "n_exceptions",
                           "reclassified", "alerts", "recon_max_abs_diff", "t_close_s", "t_agent_s", "t_lock_s"],
                   {"gl_total", "acq_final", "maint_final", "pnl_final"}),
          "## Counterfactual: no conservative fallback", "",
          md_table(nofb, list(nofb.columns), {"attributable_with_rule", "attributable_without_rule",
                                              "unevidenced_attributable"}),
          "## Three-way variance, attributable maintenance", "",
          md_table(var[var["bucket"] == Bucket.ATTR_MAINT.value],
                   ["month", "expected", "actual", "volume_variance", "unit_cost_variance", "allocation_drift",
                    "total_variance"],
                   {"expected", "actual", "volume_variance", "unit_cost_variance", "allocation_drift",
                    "total_variance"}),
          "![Buckets](fig_buckets.png)", "", "![Variance](fig_variance_maintenance.png)", "",
          "![Runtime](fig_runtime.png)", ""]
    (OUT / "RESULTS.md").write_text("\n".join(md))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
