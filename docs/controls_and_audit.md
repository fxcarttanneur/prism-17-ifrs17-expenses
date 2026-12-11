# Controls and audit evidence

This is the control matrix an auditor or a service-organisation report (ISAE 3402 /
SOC 1 style) would test. Each control says what it prevents, how it works, and which
file proves that it ran.

| # | Control objective | Control | Type | Evidence |
|---|---|---|---|---|
| C1 | Inputs are complete and well formed | `schemas.validate_inputs` blocks the run on two-decimal amounts, unique posting ids, postings inside the month, known cost centres, step-down driver integrity | preventive, automated | run fails with every breach listed; tests `tests/test_schemas.py` |
| C2 | Allocation keys are authorised | each hybrid key needs a named owner and a sign-off timestamp no later than its period end, sums to exactly 1.00, one key per centre per month | preventive, automated | `attribution_keys.csv`; run blocked otherwise |
| C3 | Keys are current | study older than 180 days raises an alert in the review | detective | `controls.json`, `REVIEW.md` |
| C4 | No silent shift of cost into the CSM | attributable share rising by more than 3 points quarter on quarter raises an alert; allocation drift is reported in money | detective | `controls.json`, `variance.csv` |
| C5 | Unclear costs are not capitalised | vague postings in hybrid centres go to P&L by default and are listed | preventive, automated | `exceptions.json`, ledger rule `fallback_vague_description` |
| C6 | Allocation is complete and accurate | five reconciliations to the cent; any difference stops the run and no Audit Pack is written | preventive, automated | `controls.json`; `pipeline.ReconciliationError` |
| C7 | Judgement is human and attributable | reclassifications need a named approver; the merge is blocked until every item is decided (`review_gate.yml`); the lock re-runs C1 to C6 | preventive, manual + automated | `decisions.json`, pull request history, `final/lock_manifest.json` |
| C8 | Decisions are consistent over time | each decision is written to `governance/approved_mappings.csv`; the agent proposes it again, citing the source (for vague descriptions, as a precedent in the evidence only) | detective | register, `proposals.json` (`source: register`) |
| C9 | The record cannot be quietly changed | every output file is hashed in `run_manifest.json`; the lock manifest hashes the final CSM input; a locked month cannot be locked again; inputs are hashed in `manifest.json` | detective | manifests; Git history |
| C10 | The AI cannot alter numbers | the agent writes proposals only; Claude answers are schema-checked per posting; commentary with figures not in the Audit Pack is dropped | preventive, automated | `agent_reviewer.py`, tests `tests/test_agent_and_lock.py` |
| C11 | Change management | every code change runs the test suite in CI | preventive | `tests.yml` runs |

## Audit trail for one posting

1. `gl_trial_balance.csv` holds the posting as received.
2. `allocation_ledger.csv` shows each piece it was split into, the bucket and the rule.
3. If it was an exception: `exceptions.json`, then `review/proposals.json` (agent
   proposal, confidence, evidence), then `review/decisions.json` (human decision and
   approver), then `final/allocation_ledger.csv` with rule `hitl_approved_reclassification`.
4. `final/groups_of_contracts.csv` (`csm_input.csv`) shows the group of contracts it reached.

## Reproducibility

Given the same input files and engine version, every output is identical (except the
`run_at` timestamp). The synthetic inputs are reproducible from the seed, and
`manifest.json` holds their hashes.

## Limits

- The keyword rules and the 180-day / 3-point thresholds are policy choices; an insurer
  should set them in its expense policy and have them approved.
- The schedule treats weekends as non-working days only; add the holiday calendar in
  `calendar_utils.HOLIDAYS`.
- IFRS 17 references in code and documents should be checked against the current
  official text of the Standard.
