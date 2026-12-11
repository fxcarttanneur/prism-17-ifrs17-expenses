# Methodology

This document states, in mathematical form, everything the engine computes. Each
section names the function that implements it, so a reviewer can check one against
the other.

## 1. Notation

| Symbol | Meaning |
|---|---|
| $$\mathcal{C}$$ | set of cost centres (12 in the synthetic insurer) |
| $$\mathcal{S}=(s_1,\dots,s_k)\subset\mathcal{C}$$ | support centres in step-down order (Facilities, then HR) |
| $$\mathcal{H}\subset\mathcal{C}$$ | hybrid operational centres (IT Cloud, Actuarial & Risk, Legal) |
| $$\mathcal{B}=\{\text{acq},\text{mnt},\text{non}\}$$ | IFRS 17 buckets |
| $$x_p$$ | amount of posting $$p$$, in CHF with two decimals |
| $$d_{s,r}\ge 0$$ | Stage 1 driver of support centre $$s$$ for receiver $$r$$ (m² or FTE) |
| $$\kappa_h\in\Delta^{2}$$ | signed-off key of hybrid centre $$h$$: $$(\kappa_h^{\text{acq}},\kappa_h^{\text{mnt}},\kappa_h^{\text{non}})$$, summing to exactly 1 |
| $$g$$ | group of contracts: product $$\times$$ annual cohort $$\times$$ profitability group |

## 2. Stage 0: classification (`allocator.allocate_month`)

Every posting $$p$$ in centre $$c(p)$$ is routed by the first rule that applies:

1. $$c(p)$$ is Tier 1 or Tier 2: the whole amount goes to the centre's fixed bucket.
2. $$c(p)\in\mathcal{S}$$: the amount joins the support pool $$c_{s}$$.
3. $$p$$ has a controller-approved reclassification: it goes to the approved bucket, or
   joins the keyed pool if the decision is `apply_key`.
4. $$c(p)\in\mathcal{H}$$ and the description is vague (`allocator.is_vague`): the
   **conservative default** sends it to `non` and records an exception.
5. Otherwise $$c(p)\in\mathcal{H}$$ and $$p$$ joins the keyed pool of $$c(p)$$.

Rule 4 encodes the asymmetry of the error: an unjustified attributable classification
inflates the fulfilment cash flows and, for acquisition costs, defers expense through
the CSM, whereas an unjustified P&L classification is conservative and visible.

## 3. Stage 1: support cascade (`allocator.run_stage1`, `allocator.stage1_matrix`)

Let $$A$$ be the driver-share matrix with $$a_{s,r}=d_{s,r}/\sum_{r'}d_{s,r'}$$. Step-down
order means a support centre never sends cost back to one already cascaded, so the
support-to-support block $$A_{\mathcal{S}\mathcal{S}}$$ is strictly upper triangular.
The pools after receiving from earlier support centres solve

$$
p = c_{\mathcal{S}} + A_{\mathcal{S}\mathcal{S}}^{\top}p
\quad\Longrightarrow\quad
p = \left(I - A_{\mathcal{S}\mathcal{S}}^{\top}\right)^{-1}c_{\mathcal{S}},
$$

and the inverse always exists because $$I-A_{\mathcal{S}\mathcal{S}}^{\top}$$ is unit
triangular. Every other centre then receives

$$
c'_{\mathcal{O}} = c_{\mathcal{O}} + A_{\mathcal{S}\mathcal{O}}^{\top}\,p .
$$

Because each row of $$A$$ sums to 1 and support centres send nothing back,
$$\mathbf{1}^{\top}A_{\mathcal{S}\mathcal{O}}^{\top}p=\mathbf{1}^{\top}c_{\mathcal{S}}$$: the
cascade conserves cost. The engine evaluates the recursion sequentially in the order of
$$\mathcal{S}$$, which is the forward substitution of the triangular system, with exact
cent rounding at each split (section 6).

## 4. Stage 2: IFRS 17 attribution split

For each $$h\in\mathcal{H}$$, the keyed postings and the cascaded amount $$c'_h$$ are split
with the key live for the month:

