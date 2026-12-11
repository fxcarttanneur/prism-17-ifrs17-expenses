# Prism-17: Automated IFRS 17 Expense Attribution and AI-Governed Monthly Close for Life Insurers

Dec 11, 2026 · FX · Working draft for SSRN

## Abstract

Life insurers reporting under IFRS 17 must separate expenses that are directly attributable to fulfilling insurance contracts, which enter the fulfilment cash flows and the Contractual Service Margin (CSM), from those that are not, which go straight to profit or loss. In practice the split is made monthly in spreadsheets, and the hardest part is the grey area: hybrid cost centres such as IT, Actuarial, Legal, HR and Facilities that serve both policies and corporate activity.

This paper presents Prism-17, an open-source Python pipeline designed to replace this workbook process. It separates auditable deterministic arithmetic (a matrix step-down cascade, signed-off attribution keys, exact cent rounding, a three-way actual-versus-expected decomposition) from an AI review agent that may only propose classifications for unclear postings. A named controller approves every proposal before the month is locked.

On a synthetic mid-sized life insurer (Term Life and Endowment, 2019 to 2026 cohorts, 1,521 postings totalling CHF 71.7 million in 2026), twelve monthly cycles ran in 7.6 seconds of machine time in total, and all 120 reconciliation checks balanced to the cent. A conservative default kept CHF 0.73 million of unexplained grey-area cost out of the attributable buckets. Separately, the variance decomposition isolated a 4-point Actuarial key change as CHF 189,356 of maintenance cost over Q3 and Q4. No comparison with a manual close is reported; instead, the paper specifies a protocol for measuring one, since claims about close-cycle time require measured data.

**Keywords:** IFRS 17, expense attribution, life insurance, Contractual Service Margin, cost allocation, financial close automation, AI governance, human-in-the-loop

**JEL:** G22, M41, M42, C63

## 1. Introduction

IFRS 17 turned expense classification from a cost-accounting routine into a measurement input. Directly attributable costs shape the fulfilment cash flows, the CSM and its release over coverage periods that run 10 to 30 years or more in life insurance. A misclassification is therefore not a one-month error: it changes the unit-cost assumption behind every future cash-flow projection.

Three operational problems recur in mid-sized life insurers:

1. **Spreadsheet fragility.** Trial balances are mapped to IFRS 17 buckets in linked workbooks. Formula drift, hard-coded overrides and manual copy-paste slow the monthly close and are hard to evidence for auditors.
2. **The grey area.** Hybrid cost centres support both policy fulfilment and corporate activity such as M&A, group strategy, capital optimisation under Solvency II or the Swiss Solvency Test (SST), and branding. Their split often rests on time studies that are years old and carry no sign-off trail.
3. **Unexplained variances.** When actual expenses differ from expected, teams cannot tell an operational inefficiency from a change in allocation keys. The difference ends up as an unexplained experience adjustment.

The contribution of this paper is a reference design, released as open-source code, that addresses all three. It has four properties that an external auditor can test directly: every amount is reproducible from inputs and code; every split returns exactly what it was given, to the cent; every judgement is made and signed by a named person; and the AI component cannot change a number. Section 1.1 reviews the related literature, section 2 sets out the accounting problem, section 3 the mathematics, section 4 the controls, section 5 the agent and its governance, section 6 an empirical case study, and section 7 the limits and a protocol for measuring the manual baseline.

### 1.1 Related literature

Three bodies of work bear on the design: writing on IFRS 17 expense attribution, the cost-accounting literature on support-department allocation, and early evidence on large language models in accounting and audit.

