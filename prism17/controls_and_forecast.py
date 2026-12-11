"""Automated controls, A/E variance analysis and unit-cost forecast.

Controls (each returns a :class:`ControlResult`):

* **Reconciliation** - allocated total equals raw GL total to the cent; bucket
  totals equal the ledger; groups of contracts carry exactly the attributable cost.
* **Driver staleness** - a hybrid key whose study is older than 180 days at the
  close date raises an alert.
* **Drift** - a hybrid key whose attributable share (acquisition + maintenance)
  rises by more than 3 points quarter on quarter raises an "expense stuffing" alert.

Three-way A/E decomposition, for each attributable bucket (the volume measure is
new business for acquisition and policies in force for maintenance):

    E      expected cost: plan amounts through the engine with plan keys
    u_E    expected unit cost = E / V_plan
    A_pk   actual GL through the engine with *plan* keys
    A      actual GL through the engine with actual keys

    volume variance      = (V_actual - V_plan) * u_E       (rounded to the cent)
    allocation drift     = A - A_pk
    unit-cost variance   = A_pk - E - volume variance
    total                = A - E  (holds exactly by construction)

Sign convention: positive = actual cost above expected (adverse).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal

import pandas as pd

from .allocator import ZERO, AllocationResult, allocate_month, keys_for_month, plan_as_gl
from .config import CENT, SUPPORT_ORDER, DRIFT_THRESHOLD_QOQ, DRIVER_STALENESS_DAYS, Bucket
from .schemas import month_end


@dataclass
class ControlResult:
    control: str
    status: str        # "pass" | "fail" | "alert"
    subject: str
    detail: str
    value: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- #
# Reconciliation
# --------------------------------------------------------------------------- #
def reconcile(result: AllocationResult) -> list[ControlResult]:
    allocated = sum(result.ledger["amount"], ZERO)
    buckets = result.bucket_totals()
    groups_acq = sum(result.groups["acquisition"], ZERO)
    groups_maint = sum(result.groups["maintenance"], ZERO)
    # cost leaving the support layer (flows between support centres, e.g. FAC -> HR, are internal)
    stage1_out = sum(result.stage1.loc[~result.stage1["receiver"].isin(SUPPORT_ORDER), "amount"], ZERO)

    checks = [
        ("allocated_vs_gl", allocated - result.gl_total, f"allocated {allocated} vs GL {result.gl_total}"),
        ("buckets_vs_allocated", sum(buckets.values(), ZERO) - allocated, "bucket totals vs allocated"),
        ("groups_vs_acquisition", groups_acq - buckets[Bucket.ATTR_ACQ], "groups of contracts vs acquisition bucket"),
        ("groups_vs_maintenance", groups_maint - buckets[Bucket.ATTR_MAINT], "groups of contracts vs maintenance bucket"),
    ]
    out = [ControlResult(f"reconciliation.{name}", "pass" if diff == 0 else "fail", "ALL", detail, str(diff))
           for name, diff, detail in checks]
    support_in = result.meta["support_cost"]
    diff = stage1_out - support_in
    out.append(ControlResult("reconciliation.stage1_cascade", "pass" if diff == 0 else "fail", "FAC,HR",
                             f"cascaded {stage1_out} vs support GL {support_in}", str(diff)))
    return out


# --------------------------------------------------------------------------- #
# Key governance alerts
# --------------------------------------------------------------------------- #
def staleness_alerts(keys: pd.DataFrame, month: str) -> list[ControlResult]:
    close = month_end(month)
    out = []
    for cc, row in keys_for_month(keys, month).iterrows():
        age = (close - date.fromisoformat(row["study_date"])).days
        status = "alert" if age > DRIVER_STALENESS_DAYS else "pass"
        out.append(ControlResult("driver_staleness", status, cc,
                                 f"{row['basis']} dated {row['study_date']} is {age} days old "
                                 f"(limit {DRIVER_STALENESS_DAYS})", str(age)))
    return out


def _prior_quarter_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7]) - 3
    if m <= 0:
        y, m = y - 1, m + 12
    return f"{y}-{m:02d}"


def drift_alerts(keys: pd.DataFrame, month: str) -> list[ControlResult]:
    now = keys_for_month(keys, month)
    prev = keys_for_month(keys, _prior_quarter_month(month))
    out = []
    for cc, row in now.iterrows():
        attr_now = Decimal(row["attributable_acquisition"]) + Decimal(row["attributable_maintenance"])
        if cc not in prev.index:
            out.append(ControlResult("key_drift_qoq", "pass", cc, "no prior-quarter key to compare", ""))
            continue
        p = prev.loc[cc]
        attr_prev = Decimal(p["attributable_acquisition"]) + Decimal(p["attributable_maintenance"])
        delta = attr_now - attr_prev
        status = "alert" if delta > DRIFT_THRESHOLD_QOQ else "pass"
        out.append(ControlResult("key_drift_qoq", status, cc,
                                 f"attributable share {attr_prev} -> {attr_now} ({delta:+}) vs limit "
                                 f"+{DRIFT_THRESHOLD_QOQ}", str(delta)))
    return out


# --------------------------------------------------------------------------- #
# A/E variance
# --------------------------------------------------------------------------- #
VOLUME_MEASURE = {Bucket.ATTR_ACQ: ("plan_new_business", "new_business"),
                  Bucket.ATTR_MAINT: ("plan_policies_in_force", "policies_in_force")}


def ae_variance(actual: AllocationResult, actual_plan_keys: AllocationResult, expected: AllocationResult,
                portfolio: pd.DataFrame, month: str) -> pd.DataFrame:
    pf = portfolio[portfolio["month"] == month]
    a_tot, apk_tot, e_tot = actual.bucket_totals(), actual_plan_keys.bucket_totals(), expected.bucket_totals()
    rows = []
    for bucket, (plan_col, act_col) in VOLUME_MEASURE.items():
        v_plan = sum(int(v) for v in pf[plan_col])
        v_act = sum(int(v) for v in pf[act_col])
        e, apk, a = e_tot[bucket], apk_tot[bucket], a_tot[bucket]
        u_e = e / v_plan if v_plan else Decimal(0)
        volume = ((v_act - v_plan) * u_e).quantize(CENT)
        drift = a - apk
        unit = apk - e - volume
        rows.append({
            "month": month, "bucket": bucket.value, "volume_plan": v_plan, "volume_actual": v_act,
            "expected": e, "actual": a, "expected_unit_cost": u_e.quantize(Decimal("0.0001")),
            "actual_unit_cost": (a / v_act).quantize(Decimal("0.0001")) if v_act else Decimal(0),
            "volume_variance": volume, "unit_cost_variance": unit, "allocation_drift": drift,
            "total_variance": a - e,
        })
    return pd.DataFrame(rows)


def run_ae(inputs, keys_actual, keys_plan, month: str,
           overrides: dict[str, str] | None = None) -> tuple[AllocationResult, pd.DataFrame]:
    """Run the three engine passes A, A_pk and E for one month and decompose.

    Approved reclassifications apply to both actual passes, so the drift component
    still isolates the effect of the keys alone."""
    actual = allocate_month(inputs.gl_trial_balance, inputs.support_drivers, keys_actual, inputs.portfolio, month,
                            overrides=overrides)
    actual_pk = allocate_month(inputs.gl_trial_balance, inputs.support_drivers, keys_plan, inputs.portfolio, month,
                               overrides=overrides)
    expected = allocate_month(plan_as_gl(inputs.plan, month), inputs.support_drivers, keys_plan,
                              inputs.portfolio, month, apply_fallback=False)
    return actual, ae_variance(actual, actual_pk, expected, inputs.portfolio, month)


# --------------------------------------------------------------------------- #
# Forecast
# --------------------------------------------------------------------------- #
def rolling_forecast(history: pd.DataFrame, month: str, annual_inflation: Decimal = Decimal("0.02"),
                     quarters: int = 4) -> pd.DataFrame:
    """Project the maintenance unit cost (per policy per month) four quarters ahead.

    ``history`` is the variance table for every month closed so far. The base is
    the average actual unit cost of the last three closed months, so a one-off
    month does not swing the projection; it is then inflated quarterly.
    """
    h = history[(history["bucket"] == Bucket.ATTR_MAINT.value) & (history["month"] <= month)].sort_values("month")
    last3 = h.tail(3)
    base = (sum(last3["actual"], ZERO) / sum(last3["volume_actual"])) if len(last3) else Decimal(0)
    y, m = int(month[:4]), int(month[5:7])
    q_now = (m - 1) // 3 + 1
    rows = []
    for k in range(1, quarters + 1):
        q = q_now + k
        yy, qq = y + (q - 1) // 4, (q - 1) % 4 + 1
        factor = (1 + annual_inflation) ** (Decimal(k) / 4)
        rows.append({"as_of": month, "quarter": f"{yy}-Q{qq}", "base_unit_cost": base.quantize(Decimal("0.0001")),
                     "inflation_factor": factor.quantize(Decimal("0.000001")),
                     "forecast_unit_cost": (base * factor).quantize(Decimal("0.0001")),
                     "months_in_base": len(last3)})
    return pd.DataFrame(rows)
