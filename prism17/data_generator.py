"""Synthetic, fully reproducible data for a mid-sized life insurer.

One call produces a year of monthly inputs:

* ``portfolio.csv``          policies in force and new business, plan vs actual, by
                             product x annual cohort x profitability group
* ``gl_trial_balance.csv``   expense postings by cost centre, with free-text
                             descriptions (including vague ones in grey-area centres)
* ``plan.csv``               the expected (budget) expense per cost centre and month
* ``support_drivers.csv``    Stage 1 drivers: square metres (Facilities) and FTE (HR)
* ``attribution_keys.csv``   Stage 2 keys for hybrid centres, with owner sign-off
* ``cost_centers.csv``       the taxonomy, for reference
* ``manifest.json``          seed, parameters and SHA-256 of every file

Money is generated as integer cents and written with exactly two decimals, so no
floating-point rounding ever reaches the ledger.

Built-in scenario (used by the white-paper case study):

* Actuarial & Risk time study refreshed for Q3: attributable share moves from
  60% to 64% (+4 points), which should trigger the QoQ drift alert.
* The Actuarial study used in H1 is more than 180 days old (staleness alert).
* Term Life new business runs 12% below plan in Q2 (volume variance).

Run: ``python -m prism17.data_generator --year 2026 --seed 17 --out data/synthetic``
"""

from __future__ import annotations

import argparse
import calendar
import hashlib
import json
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__
from .config import (
    COST_CENTERS,
    CURRENCY,
    FIRST_COHORT,
    HYBRID_OPERATIONAL,
    PRODUCTS,
    PROFITABILITY_GROUPS,
    SUPPORT_DRIVER_BASIS,
    SUPPORT_ORDER,
    Tier,
)

# --------------------------------------------------------------------------- #
# Portfolio assumptions
# --------------------------------------------------------------------------- #
ANNUAL_NEW_BUSINESS = {"TERM": 9_000, "ENDOW": 4_000}
ONEROUS_SHARE = {"TERM": Decimal("0.18"), "ENDOW": Decimal("0.10")}
MONTHLY_LAPSE = {"TERM": 0.006, "ENDOW": 0.003}
# Month-of-year seasonality for sales and for expenses
NB_SEASONALITY = (0.85, 0.90, 1.05, 1.00, 0.95, 1.00, 0.85, 0.80, 1.05, 1.10, 1.10, 1.35)
EXPENSE_SEASONALITY = (1.00, 0.98, 1.02, 1.00, 1.00, 1.03, 0.95, 0.93, 1.01, 1.00, 1.02, 1.06)
TERM_Q2_NB_SHOCK = 0.88  # Term new business 12% below plan in Q2

# --------------------------------------------------------------------------- #
# Attribution-key scenario: (acq, maint, non_attr, basis, study_date) per quarter
# --------------------------------------------------------------------------- #
KEY_SCENARIO = {
    "ACT": {
        1: ("0.15", "0.45", "0.40", "time_study", "2025-06-30"),
        2: ("0.15", "0.45", "0.40", "time_study", "2025-06-30"),
        3: ("0.15", "0.49", "0.36", "time_study", "2026-06-15"),
        4: ("0.15", "0.49", "0.36", "time_study", "2026-06-15"),
    },
    "ITC": {
        1: ("0.25", "0.50", "0.25", "compute_tags", "2025-12-31"),
        2: ("0.26", "0.49", "0.25", "compute_tags", "2026-03-31"),
        3: ("0.25", "0.51", "0.24", "compute_tags", "2026-06-30"),
        4: ("0.25", "0.50", "0.25", "compute_tags", "2026-09-30"),
    },
    "LEG": {
        1: ("0.10", "0.30", "0.60", "time_study", "2025-11-30"),
        2: ("0.10", "0.30", "0.60", "time_study", "2025-11-30"),
        3: ("0.10", "0.31", "0.59", "time_study", "2026-06-30"),
        4: ("0.10", "0.31", "0.59", "time_study", "2026-06-30"),
    },
}
KEY_OWNERS = {"ACT": "Chief Actuary", "ITC": "Head of IT Infrastructure", "LEG": "General Counsel"}