$$
y_h^{b} = \kappa_h^{b}\left(\sum_{p\in\text{keyed}(h)}x_p + c'_h\right),\qquad b\in\mathcal{B}.
$$

Cascaded amounts received by Tier 1 and Tier 2 centres take those centres' fixed buckets.
The keys are inputs, owned and signed off by a named person (`schemas.validate_attribution_keys`).

## 5. Stage 3: unit of account (`allocator.allocate_to_groups`)

With $$Y^{\text{acq}}$$ and $$Y^{\text{mnt}}$$ the month's attributable totals, $$n_g$$ the new
business of group $$g$$ and $$m_g$$ its policies in force,

$$
Y_g^{\text{acq}} = Y^{\text{acq}}\frac{n_g}{\sum_{g'}n_{g'}},\qquad
Y_g^{\text{mnt}} = Y^{\text{mnt}}\frac{m_g}{\sum_{g'}m_{g'}} .
$$

Only the current-year cohort has new business, so acquisition cost reaches only the groups
being written, consistent with allocating insurance acquisition cash flows to the groups
they relate to. Production use would add the B35A–B35D treatment of cash flows that relate
to expected renewals; the synthetic insurer has none.

## 6. Exact rounding (`allocator.split_exact`)

Every split of an amount $$T$$ (in cents) over non-negative weights $$w_i$$ uses the largest
remainder method:

1. $$q_i = T\,w_i/\sum_j w_j$$, kept as an exact `Decimal`;
2. $$f_i=\lfloor q_i\rfloor$$ cents;
3. the $$T-\sum_i f_i$$ remaining cents go one each to the largest $$q_i-f_i$$, ties broken by
   name.

Hence $$\sum_i f_i = T$$ exactly and $$|f_i-q_i|<1$$ cent for every $$i$$. No float ever touches
an amount: inputs are parsed from text into `Decimal`, and `numpy` is used with
`dtype=object` so matrix products stay exact.

## 7. Controls (`controls_and_forecast`)

| Control | Rule | Outcome |
|---|---|---|
| Reconciliation, ledger | $$\sum \text{allocated} - \sum \text{GL} = 0.00$$ | run stops on any difference |
| Reconciliation, buckets | $$\sum_b Y^b = \sum\text{allocated}$$ | run stops |
| Reconciliation, groups | $$\sum_g Y_g^{b} = Y^{b}$$ for acq and mnt | run stops |
| Reconciliation, cascade | cost leaving the support layer $$=$$ support GL | run stops |
| Driver staleness | study date older than 180 days at month end | alert |
| Key drift | $$\Delta(\kappa^{\text{acq}}+\kappa^{\text{mnt}})>+0.03$$ quarter on quarter | alert |

## 8. Three-way actual vs expected (`controls_and_forecast.ae_variance`)

For each attributable bucket, with volume $$V$$ (new business for acquisition, policies in
force for maintenance):

- $$E$$: plan amounts run through the same engine with the plan keys (those in force on
  1 January);
- $$u_E = E/V_{\text{plan}}$$;
- $$A_{pk}$$: actual ledger run with the plan keys;
- $$A$$: actual ledger run with the actual keys.

$$
\underbrace{A-E}_{\text{total}}
=\underbrace{(V_{\text{act}}-V_{\text{plan}})\,u_E}_{\text{volume}}
+\underbrace{A_{pk}-E-(V_{\text{act}}-V_{\text{plan}})u_E}_{\text{unit cost}}
+\underbrace{A-A_{pk}}_{\text{allocation drift}} .
$$

The identity holds exactly: the volume term is rounded to the cent and the unit-cost term
is computed as the residual. Approved reclassifications are applied to both $$A$$ and
$$A_{pk}$$, so the drift term measures the keys alone. When keys match the plan, drift is
only the rounding of per-posting splits (a few cents).

## 9. Rolling forecast (`controls_and_forecast.rolling_forecast`)

Base maintenance unit cost $$\bar u$$ = actual attributable maintenance of the last three
closed months divided by their policies in force (CHF per policy per month). The
forecast for the $$k$$-th next quarter is $$\bar u\,(1+i)^{k/4}$$ with $$i=2\%$$ a year by
default. This is the expense assumption an actuarial cash-flow model would read.

## 10. What the review agent may and may not do

The agent only writes proposals. It cannot change an amount, a key or a bucket. A
proposal takes effect when a named controller sets it in `decisions.json` and the lock
step re-runs sections 2 to 8 in full. Only postings caught by rule 4 can be reclassified
(`allocate_month` raises otherwise). Claude output is schema-validated per posting, and
commentary is discarded if it quotes a figure of four or more digits that is not in the
Audit Pack.