**IFRS 17 expense attribution.** Academic treatment of the topic is thin, and most of the available material comes from practitioners. Pimenta (2023) documents how a Portuguese life insurer adapted its activity-based costing model to IFRS 17. Costs flow from activities to functions to products through drivers such as policy and claim counts, activity weights come from hours worked, and eligibility is filtered with the B65 and B66 criteria; the allocation logic itself was carried over unchanged from IFRS 4. Kirk (2026) addresses the expense assumption rather than the allocation. Kirk observes that IFRS 17 does not define "directly attributable", sets out three approaches for insurers operating below scale, and reports that the share of expenses treated as non-attributable under an excess-capacity approach ranges from almost nothing to 40% or more. On process, Deloitte (2025) reports that 86% of UK insurers in a 2024 survey had experienced issues with their IFRS 17 expense allocation process, and that across more than 15 insurers the allocation required on average more than 30 spreadsheets, over 50 stakeholders and about five days of month-end effort. It recommends reconciliation as a core design principle and a move to controlled, automated tooling, although the publication does not describe how its figures were obtained. A survey of 22 life insurers and reinsurers in Australia and New Zealand (Actuaries Institute, 2026) provides independent evidence: fewer than 10% reported a fully automated IFRS 17 solution, nearly 70% of direct insurers missed their target close timeline in the first year, and the tactical solutions still used by smaller insurers were largely Excel based. None of these sources sets out a testable control framework for grey-area costs, or a treatment for cost whose purpose is undocumented. That is the gap Prism-17 addresses.

**Support-department allocation.** The management accounting literature distinguishes the direct, step-down and reciprocal methods. Christensen (2000) describes the reciprocal method as the most accurate and the most difficult to implement, and finds in a simulation that the step method is significantly more accurate than the direct method, with mean absolute relative errors of 7.7% to 9.2% against 9.8%. Togo (2010) and Leese (2013) show that the reciprocal system can be solved in a spreadsheet, by matrix inversion and by an equation solver respectively. Prism-17's Stage 1 uses the matrix form of the step-down method (section 3.2). Because the support-to-support block is strictly triangular, the inverse reduces to forward substitution. A reciprocal option would need only a dense inverse of the same matrix, and is listed as further work in section 7.

**Language models in accounting and audit.** The evidence points to capability that is real but not yet reliable. Eulerich et al. (2024) find that GPT-3.5 failed every accounting certification practice exam they tested (average score 53.1%), whereas GPT-4 with few-shot prompting and tool use averaged 85.1%. They did not test operational tasks such as closing the books, and they stress hallucination and the need to design review processes. Wang et al. (2025) build a benchmark of financial statements with injected errors. GPT-4 identified the error type in about 90% of single-error statements, but completed the full audit task in about 4% of cases and ranked the relevant standard first in about 26%; the authors conclude that current models are insufficient to serve as reliable auditors. PCAOB staff (2024) report that audit firms use generative AI mainly for administrative and research work, that the person using it remains responsible for the result, that its output may not be reliable, and that preparers are concerned about the auditability of opaque tools. Taken together, these results support the design choice made here: the language model only proposes, its output is checked against a schema and against the figures in the Audit Pack, and every proposal passes through a named human reviewer.

## 2. IFRS 17 accounting theory and the grey-area problem

IFRS 17 measures a group of insurance contracts as the total of the fulfilment cash flows and the CSM (paragraph 32). Paragraph B65 lists the cash flows within the contract boundary. Those relevant here are insurance acquisition cash flows attributable to the portfolio to which the contract belongs (B65(e)), claims handling costs (B65(f)), policy administration and maintenance costs (B65(h)), and an allocation of fixed and variable overheads, such as accounting, human resources, IT and support, building depreciation, rent, maintenance and utilities, that are directly attributable to fulfilling insurance contracts (B65(l)). B65(l) requires those overheads to be allocated to groups of contracts using methods that are systematic and rational and that are applied consistently to all costs with similar characteristics. Paragraph B66(d) excludes cash flows relating to costs that cannot be directly attributed to the portfolio, such as some product development and training costs.

The consequences differ by bucket:

| Bucket | Accounting path | Effect of over-attribution |
| --- | --- | --- |
| Attributable acquisition | allocated to groups of contracts, recognised over the coverage period through insurance revenue and insurance service expense | expense is deferred; current profit is overstated |
| Attributable maintenance | incurred cost is insurance service expense; the unit-cost assumption drives future fulfilment cash flows | future cash-flow estimates and the CSM move; a recurring bias compounds over long durations |
| Non-attributable | other operating expense in profit or loss as incurred | none: this is the conservative bucket |