# --------------------------------------------------------------------------- #
# Posting descriptions. Grey-area centres mix clearly attributable, clearly
# non-attributable and vague text; the vague ones exercise the fallback rule.
# --------------------------------------------------------------------------- #
DESCRIPTIONS = {
    "UW": [("Medical underwriting reports", "MedCheck AG"), ("Underwriter salaries", "Payroll"),
           ("Reinsurance facultative review", "ReRisk Ltd")],
    "ACQCOM": [("Broker initial commission - Term", "Broker network"),
               ("Broker initial commission - Endowment", "Broker network"),
               ("Tied agent production bonus", "Agency payroll")],
    "CLM": [("Claims handler salaries", "Payroll"), ("Death claim investigation", "InvestiCo"),
            ("Claims medical review", "MedCheck AG")],
    "POLADM": [("Policy servicing team salaries", "Payroll"), ("Annual statement printing", "PrintHub"),
               ("Premium collection fees", "PayFlow")],
    "MNA": [("Due diligence advisory - target Alpha", "Big4 Advisory"), ("Group strategy offsite", "Hotel Seeblick")],
    "IR": [("Investor roadshow", "IR Partners"), ("Annual report design", "DesignWorks")],
    "BRAND": [("Group brand campaign", "AdAgency"), ("Sponsorship - city marathon", "Sports Events")],
    "ITC": [("Policy admin system hosting", "Azure"), ("Claims workflow platform compute", "AWS"),
            ("New business portal hosting", "Azure"), ("M&A data room cloud workspace", "Azure"),
            ("Group data warehouse for strategy analytics", "Snowflake"), ("Cloud storage", "AWS")],
    "ACT": [("Pricing actuary salaries", "Payroll"), ("Reserving model run - IFRS 17 FCF", "Payroll"),
            ("Experience study - mortality", "Payroll"), ("SST capital optimisation study", "Big4 Advisory"),
            ("Solvency II internal model validation", "Big4 Advisory"), ("Actuarial software licences", "ActuSoft")],
    "LEG": [("Policy wording review", "Law firm A"), ("Claims litigation", "Law firm B"),
            ("M&A legal due diligence", "Law firm C"), ("Board governance advice", "Law firm A")],
    "FAC": [("Office rent", "Property Co"), ("Cleaning and security", "FacServ"), ("Utilities", "City Energy")],
    "HR": [("HR team salaries", "Payroll"), ("Recruitment fees", "TalentSearch"), ("Training programme", "LearnCo")],
}
VAGUE = [("", "Unknown vendor"), ("Misc", "Various"), ("Adjustment", "Internal"), ("Invoice 44812", "Big4 Advisory"),
         ("Various", "Various"), ("Sundry", "Unknown vendor")]
VAGUE_PROBABILITY = 0.07
KNOWN_VENDOR_PROBABILITY = 0.6


@dataclass
class GeneratorConfig:
    year: int = 2026
    seed: int = 17
    out: Path = Path("data/synthetic")


def _month_ends(year: int) -> list[date]:
    return [date(year, m, calendar.monthrange(year, m)[1]) for m in range(1, 13)]


def _quarter(month: int) -> int:
    return (month - 1) // 3 + 1


def _cents_to_str(cents: int) -> str:
    return str((Decimal(cents) / 100).quantize(Decimal("0.01")))


