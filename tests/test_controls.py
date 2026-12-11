import json
from decimal import Decimal

import pandas as pd
import pytest

from prism17 import pipeline
from prism17.allocator import keys_as_shares, keys_for_month, plan_keys
from prism17.controls_and_forecast import drift_alerts, reconcile, rolling_forecast, run_ae, staleness_alerts

D = Decimal
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]


def subjects(results, status):
    return {r.subject for r in results if r.status == status}


def test_actuarial_drift_alert_fires_in_q3_only(inputs):
    for m in MONTHS:
        alerts = subjects(drift_alerts(inputs.attribution_keys, m), "alert")
        assert alerts == ({"ACT"} if m in ("2026-07", "2026-08", "2026-09") else set()), m


def test_drift_threshold_is_strictly_greater_than_three_points(inputs):
    k = inputs.attribution_keys
    q3 = (k["cost_center"] == "ACT") & (k["valid_from"] == "2026-07-01")
    k.loc[q3, ["attributable_maintenance", "non_attributable"]] = ["0.48", "0.37"]  # +3.00 points exactly
    assert subjects(drift_alerts(k, "2026-07"), "alert") == set()


def test_stale_actuarial_study_flagged_in_h1(inputs):
    for m in MONTHS[:6]:
        assert "ACT" in subjects(staleness_alerts(inputs.attribution_keys, m), "alert")
    assert "ACT" not in subjects(staleness_alerts(inputs.attribution_keys, "2026-07"), "alert")


@pytest.fixture(scope="module")
def ae(data_dir):
    from prism17.schemas import load_inputs
    inp = load_inputs(data_dir)
    pk = plan_keys(inp.attribution_keys, 2026)
    out = {}
    for m in MONTHS:
        ka = keys_as_shares(keys_for_month(inp.attribution_keys, m))
        out[m] = run_ae(inp, ka, pk, m)
    return out


def test_reconciliation_passes_every_month(ae):
    for res, _ in ae.values():
        assert all(c.status == "pass" for c in reconcile(res))


def test_reconciliation_catches_a_lost_cent(ae):
    res, _ = ae["2026-03"]
    res.ledger.loc[res.ledger.index[0], "amount"] += D("0.01")
    failed = {c.control for c in reconcile(res) if c.status == "fail"}
    assert "reconciliation.allocated_vs_gl" in failed
    res.ledger.loc[res.ledger.index[0], "amount"] -= D("0.01")


def test_variance_components_add_up_exactly(ae):
    for _, var in ae.values():
        for r in var.itertuples():
            assert r.volume_variance + r.unit_cost_variance + r.allocation_drift == r.total_variance
            assert r.actual - r.expected == r.total_variance


def test_allocation_drift_is_zero_while_keys_match_plan(ae):
    # Q1 keys are the plan keys, so drift can only be rounding of a few cents
    for m in MONTHS[:3]:
        _, var = ae[m]
        assert (var["allocation_drift"].abs() <= D("1.00")).all()


def test_actuarial_shift_shows_as_maintenance_drift_in_q3(ae):
    _, var = ae["2026-07"]
    maint = var[var["bucket"] == "attributable_maintenance"].iloc[0]
    assert maint["allocation_drift"] > D("20000")


def test_term_shortfall_shows_as_negative_acquisition_volume_variance(ae):
    for m in ("2026-04", "2026-05", "2026-06"):
        _, var = ae[m]
        acq = var[var["bucket"] == "attributable_acquisition"].iloc[0]
        assert acq["volume_variance"] < 0


def test_forecast_projects_four_quarters(ae):
    hist = pd.concat([v for _, v in ae.values()], ignore_index=True)
    fc = rolling_forecast(hist, "2026-12")
    assert list(fc["quarter"]) == ["2027-Q1", "2027-Q2", "2027-Q3", "2027-Q4"]
    assert fc["forecast_unit_cost"].is_monotonic_increasing
    assert fc.iloc[-1]["inflation_factor"] == D("1.020000")


def test_pipeline_writes_audit_pack(data_dir, tmp_path):
    man = pipeline.close_month(data_dir, "2026-07", tmp_path)
    folder = tmp_path / "2026-07"
    for f in ("allocation_ledger.csv", "bucket_by_cost_center.csv", "groups_of_contracts.csv", "stage1_cascade.csv",
              "exceptions.json", "controls.json", "variance.csv", "forecast.csv", "run_manifest.json"):
        assert (folder / f).exists(), f
    assert man["status"] == "needs_review"
    assert "key_drift_qoq:ACT" in man["alerts"]
    assert sum(D(v) for v in man["bucket_totals"].values()) == D(man["gl_total"])
    controls = json.loads((folder / "controls.json").read_text())
    assert all(c["status"] != "fail" for c in controls)


def test_pipeline_stops_when_reconciliation_fails(data_dir, tmp_path, monkeypatch):
    real = pipeline.reconcile

    def broken(result):
        out = real(result)
        out[0].status = "fail"
        return out

    monkeypatch.setattr(pipeline, "reconcile", broken)
    with pytest.raises(pipeline.ReconciliationError):
        pipeline.close_month(data_dir, "2026-02", tmp_path)
    assert not (tmp_path / "2026-02").exists()
