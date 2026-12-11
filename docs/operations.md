# Operations

## Monthly timeline

| When | What | Who |
|---|---|---|
| WD3 06:00 UTC | `monthly_ifrs17_close.yml`: close previous month, review agent, pull request | GitHub Actions |
| WD3 to WD4 | read `REVIEW.md`, decide each exception in `decisions.json`, merge | controller |
| on merge | `lock_close.yml`: re-run with decisions, commit `final/` and the register | GitHub Actions |
| after lock | actuarial model reads `final/csm_input.csv` and the unit-cost forecast | actuarial |

A run can also be started by hand (Actions, monthly-ifrs17-close, Run workflow, month).
The close refuses to run for a month that already has a pack in `closes/` or an open
`close/<month>` branch, so a reviewed or locked month is never overwritten.

## Repository settings for the review gate

- Do not make `decisions-complete` a required status check on all of `main`: the gate runs
  only on pull requests that change a `decisions.json`, so other pull requests would wait
  for it forever, and `lock_close.yml` pushes the lock commit to `main` directly. A merge
  with pending decisions is still caught: the lock refuses it and the run fails.
- Add a secret `PRISM17_PR_TOKEN` (fine-grained token or GitHub App token with contents and
  pull-requests write). A pull request opened with the default `GITHUB_TOKEN` does not start
  other workflows, so without it the gate only runs once a person pushes to the branch.
  The close pull request is opened as a draft either way.
- The lock step checks that the data it re-runs on have the same input manifest as the
  reviewed pack, that every exception has a decision and that no other posting does.

## Connecting real data

Replace `data/synthetic/` with an extract in the same layout (see the README table).
`schemas.py` defines exactly what is accepted. Cost centres and the step-down order live in
`prism17/config.py`. Keep real data out of a public repository: point the workflow at a
private data source instead of committing files.

## Enterprise schedulers

The pipeline is four commands, so any scheduler can run it:

```text
python -m prism17.pipeline --data <dir> --month <YYYY-MM> --out <dir>
python -m prism17.agent_reviewer --pack <dir>/<YYYY-MM> --data <dir>
# human decision
python -m prism17.lock --pack <dir>/<YYYY-MM> --data <dir>
```

- **Airflow:** one DAG with a `TimeDeltaSensor`-free daily schedule on days 1-7 and a
  `ShortCircuitOperator` calling `calendar_utils.nth_working_day`; `BashOperator` tasks for
  close and review; an `ExternalTaskSensor` or a deferrable sensor on `decisions.json`
  before the lock task.
- **Dagster:** assets `audit_pack` -> `review` -> `locked_close`, a schedule with the
  same guard, and an asset check that wraps `lock --check`.

## Measuring the manual baseline

The white paper compares the pipeline with the current process using measured figures
only. To measure the manual process, log one or more real closes:

| Step | Elapsed time | Person-hours | Rework loops | Errors found later |
|---|---|---|---|---|
| Extract trial balance | | | | |
| Map GL to IFRS 17 buckets | | | | |
| Allocate support and hybrid centres | | | | |
| Reconcile | | | | |
| Investigate unclear postings | | | | |
| A/E analysis and commentary | | | | |
| Review and sign-off | | | | |

Compare like with like: machine time of the pipeline plus the controller's review time
(measured on the same months) against the logged manual time.
