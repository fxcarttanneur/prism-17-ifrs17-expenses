import pytest

from prism17.schemas import (
    GovernanceError,
    validate_attribution_keys,
    validate_gl,
    validate_inputs,
    validate_support_drivers,
)


def rules(breaches):
    return {b.rule for b in breaches}


def test_clean_inputs_pass_for_every_month(inputs):
    for m in range(1, 13):
        validate_inputs(inputs, f"2026-{m:02d}")


def test_keys_not_summing_to_one_block_the_run(inputs):
    k = inputs.attribution_keys
    k.loc[k.index[0], "non_attributable"] = "0.39"
    assert "shares_do_not_sum_to_one" in rules(validate_attribution_keys(k))
    with pytest.raises(GovernanceError, match="shares_do_not_sum_to_one"):
        validate_inputs(inputs, "2026-01")


def test_sum_is_checked_exactly_not_approximately(inputs):
    k = inputs.attribution_keys
    k.loc[k.index[0], "non_attributable"] = "0.40001"
    assert "shares_do_not_sum_to_one" in rules(validate_attribution_keys(k))


def test_missing_sign_off_blocks(inputs):
    k = inputs.attribution_keys
    k.loc[k.index[0], "signed_off_at"] = ""
    assert "missing_sign_off" in rules(validate_attribution_keys(k))


def test_missing_owner_blocks(inputs):
    k = inputs.attribution_keys
    k.loc[k.index[0], "owner"] = "  "
    assert "missing_owner" in rules(validate_attribution_keys(k))


def test_negative_share_blocks(inputs):
    k = inputs.attribution_keys
    i = k.index[0]
    k.loc[i, ["attributable_acquisition", "attributable_maintenance", "non_attributable"]] = ["-0.10", "0.70", "0.40"]
    assert "share_out_of_range" in rules(validate_attribution_keys(k))


def test_sign_off_after_period_blocks(inputs):
    k = inputs.attribution_keys
    k.loc[k.index[0], "signed_off_at"] = "2027-01-01T00:00:00Z"
    assert "signed_off_after_period" in rules(validate_attribution_keys(k))


def test_missing_key_for_close_month_blocks(inputs):
    k = inputs.attribution_keys
    inputs.attribution_keys = k[~((k["cost_center"] == "ITC") & (k["valid_from"] == "2026-01-01"))]
    assert "no_key_for_month" in rules(validate_attribution_keys(inputs.attribution_keys, "2026-02"))


def test_overlapping_keys_block(inputs):
    k = inputs.attribution_keys
    k.loc[k.index[1], "valid_from"] = "2026-03-01"  # ACT Q2 now overlaps Q1 in March
    assert "overlapping_keys" in rules(validate_attribution_keys(k, "2026-03"))


def test_float_noise_in_ledger_blocks(inputs):
    gl = inputs.gl_trial_balance
    gl.loc[gl.index[0], "amount"] = "1234.5600000001"
    assert "amount_not_two_decimals" in rules(validate_gl(gl))


def test_duplicate_posting_blocks(inputs):
    gl = inputs.gl_trial_balance
    gl.loc[gl.index[1], "posting_id"] = gl.loc[gl.index[0], "posting_id"]
    assert "duplicate_posting_id" in rules(validate_gl(gl))


def test_unknown_cost_center_blocks(inputs):
    gl = inputs.gl_trial_balance
    gl.loc[gl.index[0], "cost_center"] = "XYZ"
    assert "unknown_cost_center" in rules(validate_gl(gl))


def test_posting_outside_month_blocks(inputs):
    gl = inputs.gl_trial_balance
    gl.loc[gl.index[0], "posting_date"] = "2025-12-31"
    assert "posting_outside_month" in rules(validate_gl(gl))


def test_step_down_violation_blocks(inputs):
    d = inputs.support_drivers
    i = d[(d["provider"] == "HR")].index[0]
    d.loc[i, "receiver"] = "FAC"  # HR cannot send cost back to Facilities, already cascaded
    assert "step_down_violation" in rules(validate_support_drivers(d))


def test_error_lists_every_breach(inputs):
    k = inputs.attribution_keys
    k.loc[k.index[0], "owner"] = ""
    k.loc[k.index[1], "signed_off_at"] = ""
    with pytest.raises(GovernanceError) as exc:
        validate_inputs(inputs, "2026-01")
    assert {"missing_owner", "missing_sign_off"} <= rules(exc.value.breaches)
