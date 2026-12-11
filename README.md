# Prism-17: IFRS 17 expense attribution for life insurers

Prism-17 is an open-source Python pipeline that sorts a life insurer's general-ledger
expenses into IFRS 17 buckets, allocates grey-area overheads, runs audit controls
and forecasts unit costs. It replaces the monthly Excel mapping workbook with a
reproducible, testable process.

Under IFRS 17 (B65-B66), costs **directly attributable** to fulfilling insurance
contracts enter the fulfilment cash flows and flow through the Contractual Service
Margin; **non-attributable** costs go straight to P&L. Hybrid cost centres such as
IT, Actuarial, Legal, HR and Facilities serve both, and that split is where most
judgement, error and audit questions sit.

> **Status:** steps 1-2 of 4. Synthetic data, guardrails, allocation engine and controls
> are in place. The AI review agent and monthly scheduler follow.

## Design principle

Deterministic, auditable maths (allocation, reconciliation, variance analysis) is kept
strictly apart from the AI agent, which only *proposes* classifications for exceptions
and drafts commentary. A human approves every reclassification before the close is locked.

## Quick start

```bash
pip install -e ".[dev]"
python -m prism17.data_generator --year 2026 --seed 17 --out data/synthetic
python -m prism17.pipeline --year 2026 --out output      # or --month 2026-09
pytest
```

A full year closes in about four seconds. Each month writes an Audit Pack to `output/<month>/`.

## The synthetic insurer

| Item | Setup |
|---|---|
| Products | Term Life, Endowment |
| Units of account | annual cohorts 2019-2026 x profitability group (Onerous, Remaining) |
| Currency | CHF, generated as integer cents |
| Ledger | ~1,500 postings a year across 12 cost centres, with free-text descriptions |

**Three-tier cost-centre taxonomy**

| Tier | Cost centres | Treatment |
|---|---|---|
| T1 pure attributable | Underwriting, Acquisition Commissions, Claims, Policy Administration | 100% fulfilment cash flows |
| T2 pure non-attributable | M&A and Group Strategy, Investor Relations, Group Branding | 100% P&L |
| T3 hybrid (support) | Facilities, HR | cascaded to departments by m² and FTE (Stage 1) |
| T3 hybrid (operational) | IT Cloud, Actuarial & Risk, Legal & Compliance | split by signed-off attribution keys (Stage 2) |

**Built-in scenario for the case study**

- Actuarial & Risk time study refreshed for Q3: attributable share moves from 60% to 64%.
- The Actuarial study used in H1 is more than 180 days old.
- Term Life new business runs about 12% below plan in Q2.
- About 7% of postings in hybrid centres have vague descriptions ("Misc", "Adjustment", blank).

## Input files (`data/synthetic/`)

| File | Contents |
|---|---|
| `gl_trial_balance.csv` | postings: id, date, GL account, cost centre, amount, description, vendor |
| `plan.csv` | expected expense per cost centre and month |
| `portfolio.csv` | policies in force and new business, plan and actual, per group of contracts |
| `support_drivers.csv` | Stage 1 drivers (m² for Facilities, FTE for HR) |
| `attribution_keys.csv` | Stage 2 keys for hybrid centres, with basis, study date, owner and sign-off |
| `manifest.json` | seed, parameters and SHA-256 of every file |

## Guardrails (`prism17/schemas.py`)

The run is blocked, with every breach listed, if:

- a ledger amount is not an exact two-decimal figure, a posting id repeats, a posting
  falls outside its month, or a cost centre is unknown;
- an attribution key does not sum to exactly 1.00, has a share outside [0, 1], has no
  owner or sign-off timestamp, was signed off after its period, or is missing or
  duplicated for the month being closed;
- a Stage 1 driver sends cost back to a support centre that has already been cascaded.

All amounts and shares are parsed as `Decimal` from text, never through floats.

## How the engine works (`prism17/allocator.py`)

| Stage | What happens |
|---|---|
| 0. Classify | T1 and T2 postings take their fixed bucket. A posting in a hybrid centre with a blank or vague description ("Misc", "Adjustment", a bare invoice number) goes to **P&L by default** and is listed in `exceptions.json`. |
| 1. Support cascade | Step-down: Facilities is spread over every other centre by m², then HR (including what it received) by FTE. |
| 2. Attribution split | IT Cloud, Actuarial & Risk and Legal are split into acquisition, maintenance and non-attributable using the key live that month. |
| 3. Unit of account | Acquisition cost goes to the current cohort's groups by new business; maintenance cost to every group by policies in force. |

Every split rounds to the cent with the largest-remainder method, so it returns exactly what
it was given. All arithmetic is `Decimal`; the Stage 1 matrix uses numpy with `dtype=object`.

## Controls and analysis (`prism17/controls_and_forecast.py`)

- **Reconciliation:** allocated total = GL total, buckets = ledger, groups of contracts =
  attributable buckets, support cost fully cascaded. Any difference, even one cent, stops the run.
- **Staleness:** alert when a hybrid key's study is more than 180 days old at month end.
- **Drift:** alert when a hybrid key's attributable share rises by more than 3 points quarter on quarter.
- **Three-way A/E variance** per attributable bucket, with the plan run through the same engine:

  | Component | Formula |
  |---|---|
  | Volume | (actual volume - plan volume) x expected unit cost |
  | Allocation drift | actual GL with actual keys - actual GL with plan keys |
  | Unit cost | actual GL with plan keys - expected - volume |

  The three add up to actual minus expected exactly. Volume is new business for acquisition and
  policies in force for maintenance. Plan keys are the keys in force on 1 January.
- **Rolling forecast:** maintenance cost per policy per month, based on the last three closed
  months and inflated quarterly (2% a year by default), four quarters ahead.

## Roadmap

1. ✅ Repository, synthetic data, input guardrails
2. ✅ Matrix step-down allocator, conservative fallback, penny-exact reconciliation,
   drift and staleness alerts, three-way A/E variance, rolling forecast
3. AI review agent (offline rules by default, Claude optional) and monthly GitHub Actions close
4. Methodology and audit documentation, Q1-Q4 case study, SSRN white paper

## Licence

MIT
