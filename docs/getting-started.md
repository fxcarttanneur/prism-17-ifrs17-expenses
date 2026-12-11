# Getting started

This page takes you from nothing to a locked monthly close on the synthetic insurer. Pick
the browser route to look around without installing anything, or the local route to run the
full pipeline, the tests and the scheduled workflows.

## Option 1: run it in your browser

[**Open the notebooks**](https://fxcarttanneur.github.io/prism-17-ifrs17-expenses/lab/index.html?path=01_monthly_close.ipynb).
Python runs inside the page (JupyterLite and Pyodide), so nothing is installed and no data
leaves your browser. Work through the four notebooks in order:

| Notebook | What it shows |
|---|---|
| `01_monthly_close` | guardrails (and a deliberately broken input), the four allocation stages, penny-exact reconciliation, the Audit Pack |
| `02_controls_and_variance` | a full year of closes, staleness and drift alerts, three-way A/E variance, a what-if on the keys |
| `03_forecast` | the rolling maintenance unit-cost forecast and its inflation assumption |
| `04_review_agent_and_lock` | the review agent in offline mode, the controller's decisions and the lock |

The agent runs in offline mode in the browser, because the Claude mode needs an API key,
which does not belong in a public web page.

## Option 2: run it locally

You need Python 3.11 or later and git.

```bash
git clone https://github.com/fxcarttanneur/prism-17-ifrs17-expenses.git
cd prism-17-ifrs17-expenses
pip install -e ".[dev]"            # add ,agent for the optional Claude mode
```

### 1. Generate the synthetic insurer

```bash
python -m prism17.data_generator --year 2026 --seed 17 --out data/synthetic
```

This writes the ledger, plan, portfolio, Stage 1 drivers and attribution keys to
`data/synthetic/`, with a `manifest.json` holding the seed and a SHA-256 of every file.

### 2. Close a month (or the whole year)

```bash
python -m prism17.pipeline --year 2026 --out output      # or --month 2026-09
```

A full year closes in about four seconds. Each month writes an **Audit Pack** to
`output/<month>/`: the allocation, the reconciliation checks, the alerts, the variance
analysis and `exceptions.json`, the postings the engine could not classify and sent to P&L
by default. If an input breaks a guardrail, the run stops and lists every breach.

### 3. Let the agent review the month

```bash
python -m prism17.agent_reviewer --pack output/2026-07
```

The agent writes `output/2026-07/review/`: `REVIEW.md` (summary, alerts, variance tables,
proposals), `proposals.json` and `decisions.json`. It never changes the books: every
decision starts as `pending`. Without an API key it uses transparent offline rules; with
`ANTHROPIC_API_KEY` set it asks Claude, and falls back to the offline rules for any invalid
answer.

### 4. Approve and lock

Open `output/2026-07/review/decisions.json`, set each `decision` and `approved_by`, then:

```bash
python -m prism17.lock --pack output/2026-07
```

The lock refuses while anything is pending, re-runs the close with the approved
reclassifications and every control, and writes `final/csm_input.csv` and
`final/lock_manifest.json`. Approved mappings go to `governance/approved_mappings.csv`, so
the agent can reuse them next month.

### 5. Run the tests

```bash
pytest
```

## Run the monthly close on GitHub Actions

Fork the repository, then allow Actions to create pull requests (Settings, Actions, General,
Workflow permissions) and, optionally, add an `ANTHROPIC_API_KEY` repository secret. On the
third working day of each month the close runs, the agent reviews it, and a pull request
opens with `REVIEW.md` as its description. A controller fills in `decisions.json` in that
pull request; merging it locks the month. See [Operations](operations.md) for the full
timeline and for plugging in real ledger data.

## Next steps

* [Methodology](methodology.md): the four allocation stages, rounding and the A/E variance in formulas
* [Controls and audit evidence](controls_and_audit.md): the control matrix and the audit trail
* [Case study results](case_study/RESULTS.md): what the synthetic Q1-Q4 2026 run produced
* Found a problem or have a question? [Open an issue](https://github.com/fxcarttanneur/prism-17-ifrs17-expenses/issues).
