import json
from decimal import Decimal

import pandas as pd

from prism17.config import COST_CENTERS, HYBRID_OPERATIONAL
from prism17.data_generator import GeneratorConfig, generate


def test_same_seed_gives_identical_files(data_dir, tmp_path):
    generate(GeneratorConfig(year=2026, seed=17, out=tmp_path))
    a = json.loads((data_dir / "manifest.json").read_text())["files"]
    b = json.loads((tmp_path / "manifest.json").read_text())["files"]
    assert a == b


def test_different_seed_changes_ledger(data_dir, tmp_path):
    generate(GeneratorConfig(year=2026, seed=18, out=tmp_path))
    a = json.loads((data_dir / "manifest.json").read_text())["files"]["gl_trial_balance.csv"]["sha256"]
    b = json.loads((tmp_path / "manifest.json").read_text())["files"]["gl_trial_balance.csv"]["sha256"]
    assert a != b


def test_every_cost_center_posts_every_month(inputs):
    gl = inputs.gl_trial_balance
    counts = gl.groupby(["month", "cost_center"]).size()
    assert len(counts) == 12 * len(COST_CENTERS)


def test_amounts_are_exact_cents(inputs):
    for a in inputs.gl_trial_balance["amount"]:
        assert Decimal(a) == Decimal(a).quantize(Decimal("0.01"))


def test_grey_area_has_vague_descriptions_only_in_hybrid_centres(inputs):
    gl = inputs.gl_trial_balance
    vague = gl[gl["description"].str.lower().isin({"", "misc", "adjustment", "various", "sundry"})
               | gl["description"].str.startswith("Invoice")]
    assert len(vague) > 0
    assert set(vague["cost_center"]) <= set(HYBRID_OPERATIONAL)


def test_actuarial_key_shift_scenario(inputs):
    k = inputs.attribution_keys
    act = k[k["cost_center"] == "ACT"].sort_values("valid_from")
    attributable = [Decimal(r.attributable_acquisition) + Decimal(r.attributable_maintenance)
                    for r in act.itertuples()]
    assert attributable[1] == Decimal("0.60")
    assert attributable[2] == Decimal("0.64")


def test_term_new_business_below_plan_in_q2(inputs):
    pf = inputs.portfolio
    pf = pf[(pf["product"] == "TERM") & pf["month"].isin(["2026-04", "2026-05", "2026-06"])]
    actual = pf["new_business"].astype(int).sum()
    plan = pf["plan_new_business"].astype(int).sum()
    assert actual / plan < 0.95


def test_new_business_only_in_current_cohort(inputs):
    pf = inputs.portfolio
    old = pf[pf["cohort"].astype(int) < 2026]
    assert (old["new_business"].astype(int) == 0).all()
    assert (old["plan_new_business"].astype(int) == 0).all()