The grey-area problem is that B65(l) asks for a judgement the ledger cannot make by itself. An IT cloud invoice can host the policy administration system, the M&A data room or a group strategy warehouse. An actuary's month can go to reserving, which is fulfilment, or to SST capital optimisation, which is not. Insurers answer with allocation keys from time studies or system tags. The standard does not prescribe the method, but auditors test that it is systematic, rational, consistently applied, current and evidenced.

The design principle that follows is asymmetric. Wrongly treating a cost as attributable changes long-duration measurement and is hard to see. Wrongly treating it as non-attributable is conservative and visible. Prism-17 therefore sends every unclear grey-area posting to profit or loss by default and requires positive, reviewable evidence to move it.

*\[Note to author, delete before submission: paragraph 28A and the Appendix A definition of insurance acquisition cash flows were checked against the official text. The lettering cited for B65 and B66 could not be checked against a complete official copy and must be confirmed against the current IFRS Foundation text.\]*

## 3. Mathematical formulation

The engine is a sequence of exact, conservative maps from the ledger to IFRS 17 buckets and then to groups of contracts. Each stage below corresponds to one function in the code, so the paper and the implementation can be checked against each other.

### 3.1 Classification

Each posting is routed by the first rule that applies. Tier 1 and Tier 2 centres have a fixed bucket. Support centres (Facilities, HR) feed the Stage 1 pools. A posting in a hybrid operational centre with a blank or vague description goes to profit or loss and becomes an exception. Every other hybrid posting is split by that centre's key.

### 3.2 Stage 1: matrix step-down of support centres

