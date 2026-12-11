"""Two-stage allocation of the monthly ledger into IFRS 17 buckets.

Stage 0  Classification
         T1 / T2 postings take their cost centre's fixed bucket. Postings in a
         hybrid operational centre with a missing or vague description take the
         **conservative default**: non-attributable (P&L), and are written to the
         exception list for review instead of silently inflating the CSM.

Stage 1  Support cascade (step-down)
         Facilities is spread over every other centre by floor space, then HR
         (its own cost plus what it received) by FTE. In matrix form the cost
         vector after Stage 1 is  c' = c_direct + S^T c_support, where each row
         of S holds one support centre's driver shares (see ``stage1_matrix``).

Stage 2  IFRS 17 attribution split
         Each hybrid operational centre (keyed postings plus cascaded cost) is split
         into acquisition / maintenance / non-attributable using the signed-off key
         live for the month. Cascaded cost received by T1 / T2 centres follows
         their fixed bucket.

Stage 3  Unit of account
         Attributable acquisition cost goes to the current-year cohort's groups of
         contracts by new business; attributable maintenance goes to every group by
         policies in force.

Every split rounds to the cent with the largest-remainder method, so each split
returns exactly what it was given. Arithmetic is ``Decimal`` throughout; numpy is
used with ``dtype=object`` so the matrix products stay exact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, Decimal

import numpy as np
import pandas as pd

from .config import (
    CC_BY_CODE,
    CENT,
    COST_CENTERS,
    HYBRID_OPERATIONAL,
    SUPPORT_ORDER,
    VAGUE_DESCRIPTIONS,
    Bucket,
    Role,
)
from .schemas import SHARE_COLUMNS, month_end

ZERO = Decimal("0.00")
Keys = dict[str, dict[Bucket, Decimal]]


# --------------------------------------------------------------------------- #
# Exact splitting
# --------------------------------------------------------------------------- #
def split_exact(total: Decimal, weights: dict[str, Decimal | int]) -> dict[str, Decimal]:
    """Split ``total`` in proportion to ``weights`` so the parts sum to ``total`` exactly.

    Each part is first rounded toward the floor in cents; the cents left over are
    handed out one by one to the largest remainders (ties broken by key, so the
    result is deterministic). Works for negative totals too (credit notes).
    """
    total = Decimal(total).quantize(CENT)
    w = {k: Decimal(v) for k, v in weights.items()}
    if any(v < 0 for v in w.values()):
        raise ValueError("weights must be non-negative")
    wsum = sum(w.values())
    if wsum == 0:
        raise ValueError("cannot split over zero total weight")
    sign = Decimal(-1) if total < 0 else Decimal(1)
    cents_total = int(abs(total) / CENT)
    raw = {k: Decimal(cents_total) * v / wsum for k, v in w.items()}
    floors = {k: int(r.to_integral_value(rounding=ROUND_FLOOR)) for k, r in raw.items()}
    left = cents_total - sum(floors.values())
    order = sorted(w, key=lambda k: (-(raw[k] - floors[k]), k))
    for k in order[:left]:
        floors[k] += 1
    return {k: sign * Decimal(c) * CENT for k, c in floors.items()}


def is_vague(description: str) -> bool:
    """True when a description says nothing about what was bought (blank, 'Misc', a bare invoice number)."""
    d = description.strip().lower()
    if d.startswith("credit note"):
        d = d[len("credit note"):].lstrip(" -")
    return d in VAGUE_DESCRIPTIONS or re.fullmatch(r"invoice\s*#?\s*\d*", d) is not None


# --------------------------------------------------------------------------- #
# Inputs for one month
# --------------------------------------------------------------------------- #
def keys_for_month(keys: pd.DataFrame, month: str) -> pd.DataFrame:
    """The key row live for each hybrid centre in ``month`` (validated as unique upstream)."""
    first, last = f"{month}-01", month_end(month).isoformat()
    live = keys[(keys["valid_from"] <= last) & (keys["valid_to"] >= first)]
    return live.set_index("cost_center")


def keys_as_shares(live: pd.DataFrame) -> Keys:
    return {cc: {Bucket(c): Decimal(row[c]) for c in SHARE_COLUMNS} for cc, row in live.iterrows()}


def plan_keys(keys: pd.DataFrame, year: int) -> Keys:
    """Expected keys for the A/E analysis: the keys in force on 1 January of the year."""
    return keys_as_shares(keys_for_month(keys, f"{year}-01"))


# --------------------------------------------------------------------------- #
# Result container
# --------------------------------------------------------------------------- #
@dataclass
class AllocationResult:
    month: str
    ledger: pd.DataFrame          # one row per (source, final cost centre, bucket)
    bucket_by_cc: pd.DataFrame    # cost centre x bucket
    groups: pd.DataFrame          # group of contracts x {acquisition, maintenance}
    exceptions: list[dict]
    stage1: pd.DataFrame          # provider -> receiver amounts
    stage1_matrix: pd.DataFrame   # driver shares S (rows: providers)
    gl_total: Decimal
    meta: dict = field(default_factory=dict)

    def bucket_totals(self) -> dict[Bucket, Decimal]:
        return {b: sum((Decimal(a) for a in self.ledger.loc[self.ledger["bucket"] == b.value, "amount"]), ZERO)
                for b in Bucket}


# --------------------------------------------------------------------------- #
# Stage 1
# --------------------------------------------------------------------------- #
def stage1_matrix(drivers_month: pd.DataFrame) -> pd.DataFrame:
    """Driver-share matrix S: row = support provider, column = receiver, shares sum to 1 per row."""
    codes = [cc.code for cc in COST_CENTERS]
    s = pd.DataFrame(Decimal(0), index=list(SUPPORT_ORDER), columns=codes, dtype=object)
    for p in SUPPORT_ORDER:
        d = drivers_month[drivers_month["provider"] == p]
        tot = sum(Decimal(v) for v in d["value"])
        for r in d.itertuples(index=False):
            s.loc[p, r.receiver] = Decimal(r.value) / tot
    return s


def run_stage1(support_cost: dict[str, Decimal], drivers_month: pd.DataFrame) -> pd.DataFrame:
    """Sequential step-down with exact cents. Returns rows provider, receiver, amount."""
    received: dict[str, Decimal] = {cc.code: ZERO for cc in COST_CENTERS}
    rows = []
    for p in SUPPORT_ORDER:
        pool = support_cost.get(p, ZERO) + received[p]
        d = drivers_month[drivers_month["provider"] == p]
        weights = {r.receiver: int(r.value) for r in d.itertuples(index=False) if int(r.value) > 0}
        for receiver, amt in split_exact(pool, weights).items():
            received[receiver] += amt
            rows.append({"provider": p, "receiver": receiver, "amount": amt})
    return pd.DataFrame(rows, columns=["provider", "receiver", "amount"])


# --------------------------------------------------------------------------- #
# Main entry
# --------------------------------------------------------------------------- #
def allocate_month(
    gl: pd.DataFrame,
    drivers: pd.DataFrame,
    keys: Keys,
    portfolio: pd.DataFrame,
    month: str,
    apply_fallback: bool = True,
    overrides: dict[str, str] | None = None,
) -> AllocationResult:
    """Allocate one month's postings. ``gl``, ``drivers`` and ``portfolio`` may hold
    several months; only ``month`` is used. ``keys`` maps hybrid centre -> bucket shares.

    ``overrides`` holds reclassifications a human controller approved, by posting id:
    a bucket value, or ``"apply_key"`` to split the posting with the centre's key.
    Only postings that the fallback rule caught can be overridden."""
    overrides = overrides or {}
    gl_m = gl[gl["month"] == month]
    eligible = {r.posting_id for r in gl_m.itertuples(index=False)
                if r.cost_center in HYBRID_OPERATIONAL and is_vague(r.description)}
    not_eligible = sorted(set(overrides) - eligible)
    if not_eligible:
        raise ValueError(f"overrides allowed only for postings caught by the fallback rule: {not_eligible}")
    drv_m = drivers[drivers["month"] == month]
    pf_m = portfolio[portfolio["month"] == month]

    ledger: list[dict] = []
    exceptions: list[dict] = []
    support_cost: dict[str, Decimal] = {p: ZERO for p in SUPPORT_ORDER}
    keyed_pool: dict[str, list[tuple[str, Decimal]]] = {cc: [] for cc in HYBRID_OPERATIONAL}

    def book(source, cc, bucket, amount, rule):
        ledger.append({"month": month, "source": source, "cost_center": cc, "bucket": bucket.value,
                       "amount": amount, "rule": rule})

    # ---- Stage 0: classification ----
    for r in gl_m.itertuples(index=False):
        amt = Decimal(r.amount)
        cc = CC_BY_CODE[r.cost_center]
        if cc.default_bucket is not None:
            book(r.posting_id, cc.code, cc.default_bucket, amt, f"direct_{cc.tier.value}")
        elif cc.role is Role.SUPPORT:
            support_cost[cc.code] += amt
        elif r.posting_id in overrides:
            decision = overrides[r.posting_id]
            if decision == "apply_key":
                keyed_pool[cc.code].append((r.posting_id, amt))
            else:
                book(r.posting_id, cc.code, Bucket(decision), amt, "hitl_approved_reclassification")
        elif apply_fallback and is_vague(r.description):
            book(r.posting_id, cc.code, Bucket.NON_ATTR, amt, "fallback_vague_description")
            exceptions.append({
                "posting_id": r.posting_id, "month": month, "cost_center": cc.code,
                "cost_center_name": cc.name, "amount": str(amt), "description": r.description,
                "vendor": r.vendor, "reason": "vague_or_missing_description",
                "default_bucket": Bucket.NON_ATTR.value,
            })
        else:
            keyed_pool[cc.code].append((r.posting_id, amt))

    # ---- Stage 1: support cascade ----
    s1 = run_stage1(support_cost, drv_m)
    cascaded = s1.groupby("receiver")["amount"].apply(lambda s: sum(s, ZERO)).to_dict()

    for receiver, amt in cascaded.items():
        cc = CC_BY_CODE[receiver]
        if cc.default_bucket is not None:
            book(f"S1->{receiver}", receiver, cc.default_bucket, amt, "stage1_cascade_direct")

    # ---- Stage 2: attribution split of hybrid operational centres ----
    for cc_code in HYBRID_OPERATIONAL:
        shares = {b.value: keys[cc_code][b] for b in Bucket}
        for posting_id, amt in keyed_pool[cc_code]:
            for b, part in split_exact(amt, shares).items():
                book(posting_id, cc_code, Bucket(b), part, "stage2_key")
        if cc_code in cascaded:
            for b, part in split_exact(cascaded[cc_code], shares).items():
                book(f"S1->{cc_code}", cc_code, Bucket(b), part, "stage1_cascade_stage2_key")

    ledger_df = pd.DataFrame(ledger)
    bucket_by_cc = (ledger_df.pivot_table(index="cost_center", columns="bucket", values="amount",
                                          aggfunc=lambda s: sum(s, ZERO), fill_value=ZERO)
                    .reindex(columns=[b.value for b in Bucket], fill_value=ZERO))

    # ---- Stage 3: groups of contracts ----
    totals = {b: sum((a for a, bb in zip(ledger_df["amount"], ledger_df["bucket"]) if bb == b.value), ZERO)
              for b in Bucket}
    groups = allocate_to_groups(totals[Bucket.ATTR_ACQ], totals[Bucket.ATTR_MAINT], pf_m)

    s_mat = stage1_matrix(drv_m)
    gl_total = sum((Decimal(a) for a in gl_m["amount"]), ZERO)
    return AllocationResult(month, ledger_df, bucket_by_cc, groups, exceptions, s1, s_mat, gl_total,
                            meta={"n_postings": len(gl_m), "n_exceptions": len(exceptions),
                                  "support_cost": sum(support_cost.values(), ZERO)})


def allocate_to_groups(acq: Decimal, maint: Decimal, pf_m: pd.DataFrame) -> pd.DataFrame:
    pf = pf_m.copy()
    pf["key"] = pf["product"] + "|" + pf["cohort"].astype(str) + "|" + pf["profitability_group"]
    nb = {k: int(v) for k, v in zip(pf["key"], pf["new_business"]) if int(v) > 0}
    inf = {k: int(v) for k, v in zip(pf["key"], pf["policies_in_force"]) if int(v) > 0}
    acq_split = split_exact(acq, nb) if nb else {}
    maint_split = split_exact(maint, inf) if inf else {}
    if acq != 0 and not nb:
        raise ValueError("attributable acquisition cost but no new business to carry it")
    rows = []
    for k in pf["key"]:
        product, cohort, group = k.split("|")
        rows.append({"product": product, "cohort": int(cohort), "profitability_group": group,
                     "acquisition": acq_split.get(k, ZERO), "maintenance": maint_split.get(k, ZERO)})
    return pd.DataFrame(rows)


def plan_as_gl(plan: pd.DataFrame, month: str) -> pd.DataFrame:
    """Turn plan lines into pseudo-postings so the plan runs through the same engine."""
    p = plan[plan["month"] == month]
    return pd.DataFrame({
        "posting_id": "PLAN-" + p["cost_center"], "month": month, "cost_center": p["cost_center"],
        "amount": p["planned_amount"], "description": "Plan", "vendor": "Plan",
    })


__all__ = ["AllocationResult", "allocate_month", "split_exact", "is_vague", "keys_for_month", "keys_as_shares",
           "plan_keys", "plan_as_gl", "stage1_matrix"]