# --------------------------------------------------------------------------- #
# Portfolio
# --------------------------------------------------------------------------- #
def generate_portfolio(cfg: GeneratorConfig, rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for product in PRODUCTS:
        nb_annual = ANNUAL_NEW_BUSINESS[product]
        lapse = MONTHLY_LAPSE[product]
        onerous = float(ONEROUS_SHARE[product])
        group_share = {"ONEROUS": onerous, "REMAINING": 1 - onerous}

        # Opening in-force for closed cohorts at the start of the year (plan == actual at opening)
        plan_if: dict[tuple[int, str], float] = {}
        act_if: dict[tuple[int, str], float] = {}
        for cohort in range(FIRST_COHORT, cfg.year):
            months_elapsed = (cfg.year - cohort) * 12 - 6  # sold on average mid-year
            for g in PROFITABILITY_GROUPS:
                v = nb_annual * group_share[g] * (1 - lapse) ** months_elapsed
                plan_if[(cohort, g)] = act_if[(cohort, g)] = v
        for g in PROFITABILITY_GROUPS:
            plan_if[(cfg.year, g)] = act_if[(cfg.year, g)] = 0.0

        for m, month_end in enumerate(_month_ends(cfg.year), start=1):
            plan_nb_total = nb_annual / 12 * NB_SEASONALITY[m - 1]
            shock = TERM_Q2_NB_SHOCK if (product == "TERM" and _quarter(m) == 2) else 1.0
            act_nb_total = plan_nb_total * shock * rng.normal(1.0, 0.04)
            act_lapse = lapse * rng.normal(1.0, 0.10)
            for cohort in range(FIRST_COHORT, cfg.year + 1):
                for g in PROFITABILITY_GROUPS:
                    key = (cohort, g)
                    is_new = cohort == cfg.year
                    plan_nb = plan_nb_total * group_share[g] if is_new else 0.0
                    act_nb = act_nb_total * group_share[g] if is_new else 0.0
                    plan_if[key] = plan_if[key] * (1 - lapse) + plan_nb
                    act_if[key] = act_if[key] * (1 - act_lapse) + act_nb
                    rows.append({
                        "month": month_end.strftime("%Y-%m"),
                        "product": product,
                        "cohort": cohort,
                        "profitability_group": g,
                        "plan_policies_in_force": round(plan_if[key]),
                        "policies_in_force": round(act_if[key]),
                        "plan_new_business": round(plan_nb),
                        "new_business": round(act_nb),
                    })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Plan and general ledger
# --------------------------------------------------------------------------- #
def _volume_factors(portfolio: pd.DataFrame) -> pd.DataFrame:
    """Actual / plan ratios that drive volume-sensitive cost centres."""
    g = portfolio.groupby("month")[["plan_new_business", "new_business", "plan_policies_in_force", "policies_in_force"]].sum()
    return pd.DataFrame({
        "nb_ratio": g["new_business"] / g["plan_new_business"],
        "if_ratio": g["policies_in_force"] / g["plan_policies_in_force"],
    })


def generate_plan(cfg: GeneratorConfig) -> pd.DataFrame:
    rows = []
    for m, month_end in enumerate(_month_ends(cfg.year), start=1):
        for cc in COST_CENTERS:
            cents = round(cc.monthly_base * 100 * EXPENSE_SEASONALITY[m - 1])
            rows.append({"month": month_end.strftime("%Y-%m"), "cost_center": cc.code,
                         "planned_amount": _cents_to_str(cents), "currency": CURRENCY})
    return pd.DataFrame(rows)


def _split_cents(total: int, n: int, rng: np.random.Generator) -> list[int]:
    """Split an integer amount into n positive integer parts that sum exactly to total."""
    weights = rng.dirichlet(np.full(n, 2.0))
    parts = [int(total * w) for w in weights[:-1]]
    parts.append(total - sum(parts))
    return parts


def generate_gl(cfg: GeneratorConfig, rng: np.random.Generator, portfolio: pd.DataFrame) -> pd.DataFrame:
    factors = _volume_factors(portfolio)
    rows = []
    for m, month_end in enumerate(_month_ends(cfg.year), start=1):
        month = month_end.strftime("%Y-%m")
        for cc in COST_CENTERS:
            volume = 1.0
            if cc.code == "ACQCOM":
                volume = float(factors.loc[month, "nb_ratio"])
            elif cc.code in ("CLM", "POLADM"):
                volume = float(factors.loc[month, "if_ratio"])
            total = round(cc.monthly_base * 100 * EXPENSE_SEASONALITY[m - 1] * volume * rng.normal(1.0, 0.03))
            n_lines = int(rng.integers(6, 16))
            parts = _split_cents(total, n_lines, rng)

            # Occasional credit note: one negative line, offset elsewhere so the total is unchanged
            if rng.random() < 0.3:
                credit = int(abs(parts[0]) * rng.uniform(0.05, 0.2))
                parts[0] += credit
                parts.append(-credit)

            templates = DESCRIPTIONS[cc.code]
            for i, cents in enumerate(parts, start=1):
                desc, vendor = templates[int(rng.integers(len(templates)))]
                if cc.tier is Tier.HYBRID and cc.code in HYBRID_OPERATIONAL and rng.random() < VAGUE_PROBABILITY:
                    vague_desc, vague_vendor = VAGUE[int(rng.integers(len(VAGUE)))]
                    # Often the vendor is still known (a bare invoice from Azure); sometimes nothing is.
                    desc, vendor = vague_desc, (vendor if rng.random() < KNOWN_VENDOR_PROBABILITY else vague_vendor)
                if cents < 0:
                    desc = f"Credit note - {desc}" if desc else "Credit note"
                day = int(rng.integers(1, month_end.day + 1))
                rows.append({
                    "posting_id": f"{month.replace('-', '')}-{cc.code}-{i:03d}",
                    "posting_date": date(cfg.year, m, day).isoformat(),
                    "month": month,
                    "gl_account": cc.gl_account,
                    "cost_center": cc.code,
                    "amount": _cents_to_str(cents),
                    "currency": CURRENCY,
                    "description": desc,
                    "vendor": vendor,
                })
    return pd.DataFrame(rows).sort_values(["month", "cost_center", "posting_id"], ignore_index=True)


# --------------------------------------------------------------------------- #
# Drivers
# --------------------------------------------------------------------------- #
def generate_support_drivers(cfg: GeneratorConfig, rng: np.random.Generator) -> pd.DataFrame:
    """Square metres and FTE per receiving department, by month (step-down: no reverse flows)."""
    rows = []
    for month_end in _month_ends(cfg.year):
        month = month_end.strftime("%Y-%m")
        for i, provider in enumerate(SUPPORT_ORDER):
            basis = SUPPORT_DRIVER_BASIS[provider]
            already_closed = set(SUPPORT_ORDER[: i + 1])
            for cc in COST_CENTERS:
                if cc.code in already_closed:
                    continue
                base = getattr(cc, basis)
                # small month-to-month movement in headcount; floor space is fixed
                value = max(0, base + int(rng.integers(-1, 2))) if (basis == "fte" and base > 0) else base
                rows.append({"month": month, "provider": provider, "receiver": cc.code, "basis": basis, "value": value})
    return pd.DataFrame(rows)


def generate_attribution_keys(cfg: GeneratorConfig) -> pd.DataFrame:
    rows = []
    for cc_code, quarters in KEY_SCENARIO.items():
        for q, (acq, maint, non, basis, study) in quarters.items():
            valid_from = date(cfg.year, 3 * (q - 1) + 1, 1)
            valid_to = date(cfg.year, 3 * q, calendar.monthrange(cfg.year, 3 * q)[1])
            rows.append({
                "cost_center": cc_code,
                "valid_from": valid_from.isoformat(),
                "valid_to": valid_to.isoformat(),
                "attributable_acquisition": acq,
                "attributable_maintenance": maint,
                "non_attributable": non,
                "basis": basis,
                "study_date": study,
                "owner": KEY_OWNERS[cc_code],
                "signed_off_at": f"{(valid_from - timedelta(days=3)).isoformat()}T09:00:00Z",
            })
    return pd.DataFrame(rows)


def cost_center_table() -> pd.DataFrame:
    return pd.DataFrame([{
        "cost_center": cc.code, "name": cc.name, "tier": cc.tier.value, "role": cc.role.value,
        "gl_account": cc.gl_account, "default_bucket": cc.default_bucket.value if cc.default_bucket else "",
    } for cc in COST_CENTERS])


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(cfg: GeneratorConfig) -> dict[str, Path]:
    """Generate every input file and a manifest. Returns {name: path}."""
    rng = np.random.default_rng(cfg.seed)
    cfg.out.mkdir(parents=True, exist_ok=True)

    portfolio = generate_portfolio(cfg, rng)
    tables = {
        "cost_centers": cost_center_table(),
        "portfolio": portfolio,
        "plan": generate_plan(cfg),
        "gl_trial_balance": generate_gl(cfg, rng, portfolio),
        "support_drivers": generate_support_drivers(cfg, rng),
        "attribution_keys": generate_attribution_keys(cfg),
    }
    paths: dict[str, Path] = {}
    for name, df in tables.items():
        path = cfg.out / f"{name}.csv"
        df.to_csv(path, index=False, lineterminator="\n")
        paths[name] = path

    manifest = {
        "generator": "prism17.data_generator",
        "version": __version__,
        "year": cfg.year,
        "seed": cfg.seed,
        "currency": CURRENCY,
        "files": {p.name: {"sha256": _sha256(p), "rows": len(tables[n])} for n, p in paths.items()},
    }
    manifest_path = cfg.out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    paths["manifest"] = manifest_path
    return paths


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate the Prism-17 synthetic life insurer.")
    parser.add_argument("--year", type=int, default=2026)
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--out", type=Path, default=Path("data/synthetic"))
    args = parser.parse_args(argv)
    paths = generate(GeneratorConfig(year=args.year, seed=args.seed, out=args.out))
    for name, path in paths.items():
        print(f"{name:18s} {path}")


if __name__ == "__main__":
    main()
