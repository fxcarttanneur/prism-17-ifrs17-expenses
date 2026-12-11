from decimal import Decimal

import pandas as pd
import pytest

from prism17.allocator import allocate_month, is_vague, keys_as_shares, keys_for_month, split_exact
from prism17.config import COST_CENTERS, HYBRID_OPERATIONAL, SUPPORT_ORDER, Bucket

MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]
D = Decimal


@pytest.fixture(scope="module")
def results(data_dir):
    from prism17.schemas import load_inputs
    inp = load_inputs(data_dir)
    out = {}
    for m in MONTHS:
        k = keys_as_shares(keys_for_month(inp.attribution_keys, m))
        out[m] = allocate_month(inp.gl_trial_balance, inp.support_drivers, k, inp.portfolio, m)
    return out


# ---- split_exact ---------------------------------------------------------- #
@pytest.mark.parametrize("total", ["100.00", "0.01", "0.00", "-57.13", "1234567.89", "10.00"])
def test_split_returns_exactly_the_total(total):
    parts = split_exact(D(total), {"a": 1, "b": 1, "c": 1})
    assert sum(parts.values()) == D(total)
    assert all(p == p.quantize(D("0.01")) for p in parts.values())


def test_split_is_proportional_within_one_cent():
    parts = split_exact(D("1000.00"), {"a": D("0.15"), "b": D("0.45"), "c": D("0.40")})
    assert parts == {"a": D("150.00"), "b": D("450.00"), "c": D("400.00")}
    parts = split_exact(D("100.00"), {"a": 1, "b": 1, "c": 1})
    assert sorted(parts.values()) == [D("33.33"), D("33.33"), D("33.34")]


def test_split_is_deterministic():
    w = {"x": 3, "y": 3, "z": 3}
    assert split_exact(D("0.02"), w) == split_exact(D("0.02"), dict(reversed(list(w.items()))))


def test_split_rejects_bad_weights():
    with pytest.raises(ValueError):
        split_exact(D("1.00"), {"a": 0})
    with pytest.raises(ValueError):
        split_exact(D("1.00"), {"a": -1, "b": 2})


# ---- classification ------------------------------------------------------- #
@pytest.mark.parametrize("text", ["", "  ", "Misc", "ADJUSTMENT", "Invoice 44812", "Credit note - Misc", "Credit note"])
def test_vague_descriptions(text):
    assert is_vague(text)


@pytest.mark.parametrize("text", ["Policy admin system hosting", "SST capital optimisation study",
                                  "Credit note - Claims litigation", "Invoice processing platform"])
def test_specific_descriptions(text):
    assert not is_vague(text)


# ---- whole-month allocation ---------------------------------------------- #
def test_every_month_allocates_to_the_cent(results):
    for r in results.values():
        assert sum(r.ledger["amount"], D(0)) == r.gl_total
        assert sum(r.bucket_totals().values(), D(0)) == r.gl_total


def test_nothing_is_left_in_support_centres(results):
    for r in results.values():
        assert not r.ledger["cost_center"].isin(SUPPORT_ORDER).any()


def test_fixed_tiers_are_never_split(results):
    for r in results.values():
        for cc in COST_CENTERS:
            if cc.default_bucket is None:
                continue
            buckets = set(r.ledger.loc[r.ledger["cost_center"] == cc.code, "bucket"])
            assert buckets <= {cc.default_bucket.value}


def test_vague_postings_go_to_pnl_and_are_listed(results):
    total_exc = 0
    for r in results.values():
        fb = r.ledger[r.ledger["rule"] == "fallback_vague_description"]
        assert set(fb["bucket"]) <= {Bucket.NON_ATTR.value}
        assert set(fb["source"]) == {e["posting_id"] for e in r.exceptions}
        assert set(fb["cost_center"]) <= set(HYBRID_OPERATIONAL)
        total_exc += len(r.exceptions)
    assert total_exc > 0


def test_hybrid_split_follows_key(results):
    r = results["2026-09"]
    act = r.bucket_by_cc.loc["ACT"]
    keyed = r.ledger[(r.ledger["cost_center"] == "ACT") & (r.ledger["rule"] != "fallback_vague_description")]
    tot = sum(keyed["amount"], D(0))
    acq = sum(keyed.loc[keyed["bucket"] == Bucket.ATTR_ACQ.value, "amount"], D(0))
    assert abs(acq / tot - D("0.15")) < D("0.0001")
    assert act.sum() > 0


def test_acquisition_cost_only_reaches_new_cohort(results):
    for r in results.values():
        g = r.groups
        assert (g.loc[g["cohort"] < 2026, "acquisition"] == 0).all()
        assert sum(g["acquisition"], D(0)) == r.bucket_totals()[Bucket.ATTR_ACQ]
        assert sum(g["maintenance"], D(0)) == r.bucket_totals()[Bucket.ATTR_MAINT]


def test_stage1_matrix_rows_sum_to_one(results):
    for r in results.values():
        for p in SUPPORT_ORDER:
            assert sum(r.stage1_matrix.loc[p]) == pytest.approx(1)  # Decimal division, 28 digits


def test_turning_off_fallback_keeps_totals(data_dir):
    from prism17.schemas import load_inputs
    inp = load_inputs(data_dir)
    k = keys_as_shares(keys_for_month(inp.attribution_keys, "2026-05"))
    r = allocate_month(inp.gl_trial_balance, inp.support_drivers, k, inp.portfolio, "2026-05", apply_fallback=False)
    assert r.exceptions == []
    assert sum(r.ledger["amount"], D(0)) == r.gl_total
