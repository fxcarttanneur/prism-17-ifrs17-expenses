# Prism-17: IFRS 17 expense attribution for life insurers

[![Docs on GitBook](https://img.shields.io/badge/docs-GitBook-blue?logo=gitbook)](https://fx-cart-tanneur.gitbook.io/fx-cart-tanneur-docs/prism-17)
[![Run in your browser](https://jupyterlite.rtfd.io/en/latest/_static/badge.svg)](https://fxcarttanneur.github.io/prism-17-ifrs17-expenses/lab/index.html?path=01_monthly_close.ipynb)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25092978.svg)](https://doi.org/10.5281/zenodo.25092978)
[![Tests](https://github.com/fxcarttanneur/prism-17-ifrs17-expenses/actions/workflows/tests.yml/badge.svg)](https://github.com/fxcarttanneur/prism-17-ifrs17-expenses/actions/workflows/tests.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

Prism-17 is an open-source Python pipeline that sorts a life insurer's general-ledger
expenses into IFRS 17 buckets, allocates grey-area overheads, runs audit controls
and forecasts unit costs. It replaces the monthly Excel mapping workbook with a
reproducible, testable process.

Under IFRS 17 (B65-B66), costs **directly attributable** to fulfilling insurance
contracts enter the fulfilment cash flows and flow through the Contractual Service
Margin; **non-attributable** costs go straight to P&L. Hybrid cost centres such as
IT, Actuarial, Legal, HR and Facilities serve both, and that split is where most
judgement, error and audit questions sit.

> **Status:** working prototype on synthetic data: guardrails, allocation engine, controls,
> review agent, human sign-off and the monthly GitHub Actions close, with documentation and
> a reproducible Q1-Q4 case study.

## Design principle

Deterministic, auditable maths (allocation, reconciliation, variance analysis) is kept
strictly apart from the AI agent, which only *proposes* classifications for exceptions
and drafts commentary. A human approves every reclassification before the close is locked.

## Quick start

```bash
pip install -e ".[dev]"            # add ,agent for the optional Claude mode
python -m prism17.data_generator --year 2026 --seed 17 --out data/synthetic
python -m prism17.pipeline --year 2026 --out output      # or --month 2026-09
python -m prism17.agent_reviewer --pack output/2026-07   # writes output/2026-07/review/
# edit output/2026-07/review/decisions.json, then:
python -m prism17.lock --pack output/2026-07             # writes output/2026-07/final/
pytest
```

A full year closes in about four seconds. Each month writes an Audit Pack to `output/<month>/`.

## Run in your browser

[**Open the notebooks**](https://fxcarttanneur.github.io/prism-17-ifrs17-expenses/lab/index.html?path=01_monthly_close.ipynb): Python runs in the page (JupyterLite and
Pyodide), so there is nothing to install and no data leaves the browser. Four notebooks walk
through a monthly close on the synthetic insurer:

| Notebook | What it shows |
|---|---|
| `01_monthly_close` | guardrails (and a deliberately broken input), the four allocation stages, penny-exact reconciliation, the Audit Pack |
| `02_controls_and_variance` | a full year of closes, staleness and drift alerts, three-way A/E variance, a what-if on the keys |
| `03_forecast` | the rolling maintenance unit-cost forecast and its inflation assumption |
| `04_review_agent_and_lock` | the review agent in offline mode, the controller's decisions and the lock |

The agent runs offline in the browser: the Claude mode needs an API key, which does not belong
in a public web page. The same notebooks are in [`notebooks/`](notebooks/) for a local
Jupyter (`pip install -e ".[notebooks]"`), and CI runs them on every push. The site is rebuilt
and published to GitHub Pages by `.github/workflows/jupyterlite.yml` on every push to `main`
(`lite/build.sh` builds it locally).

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

## Review agent and human sign-off (`prism17/agent_reviewer.py`, `prism17/lock.py`)

The agent reads the month's Audit Pack and writes `review/REVIEW.md` (executive summary,
alerts, variance tables, proposals), `proposals.json` and `decisions.json`. It **never
changes the books**: every decision starts as `pending`.

| Mode | When | How it proposes |
|---|---|---|
| offline (default, free) | no API key | 1) a mapping a controller already approved for the same centre, vendor and text; 2) the vendor's clearly described postings in the same centre, classified by transparent IFRS 17.B65/B66 keyword rules; 3) otherwise keep the P&L default |
| claude (optional) | `ANTHROPIC_API_KEY` set | the same evidence goes to Claude (`claude-opus-5-5` by default, `PRISM17_MODEL` to change) with a JSON schema; invalid answers fall back to offline per posting, and commentary quoting a figure not in the Audit Pack is dropped |

The Claude API is pay-per-use, not free; a monthly review is a handful of short requests.

A controller sets each `decision` and `approved_by`. `prism17.lock` refuses while anything
is pending, re-runs the whole close with the approved reclassifications (all controls
again, to the cent), writes `final/csm_input.csv` and `final/lock_manifest.json`, and adds
each decision to `governance/approved_mappings.csv` so the agent can reuse it. Only
postings caught by the fallback rule can be reclassified, and a locked month cannot be
locked again.

## Monthly schedule (`.github/workflows/`)

| Workflow | Trigger | What it does |
|---|---|---|
| `monthly_ifrs17_close.yml` | 06:00 UTC on the 3rd working day (cron on days 1-7 plus a guard), or by hand with a month | closes the previous month, runs the agent, uploads the Audit Pack, opens a pull request with `REVIEW.md` as its description |
| `review_gate.yml` | pull request touching `decisions.json` | fails until every posting has a decision and an approver |
| `lock_close.yml` | merge to `main` | locks the month and commits `final/` and the register |
| `tests.yml` | every push | runs the test suite |

To use it on your fork: allow Actions to create pull requests (Settings, Actions, General,
Workflow permissions), and optionally add an `ANTHROPIC_API_KEY` repository secret. If
`main` is protected, let the Actions bot push or change the lock step to open a pull request.

## Documentation

The documentation is published as a site on GitBook: **[https://fx-cart-tanneur.gitbook.io/fx-cart-tanneur-docs/prism-17](https://fx-cart-tanneur.gitbook.io/fx-cart-tanneur-docs/prism-17)**.
New here? Start with [Getting started](https://fx-cart-tanneur.gitbook.io/fx-cart-tanneur-docs/prism-17/getting-started), which takes you from nothing to
a locked monthly close, in the browser or locally. The same pages are in [`docs/`](docs/).

- [Methodology](docs/methodology.md): the maths behind every number
- [Controls and audit evidence](docs/controls_and_audit.md): control matrix and audit trail
- [Operations](docs/operations.md): schedule, real data, Airflow / Dagster, measuring the manual baseline
- [Case study results](docs/case_study/RESULTS.md): the Q1-Q4 2026 run used in the white paper
  (`python case_study/run_case_study.py`, needs `matplotlib`)
- [White paper](docs/paper/prism17_white_paper.md): IFRS 17 paragraph references checked
  against the IFRS Foundation text

## Roadmap

1. ✅ Repository, synthetic data, input guardrails
2. ✅ Matrix step-down allocator, conservative fallback, penny-exact reconciliation,
   drift and staleness alerts, three-way A/E variance, rolling forecast
3. ✅ AI review agent (offline rules by default, Claude optional) and monthly GitHub Actions close
4. ✅ Methodology and audit documentation, Q1-Q4 case study and white paper
5. ✅ Notebooks that run in the browser (JupyterLite), published on GitHub Pages
6. ✅ Documentation site on GitBook and archived releases with a DOI on Zenodo

## How to cite

Each GitHub release is archived on Zenodo. Cite all versions with
[10.5281/zenodo.25092978](https://doi.org/10.5281/zenodo.25092978), or v0.1.0 alone with
[10.5281/zenodo.25092979](https://doi.org/10.5281/zenodo.25092979). Citation details are in [`CITATION.cff`](CITATION.cff); GitHub's "Cite this repository"
button gives them in APA and BibTeX.

## Author

Francois-Xavier Cart-Tanneur, Independent Consultant ([@fxcarttanneur](https://github.com/fxcarttanneur)).
Questions and corrections are welcome through the [issue tracker](https://github.com/fxcarttanneur/prism-17-ifrs17-expenses/issues).

## Licence

MIT
