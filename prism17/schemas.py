"""Input loading and governance guardrails.

The pipeline refuses to run (raises :class:`GovernanceError`) when an input
breaks a rule an auditor would treat as a control failure:

* a ledger amount is not an exact two-decimal figure, a posting id repeats, a
  posting sits outside its month, or a cost centre is unknown;
* a hybrid attribution key does not sum to exactly 1.00, has a share outside
  [0, 1], lacks a named owner or a sign-off timestamp, was signed off after the
  close date, or is missing / duplicated for the month being closed;
* a Stage 1 driver points back to a support centre already cascaded (which would
  break the step-down) or a support centre has nothing to allocate to.

Money and shares are parsed as :class:`decimal.Decimal` from their text form,
never through floats.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd

from .config import (
    CC_BY_CODE,
    CURRENCY,
    HYBRID_OPERATIONAL,
    ONE,
    PRODUCTS,
    PROFITABILITY_GROUPS,
    SUPPORT_ORDER,
)

AMOUNT_RE = re.compile(r"^-?\d+\.\d{2}$")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
SHARE_COLUMNS = ("attributable_acquisition", "attributable_maintenance", "non_attributable")

REQUIRED_COLUMNS = {
    "gl_trial_balance": ("posting_id", "posting_date", "month", "gl_account", "cost_center", "amount",
                         "currency", "description", "vendor"),
    "portfolio": ("month", "product", "cohort", "profitability_group", "plan_policies_in_force",
                  "policies_in_force", "plan_new_business", "new_business"),
    "plan": ("month", "cost_center", "planned_amount", "currency"),
    "support_drivers": ("month", "provider", "receiver", "basis", "value"),
    "attribution_keys": ("cost_center", "valid_from", "valid_to", *SHARE_COLUMNS, "basis", "study_date",
                         "owner", "signed_off_at"),
}


@dataclass(frozen=True)
class Breach:
    table: str
    rule: str
    detail: str

    def __str__(self) -> str:
        return f"[{self.table}] {self.rule}: {self.detail}"


class GovernanceError(Exception):
    """Raised when inputs fail a blocking guardrail. Carries every breach found."""

    def __init__(self, breaches: list[Breach]):
        self.breaches = breaches
        lines = "\n  ".join(str(b) for b in breaches[:50])
        more = f"\n  ... and {len(breaches) - 50} more" if len(breaches) > 50 else ""
        super().__init__(f"Run blocked: {len(breaches)} governance breach(es)\n  {lines}{more}")


@dataclass
class Inputs:
    gl_trial_balance: pd.DataFrame
    portfolio: pd.DataFrame
    plan: pd.DataFrame
    support_drivers: pd.DataFrame
    attribution_keys: pd.DataFrame
    source: Path | None = field(default=None)


# --------------------------------------------------------------------------- #
# Loading
# --------------------------------------------------------------------------- #
def load_inputs(folder: Path | str) -> Inputs:
    """Read every input CSV as text so amounts and shares keep their exact digits."""
    folder = Path(folder)
    frames = {}
    for name in REQUIRED_COLUMNS:
        frames[name] = pd.read_csv(folder / f"{name}.csv", dtype=str, keep_default_na=False)
    return Inputs(**frames, source=folder)


def to_decimal(text: str) -> Decimal:
    return Decimal(text)


def month_end(month: str) -> date:
    y, m = int(month[:4]), int(month[5:7])
    return date(y, m, calendar.monthrange(y, m)[1])


def _parse_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _parse_timestamp(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


# --------------------------------------------------------------------------- #
# Rules
# --------------------------------------------------------------------------- #
def _check_columns(name: str, df: pd.DataFrame) -> list[Breach]:
    missing = [c for c in REQUIRED_COLUMNS[name] if c not in df.columns]
    return [Breach(name, "missing_column", c) for c in missing]


def validate_gl(gl: pd.DataFrame) -> list[Breach]:
    t = "gl_trial_balance"
    out = _check_columns(t, gl)
    if out:
        return out
    dupes = gl.loc[gl["posting_id"].duplicated(), "posting_id"]
    out += [Breach(t, "duplicate_posting_id", p) for p in dupes]
    for r in gl.itertuples(index=False):
        if not AMOUNT_RE.match(r.amount):
            out.append(Breach(t, "amount_not_two_decimals", f"{r.posting_id}: {r.amount!r}"))
        if r.cost_center not in CC_BY_CODE:
            out.append(Breach(t, "unknown_cost_center", f"{r.posting_id}: {r.cost_center!r}"))
        if r.currency != CURRENCY:
            out.append(Breach(t, "wrong_currency", f"{r.posting_id}: {r.currency!r}"))
        if not MONTH_RE.match(r.month):
            out.append(Breach(t, "bad_month", f"{r.posting_id}: {r.month!r}"))
            continue
        d = _parse_date(r.posting_date)
        if d is None or d.strftime("%Y-%m") != r.month:
            out.append(Breach(t, "posting_outside_month", f"{r.posting_id}: {r.posting_date} not in {r.month}"))
    return out


def validate_plan(plan: pd.DataFrame) -> list[Breach]:
    t = "plan"
    out = _check_columns(t, plan)
    if out:
        return out
    for r in plan.itertuples(index=False):
        if not AMOUNT_RE.match(r.planned_amount):
            out.append(Breach(t, "amount_not_two_decimals", f"{r.month}/{r.cost_center}: {r.planned_amount!r}"))
        if r.cost_center not in CC_BY_CODE:
            out.append(Breach(t, "unknown_cost_center", f"{r.month}: {r.cost_center!r}"))
    dupes = plan[plan.duplicated(["month", "cost_center"])]
    out += [Breach(t, "duplicate_plan_line", f"{r.month}/{r.cost_center}") for r in dupes.itertuples(index=False)]
    return out


def validate_portfolio(pf: pd.DataFrame) -> list[Breach]:
    t = "portfolio"
    out = _check_columns(t, pf)
    if out:
        return out
    count_cols = ("plan_policies_in_force", "policies_in_force", "plan_new_business", "new_business")
    for r in pf.itertuples(index=False):
        key = f"{r.month}/{r.product}/{r.cohort}/{r.profitability_group}"
        if r.product not in PRODUCTS:
            out.append(Breach(t, "unknown_product", key))
        if r.profitability_group not in PROFITABILITY_GROUPS:
            out.append(Breach(t, "unknown_profitability_group", key))
        for c in count_cols:
            v = getattr(r, c)
            if not v.isdigit():
                out.append(Breach(t, "count_not_non_negative_integer", f"{key} {c}={v!r}"))
        if r.cohort.isdigit() and r.month[:4].isdigit() and int(r.cohort) > int(r.month[:4]):
            out.append(Breach(t, "cohort_in_future", key))
    dupes = pf[pf.duplicated(["month", "product", "cohort", "profitability_group"])]
    out += [Breach(t, "duplicate_group_row", f"{r.month}/{r.product}/{r.cohort}/{r.profitability_group}")
            for r in dupes.itertuples(index=False)]
    return out


def validate_support_drivers(drivers: pd.DataFrame) -> list[Breach]:
    t = "support_drivers"
    out = _check_columns(t, drivers)
    if out:
        return out
    for r in drivers.itertuples(index=False):
        key = f"{r.month}/{r.provider}->{r.receiver}"
        if r.provider not in SUPPORT_ORDER:
            out.append(Breach(t, "unknown_provider", key))
            continue
        if r.receiver not in CC_BY_CODE:
            out.append(Breach(t, "unknown_receiver", key))
        closed = SUPPORT_ORDER[: SUPPORT_ORDER.index(r.provider) + 1]
        if r.receiver in closed:
            out.append(Breach(t, "step_down_violation", f"{key}: {r.receiver} is already cascaded"))
        if not r.value.isdigit():
            out.append(Breach(t, "driver_not_non_negative_integer", f"{key}={r.value!r}"))
    numeric = drivers[drivers["value"].str.isdigit()].astype({"value": int})
    totals = numeric.groupby(["month", "provider"])["value"].sum()
    out += [Breach(t, "provider_has_no_receivers", f"{m}/{p}") for (m, p), v in totals.items() if v <= 0]
    return out


def validate_attribution_keys(keys: pd.DataFrame, close_month: str | None = None) -> list[Breach]:
    """Check every key row; if ``close_month`` is given, also check coverage for that month."""
    t = "attribution_keys"
    out = _check_columns(t, keys)
    if out:
        return out
    for r in keys.itertuples(index=False):
        key = f"{r.cost_center} {r.valid_from}..{r.valid_to}"
        if r.cost_center not in HYBRID_OPERATIONAL:
            out.append(Breach(t, "not_a_hybrid_cost_center", key))
        try:
            shares = [Decimal(getattr(r, c)) for c in SHARE_COLUMNS]
        except InvalidOperation:
            out.append(Breach(t, "share_not_numeric", key))
            continue
        if any(s < 0 or s > 1 for s in shares):
            out.append(Breach(t, "share_out_of_range", f"{key}: {shares}"))
        if sum(shares) != ONE:
            out.append(Breach(t, "shares_do_not_sum_to_one", f"{key}: sum={sum(shares)}"))
        if not r.owner.strip():
            out.append(Breach(t, "missing_owner", key))
        signed = _parse_timestamp(r.signed_off_at) if r.signed_off_at.strip() else None
        if signed is None:
            out.append(Breach(t, "missing_sign_off", key))
        vf, vt, sd = _parse_date(r.valid_from), _parse_date(r.valid_to), _parse_date(r.study_date)
        if vf is None or vt is None or vf > vt:
            out.append(Breach(t, "bad_validity_period", key))
        if sd is None:
            out.append(Breach(t, "missing_study_date", key))
        if signed is not None and vt is not None and signed.date() > vt:
            out.append(Breach(t, "signed_off_after_period", f"{key}: signed {r.signed_off_at}"))

    if close_month is not None:
        first = date.fromisoformat(f"{close_month}-01")
        last = month_end(close_month)
        for cc in HYBRID_OPERATIONAL:
            live = keys[(keys["cost_center"] == cc) & (keys["valid_from"] <= last.isoformat())
                        & (keys["valid_to"] >= first.isoformat())]
            if len(live) == 0:
                out.append(Breach(t, "no_key_for_month", f"{cc} {close_month}"))
            elif len(live) > 1:
                out.append(Breach(t, "overlapping_keys", f"{cc} {close_month}: {len(live)} rows"))
    return out


def validate_inputs(inputs: Inputs, close_month: str | None = None) -> None:
    """Run every guardrail; raise GovernanceError listing all breaches if any fail."""
    breaches = (
        validate_gl(inputs.gl_trial_balance)
        + validate_plan(inputs.plan)
        + validate_portfolio(inputs.portfolio)
        + validate_support_drivers(inputs.support_drivers)
        + validate_attribution_keys(inputs.attribution_keys, close_month)
    )
    if close_month is not None:
        if not MONTH_RE.match(close_month):
            breaches.append(Breach("run", "bad_close_month", close_month))
        else:
            for name in ("gl_trial_balance", "portfolio", "plan", "support_drivers"):
                df = getattr(inputs, name)
                if "month" in df.columns and not (df["month"] == close_month).any():
                    breaches.append(Breach(name, "no_data_for_close_month", close_month))
    if breaches:
        raise GovernanceError(breaches)
