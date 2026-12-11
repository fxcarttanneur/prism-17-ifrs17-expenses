# Welcome to Prism-17

Prism-17 is an open-source Python pipeline that sorts a life insurer's general-ledger
expenses into IFRS 17 buckets, allocates grey-area overheads, runs audit controls and
forecasts unit costs. It replaces the monthly Excel mapping workbook with a reproducible,
testable process, and pairs it with an AI review agent that only proposes: a named
controller approves every reclassification before the month is locked.

Under IFRS 17 (B65-B66), costs **directly attributable** to fulfilling insurance contracts
enter the fulfilment cash flows and flow through the Contractual Service Margin;
**non-attributable** costs go straight to P&L. Hybrid cost centres such as IT, Actuarial,
Legal, HR and Facilities serve both, and that split is where most judgement, error and
audit questions sit.

## Where to start

| If you want to | Read |
|---|---|
| Run a monthly close in ten minutes, in the browser or locally | [Getting started](getting-started.md) |
| Check the maths behind every number | [Methodology](methodology.md) |
| See what an auditor can test, and which file proves it | [Controls and audit evidence](controls_and_audit.md) |
| Schedule it, plug in real data or measure your manual baseline | [Operations](operations.md) |
| See the Q1-Q4 2026 results on the synthetic insurer | [Case study results](case_study/RESULTS.md) |
| Read the full argument, with literature and limits | [White paper](paper/prism17_white_paper.md) |

## Links

* **This site:** [https://fx-cart-tanneur.gitbook.io/fx-cart-tanneur-docs/prism-17](https://fx-cart-tanneur.gitbook.io/fx-cart-tanneur-docs/prism-17)
* **Source code:** [github.com/fxcarttanneur/prism-17-ifrs17-expenses](https://github.com/fxcarttanneur/prism-17-ifrs17-expenses)
* **Run the notebooks in your browser:** [JupyterLite on GitHub Pages](https://fxcarttanneur.github.io/prism-17-ifrs17-expenses/lab/index.html?path=01_monthly_close.ipynb)
* **Archived releases with a DOI:** [Zenodo, DOI 10.5281/zenodo.25092978](https://doi.org/10.5281/zenodo.25092978)
* **Questions and corrections:** [GitHub issues](https://github.com/fxcarttanneur/prism-17-ifrs17-expenses/issues)
* **Author:** Francois-Xavier Cart-Tanneur, Independent Consultant ([@fxcarttanneur](https://github.com/fxcarttanneur))

Prism-17 is released under the [MIT licence](https://github.com/fxcarttanneur/prism-17-ifrs17-expenses/blob/main/LICENSE). All data in this
documentation is synthetic.