Let A hold the driver shares, a(s,r) = d(s,r) / Σ d(s,r'), with floor space for Facilities and FTE for HR. In step-down order a support centre never charges one that has already been cascaded, so the support-to-support block is strictly upper triangular. The support pools p and the cost received by every other centre are:

```latex
p = c_{\mathcal{S}} + A_{\mathcal{S}\mathcal{S}}^{\top} p \;\Longrightarrow\; p = \left(I - A_{\mathcal{S}\mathcal{S}}^{\top}\right)^{-1} c_{\mathcal{S}}, \qquad c'_{\mathcal{O}} = c_{\mathcal{O}} + A_{\mathcal{S}\mathcal{O}}^{\top} p
```

The inverse always exists because the matrix is unit triangular, and the code evaluates it by forward substitution. Each row of A sums to one, so the cascade conserves cost: what leaves the support layer equals the support ledger.

### 3.3 Stage 2: IFRS 17 attribution split

Each hybrid operational centre h has a signed-off key κ(h) on the simplex (acquisition, maintenance, non-attributable), summing to exactly 1. Its keyed postings plus its cascaded cost are split as:

```latex
y_h^{b} = \kappa_h^{b} \Big( \sum_{p \in \mathrm{keyed}(h)} x_p + c'_h \Big), \qquad b \in \{\mathrm{acq}, \mathrm{mnt}, \mathrm{non}\}
```

### 3.4 Stage 3: unit of account

Attributable acquisition cost goes to the groups being written in proportion to new business n(g), and maintenance cost goes to every group in proportion to policies in force m(g):

```latex
Y_g^{\mathrm{acq}} = Y^{\mathrm{acq}} \frac{n_g}{\sum_{g'} n_{g'}}, \qquad Y_g^{\mathrm{mnt}} = Y^{\mathrm{mnt}} \frac{m_g}{\sum_{g'} m_{g'}}
```

A group is a product, an annual cohort and a profitability group (onerous or remaining).

### 3.5 Exact rounding

Every split of an amount T over weights w uses the largest-remainder method. The exact quotients are floored to the cent, and the remaining cents go one each to the largest remainders, with ties broken by name. The parts therefore sum to T exactly, and each part is within one cent of its exact value. Amounts are parsed from text into decimal arithmetic, and the matrix products use object arrays, so no floating-point value ever touches money.

### 3.6 Three-way actual versus expected

The plan is run through the same engine with the keys in force on 1 January, giving expected cost E and expected unit cost u(E) = E / V(plan), where V is new business for acquisition and policies in force for maintenance. The actual ledger is run twice: with the plan keys, giving A(pk), and with the actual keys, giving A. Then:

```latex
\underbrace{A - E}_{\text{total}} = \underbrace{(V_{\mathrm{act}} - V_{\mathrm{plan}})\,u_E}_{\text{volume}} + \underbrace{A_{pk} - E - (V_{\mathrm{act}} - V_{\mathrm{plan}})\,u_E}_{\text{unit cost}} + \underbrace{A - A_{pk}}_{\text{allocation drift}}
```

The identity holds to the cent by construction. The third term answers the question that usually ends up as an unexplained experience adjustment: how much of this month's variance comes only from changed allocation keys?

### 3.7 Unit-cost forecast

The maintenance unit cost of the last three closed months is projected four quarters ahead with a quarterly inflation factor. It is the expense assumption the actuarial cash-flow model reads.

## 4. Deterministic controls and auditability

The controls are designed so that a service-auditor engagement under ISAE 3402 or a SOC 1 review could test them: each has a stated objective, a mechanism, and a file that proves it ran. Preventive controls stop the run; detective controls raise alerts that reach the reviewer.

| # | Objective | Mechanism | Type | Evidence |
| --- | --- | --- | --- | --- |
| C1 | Inputs complete and well formed | blocks the run on non-cent amounts, duplicate posting ids, postings outside the month, unknown centres, step-down violations | preventive | run refused, every breach listed |
| C2 | Keys authorised | each hybrid key needs a named owner and a sign-off before its period end, sums to exactly 1.00, one key per centre per month | preventive | attribution key file |
| C3 | Keys current | alert when a study is older than 180 days | detective | controls file, review |
| C4 | No silent shift into the CSM | alert when the attributable share rises more than 3 points quarter on quarter; drift reported in money | detective | controls and variance files |
| C5 | Unclear costs not capitalised | vague grey-area postings default to profit or loss and are listed | preventive | exception list, ledger rule |
| C6 | Complete and accurate allocation | five reconciliations to the cent; any difference stops the run | preventive | controls file |
| C7 | Judgement human and attributable | named approver; merge blocked until every item is decided; lock re-runs C1 to C6 | preventive | decisions file, pull request, lock manifest |
| C8 | Consistency over time | each decision enters a register the agent reuses | detective | register, proposals |
| C9 | Record tamper-evident | SHA-256 of inputs and outputs; a locked month cannot be locked again | detective | manifests, Git history |
| C10 | AI cannot alter numbers | agent writes proposals only; schema checks per posting; commentary with unsupported figures dropped | preventive | agent code and tests |
| C11 | Change management | every code change runs 80 automated tests in continuous integration | preventive | CI runs |

The reconciliation control (C6) is deliberately strict. A difference of one cent between allocated cost and the ledger stops the run and no Audit Pack is written. The control was exercised during development: the first version of the cascade check summed Facilities' allocation to HR twice and failed the control by CHF 30,173.85, which was found and fixed before any output was produced.

Every posting can be traced end to end: from the trial balance, to each piece of its split with the rule applied, through the agent's proposal and the controller's decision if it was an exception, to the group of contracts it reached in the final CSM input. With the same inputs and engine version, every output is identical apart from its run timestamp.

## 5. Autonomous monthly close and agentic governance

The architecture draws a strict boundary: the deterministic engine computes every number, and the agent only reads them. The agent's output is a set of proposals and a narrative; neither can reach the books without a named human decision, and the decision itself is applied by the same deterministic engine.

### 5.1 The monthly cycle

1. **06:00 UTC on the third working day**, a scheduled GitHub Actions workflow closes the previous month: validation, allocation, controls, variance and forecast. A calendar guard handles the third-working-day rule, which cron cannot express.
2. **The review agent** reads the Audit Pack and writes a review: summary, alerts, variance tables, forecast, and one proposal per exception.
3. **A pull request** opens with the review as its description and a decision form in which every item starts as pending.
4. **The controller** sets each decision and their name. An automated check blocks the merge until nothing is pending and an approver is named.
5. **On merge**, the lock step re-runs the whole close with the approved reclassifications, checks every control again, writes the final CSM input and a lock manifest, and records each decision in a governance register.

The same four commands run under Airflow or Dagster for insurers that standardise on those schedulers.

### 5.2 How the agent proposes

In its default offline mode, the agent incurs no API cost, is deterministic, and every proposal can be traced to a stated rule. It looks for evidence in three places, in order:

1. **The register.** A decision a controller already took for the same cost centre, vendor and description is proposed again, citing the approver and month.
2. **The vendor's history.** The vendor's clearly described postings in the same cost centre are classified with transparent IFRS 17 keyword rules. If at least three exist and 60% or more point the same way, that bucket is proposed with a confidence between 0.70 and 0.90. Mixed evidence is reported as such.
3. **Otherwise**, it keeps the profit-or-loss default and asks for the invoice.

Only proposals at or above 0.70 confidence are marked for reclassification.

With an API key, a large language model (Claude) receives the same evidence and returns proposals in a fixed JSON schema, with a short commentary for the CFO and Chief Actuary. Three guards apply. Each proposal is validated, and an invalid or missing one falls back to the offline proposal for that posting. Any commentary that quotes a figure of four or more digits not found in the Audit Pack is discarded. Any API failure leaves the whole review in offline mode.

### 5.3 Human review as a structural control

An agent that can only propose cannot inflate the CSM, however confident it is. Reclassification is allowed only for postings the conservative rule caught, so the agent cannot be used to reopen a Tier 1 or Tier 2 classification. A locked month cannot be locked again. The register turns each human decision into evidence for the next month, so the same judgement is not made twice in different ways.

## 6. Empirical case study: a synthetic life insurer, Q1 to Q4 2026

Twelve monthly closes of a synthetic insurer balanced to the cent, ran in 7.6 seconds of machine time in total, and surfaced each of the three planted problems in the month it occurred.

### 6.1 Set-up

The insurer writes Term Life (about 9,000 policies a year, 18% onerous) and Endowment (about 4,000 a year, 10% onerous), with annual cohorts from 2019 to 2026. Twelve cost centres post about 1,500 lines a year with free-text descriptions, CHF 71.7 million in total. All data are generated from a fixed seed, so every figure here can be reproduced with one command. Three problems were planted:

- the Actuarial & Risk time study used in H1 2026 dates from June 2025, more than 180 days old;
- a refreshed study moves Actuarial's attributable share from 60% to 64% from Q3;
- Term Life new business runs about 12% below plan in Q2.

In addition, about 7% of postings in hybrid centres carry a vague description such as "Misc", "Adjustment" or a bare invoice number. The controller in the case study is simulated: it accepts every proposal the agent marks for reclassification and keeps the default otherwise. This tests the mechanics, not the quality of real judgements.

### 6.2 Results

| Measure | Result |
| --- | --- |
| Machine time, 12 full cycles (close, review, lock) | 7.6 s in total; longest cycle 1.1 s |
| Reconciliation checks | 120 run, all at CHF 0.00 difference |
| Exceptions caught by the conservative default | 30 postings, CHF 1,103,069 |
| Reclassified after agent proposal and sign-off | 7 postings, CHF 193,053 |
| Unevidenced attributable cost without the default (counterfactual) | CHF 726,091 over the year |
| Allocation drift from the Actuarial key change, Q3 and Q4 | CHF 189,356 of maintenance cost |

Machine time per cycle grows through the year, from 0.15 s in January to 1.09 s in December, because each close recomputes the year-to-date variance history the forecast uses.

**Alerts.** The staleness alert fired for Actuarial in every month of H1 and for Legal from May. The drift alert fired for Actuarial in July, August and September, the quarter in which its key moved 4 points. In December both studies were again older than 180 days and the staleness alert returned. No alert fired for IT Cloud, whose compute-tag key moved by at most 1 point.

**The fallback rule.** Without it, the vague postings would have been split by the hybrid keys like any other posting, and CHF 726,091 of cost with no description of its purpose would have entered the attributable buckets. With the rule, the agent found enough evidence to propose reclassifying 7 of the 30 exceptions: for example, an undescribed Azure invoice in IT Cloud whose clearly described Azure postings were mostly policy administration hosting. The other 23 stayed in profit or loss because the vendor was unknown or used for mixed purposes.

**The variance decomposition.** For attributable maintenance, allocation drift is zero in Q1, as expected, because the keys equal the plan. It is slightly negative in Q2, where the IT Cloud key moved a point towards acquisition, and between CHF 28,000 and CHF 35,000 a month from July. The volume component turns negative from March as in-force falls behind plan. The decomposition separates these effects, so a reviewer can see that the July variance of CHF 24,314 is almost entirely key drift rather than operational cost. For acquisition, the Q2 Term Life shortfall shows as a negative volume variance of CHF 181,000 to CHF 403,000 a month.

![Allocation drift and other variance components, attributable maintenance, 2026 (synthetic data)](../case_study/fig_variance_maintenance.png)

**Why the drift matters.** Spread over Q3 and Q4 policies in force, the Actuarial key change raises the maintenance unit cost by CHF 0.39 per policy per month. Carried into the expense assumption of the fulfilment cash flows, on illustrative assumptions (82,085 policies, 12 years, 2% discount, no lapses), that is a present value of about CHF 4.1 million of future maintenance cost. The figure indicates an order of magnitude only. It nevertheless illustrates why a 4-point key change should trigger an alert and require a signature.

Full monthly tables, figures and the code that produced them are in the repository under docs/case\_study.

## 7. Limitations, the manual baseline and further work

**No manual baseline yet.** The case study measures the pipeline, not the process it replaces. Claims about close-cycle reduction need a measured comparison, so none is made here. The repository includes a measurement protocol: log one or more real closes step by step (trial balance extraction, mapping, allocation, reconciliation, investigation of unclear postings, variance commentary, review), recording elapsed time, person-hours, rework loops and errors found later. Then compare it with the pipeline's machine time plus the controller's review time on the same months.

**Synthetic data.** The insurer, its ledger and its descriptions are generated. Real ledgers have more cost centres, more GL accounts, intercompany recharges, accruals and reversals across months, and descriptions in several languages. The engine's inputs are plain files with a strict schema, so the gap is one of data preparation, not design.

**Simulated controller.** The case study accepts the agent's recommendations mechanically. The agreement rate between the agent and real controllers, and the cost of wrong proposals, need a field study. The lock manifest already records agent agreement for that purpose.

**Policy parameters.** The 180-day staleness limit, the 3-point drift threshold, the 0.70 confidence floor and the keyword rules are policy choices. An insurer should set them in its expense policy and have them approved. They live in one configuration file.

**Scope of IFRS 17 treatment.** The prototype allocates acquisition cost to the groups being written and does not model the asset for insurance acquisition cash flows (paragraphs 28A to 28F and B35A to B35D), including amounts allocated to expected renewals, the recoverability test, or the premium allocation approach. The forecast is a simple inflated unit cost rather than a driver-based expense model.

**Further work.** A field study with a mid-sized insurer, measuring both the manual baseline and the agent's agreement rate; a driver-based expense forecast per product; reciprocal (rather than step-down) support allocation as an option; and an evaluation set for the language-model mode, so its proposals can be compared with the offline rules on real descriptions.

## 8. Conclusion

This paper has shown that the grey area of IFRS 17 expense attribution can be placed under documented and testable control. Three design choices account for this. Exact, deterministic arithmetic makes every number reproducible and every split balance to the cent. A conservative default makes unclear cost visible instead of letting it drift into the CSM. A structural boundary limits the AI agent to making proposals, which a named person accepts or rejects. On a synthetic life insurer, the design closed a year in seconds of machine time, kept CHF 0.73 million of unexplained cost out of the attributable buckets, and isolated a 4-point allocation key change as its own variance component. Whether it accelerates a real close, and by how much, is a question for the measured field study described in section 7.

## Code and data availability

All code, synthetic data, tests, documentation and the case-study script are available under the MIT licence at [github.com/fxcarttanneur/prism-17-ifrs17-expenses](https://github.com/fxcarttanneur/prism-17-ifrs17-expenses). Every figure in section 6 is produced by `python case_study/run_case_study.py`.

## References

- Actuaries Institute (2026). *IFRS-17 Post Implementation 2025 Survey Report*. Life Insurance Practice Committee, February 2026. [actuaries.asn.au](https://content.actuaries.asn.au/resources/resource-ce6yyqn64sx3-2093352434-60769)
- Christensen, D. S. (2000). An analysis of service department cost allocation error. *Mountain Plains Journal of Business and Economics*, 1(1), 32–40.
- Deloitte (2025). *Managing Expenses as part of IFRS 17 Reporting*. Deloitte Perspectives, Strategy, Risk & Transactions Advisory, April 2025. [deloitte.com](https://www.deloitte.com/content/dam/assets-zone2/uk/en/docs/services/financial-advisory/2025/uk-bma-ifrs-17-cost-allocation-final.pdf)
- Eulerich, M., Sanatizadeh, A., Vakilzadeh, H., et al. (2024). Is it all hype? ChatGPT's performance and disruptive potential in the accounting and auditing industries. *Review of Accounting Studies*. [doi:10.1007/s11142-024-09833-9](https://doi.org/10.1007/s11142-024-09833-9)
- IAASB (2009). *ISAE 3402: Assurance Reports on Controls at a Service Organization*. International Auditing and Assurance Standards Board.
- IASB (2017, amended 2020). *IFRS 17 Insurance Contracts*, in particular paragraphs 28A to 28F, 32, B65, B66 and B35A to B35D, and Appendix A. International Accounting Standards Board. [ifrs.org](https://www.ifrs.org/content/dam/ifrs/publications/html-standards/english/2026/issued/ifrs17.html)
- Kirk, D. (2026). *Observations on expense assumptions and scale, under IFRS and solvency measures*. Milliman, 15 April 2026. [milliman.com](https://www.milliman.com/en/insight/observations-expense-assumptions-scale-under-ifrs-solvency-measures)
- Leese, W. R. (2013). Using Excel's Solver function to facilitate reciprocal service department cost allocations. *American Journal of Business Education*, 6(5), 551–558.
- PCAOB (2024). *Spotlight: Staff Update on Outreach Activities Related to the Integration of Generative Artificial Intelligence in Audits and Financial Reporting*. Public Company Accounting Oversight Board staff, July 2024. [pcaobus.org](https://pcaobus.org/documents/generative-ai-spotlight.pdf)
- Pimenta, B. M. L. (2023). *Allocation of Operating Costs under the International Financial Reporting Standard (IFRS) 17: A Practical Approach*. Master's final work project report, Master in Actuarial Science, supervised by O. A. Simões. [repositorio.ulisboa.pt](https://repositorio.ulisboa.pt/server/api/core/bitstreams/734dd5e5-e269-42f7-babc-cf4ba43c1079/content)
- Togo, D. F. (2010). Maile-Ann Company: a matrix approach to reciprocated support department cost allocations. *Journal of Business Case Studies*, 6(2), 35–40.
- Wang, R., Liu, J., Zhao, W., Li, S., & Zhang, D. (2025). Automating financial statement audits with large language models. arXiv:2506.17282v1. [arxiv.org](https://arxiv.org/abs/2506.17282)
