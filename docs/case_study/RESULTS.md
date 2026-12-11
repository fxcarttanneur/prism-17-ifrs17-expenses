# Case study results (generated)

Produced by `python case_study/run_case_study.py`. Do not edit by hand.

## Summary

```json
{
  "environment": {
    "python": "3.13.18",
    "machine": "x86_64",
    "system": "Linux"
  },
  "months": 12,
  "postings": 1521,
  "gl_total": "71731578.40",
  "total_machine_seconds_12_cycles": 7.53,
  "max_machine_seconds_one_cycle": 1.09,
  "reconciliation_checks": 120,
  "reconciliation_max_abs_diff": "0.00",
  "exceptions": 30,
  "exceptions_amount": "1103069.16",
  "agent_recommended_reclassifications": 7,
  "reclassified_amount": "193053.00",
  "unevidenced_attributable_without_fallback": "726091.04",
  "alerts": {
    "2026-01": "driver_staleness:ACT",
    "2026-02": "driver_staleness:ACT",
    "2026-03": "driver_staleness:ACT",
    "2026-04": "driver_staleness:ACT",
    "2026-05": "driver_staleness:ACT; driver_staleness:LEG",
    "2026-06": "driver_staleness:ACT; driver_staleness:LEG",
    "2026-07": "key_drift_qoq:ACT",
    "2026-08": "key_drift_qoq:ACT",
    "2026-09": "key_drift_qoq:ACT",
    "2026-12": "driver_staleness:ACT; driver_staleness:LEG"
  },
  "drift_sensitivity": {
    "q3_q4_maintenance_allocation_drift": "189355.73",
    "unit_cost_effect_per_policy_month": "0.3948",
    "year_end_policies_in_force": 82085,
    "illustrative_years": 12,
    "illustrative_discount_rate": "0.02",
    "illustrative_pv_of_future_maintenance_cost_change": "4112888",
    "note": "Illustrative only: flat in-force, no lapses, constant unit cost. Shows the order of magnitude a 4-point key change carries into the expense assumption behind the fulfilment cash flows."
  }
}
```

## Monthly cycle

| month | gl_total | acq_final | maint_final | pnl_final | n_exceptions | reclassified | alerts | recon_max_abs_diff | t_close_s | t_agent_s | t_lock_s |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-01 | 6,089,494.26 | 2,827,339.07 | 2,108,277.72 | 1,153,877.47 | 4 | 1 | driver_staleness:ACT | 0.00 | 0.069 | 0.012 | 0.069 |
| 2026-02 | 5,780,717.49 | 2,589,910.35 | 2,114,651.40 | 1,076,155.74 | 2 | 2 | driver_staleness:ACT | 0.00 | 0.104 | 0.012 | 0.127 |
| 2026-03 | 5,971,162.93 | 2,651,300.46 | 2,148,115.84 | 1,171,746.63 | 3 | 1 | driver_staleness:ACT | 0.00 | 0.156 | 0.012 | 0.159 |
| 2026-04 | 5,944,162.42 | 2,571,502.84 | 2,158,646.49 | 1,214,013.09 | 4 | 1 | driver_staleness:ACT | 0.00 | 0.213 | 0.015 | 0.212 |
| 2026-05 | 5,792,730.10 | 2,495,847.34 | 2,082,397.73 | 1,214,485.03 | 2 | 0 | driver_staleness:ACT; driver_staleness:LEG | 0.00 | 0.243 | 0.009 | 0.252 |
| 2026-06 | 5,905,644.48 | 2,483,601.28 | 2,146,801.85 | 1,275,241.35 | 3 | 0 | driver_staleness:ACT; driver_staleness:LEG | 0.00 | 0.287 | 0.012 | 0.266 |
| 2026-07 | 5,596,474.80 | 2,416,623.00 | 2,048,733.45 | 1,131,118.35 | 4 | 0 | key_drift_qoq:ACT | 0.00 | 0.333 | 0.011 | 0.326 |
| 2026-08 | 5,560,120.53 | 2,498,740.41 | 1,916,193.70 | 1,145,186.42 | 1 | 0 | key_drift_qoq:ACT | 0.00 | 0.355 | 0.01 | 0.35 |
| 2026-09 | 6,220,262.14 | 2,869,625.40 | 2,149,655.21 | 1,200,981.53 | 2 | 0 | key_drift_qoq:ACT | 0.00 | 0.425 | 0.008 | 0.418 |
| 2026-10 | 6,139,301.92 | 2,801,647.15 | 2,199,128.89 | 1,138,525.88 | 2 | 1 |  | 0.00 | 0.462 | 0.017 | 0.468 |
| 2026-11 | 6,301,794.27 | 2,863,466.66 | 2,181,824.37 | 1,256,503.24 | 2 | 1 |  | 0.00 | 0.492 | 0.011 | 0.506 |
| 2026-12 | 6,429,713.06 | 2,899,732.61 | 2,302,856.13 | 1,227,124.32 | 1 | 0 | driver_staleness:ACT; driver_staleness:LEG | 0.00 | 0.55 | 0.01 | 0.534 |

## Counterfactual: no conservative fallback

| month | attributable_with_rule | attributable_without_rule | unevidenced_attributable |
|---|---|---|---|
| 2026-01 | 4,911,059.97 | 4,949,903.78 | 38,843.81 |
| 2026-02 | 4,607,455.71 | 4,656,768.02 | 49,312.31 |
| 2026-03 | 4,803,232.11 | 4,793,390.91 | -9,841.20 |
| 2026-04 | 4,705,455.00 | 4,772,416.40 | 66,961.40 |
| 2026-05 | 4,578,245.07 | 4,640,853.21 | 62,608.14 |
| 2026-06 | 4,630,403.13 | 4,735,846.40 | 105,443.27 |
| 2026-07 | 4,465,356.45 | 4,538,971.57 | 73,615.12 |
| 2026-08 | 4,414,934.11 | 4,524,317.23 | 109,383.12 |
| 2026-09 | 5,019,280.61 | 5,086,745.77 | 67,465.16 |
| 2026-10 | 4,974,445.37 | 5,001,747.41 | 27,302.04 |
| 2026-11 | 5,021,110.08 | 5,138,190.50 | 117,080.42 |
| 2026-12 | 5,202,588.74 | 5,220,506.19 | 17,917.45 |

## Three-way variance, attributable maintenance

| month | expected | actual | volume_variance | unit_cost_variance | allocation_drift | total_variance |
|---|---|---|---|---|---|---|
| 2026-01 | 2,130,753.37 | 2,083,720.90 | 712.76 | -47,745.23 | 0.00 | -47,032.47 |
| 2026-02 | 2,085,453.87 | 2,017,545.36 | 55.36 | -67,963.87 | 0.00 | -67,908.51 |
| 2026-03 | 2,173,567.71 | 2,151,931.65 | -2,085.05 | -19,551.01 | 0.00 | -21,636.06 |
| 2026-04 | 2,129,831.84 | 2,133,952.16 | -4,853.26 | 16,793.36 | -7,819.78 | 4,120.32 |
| 2026-05 | 2,130,595.77 | 2,082,397.73 | -6,575.15 | -34,572.83 | -7,050.06 | -48,198.04 |
| 2026-06 | 2,192,584.06 | 2,146,801.85 | -11,868.94 | -26,238.80 | -7,674.47 | -45,782.21 |
| 2026-07 | 2,024,418.98 | 2,048,733.45 | -13,818.12 | 3,890.73 | 34,241.86 | 24,314.47 |
| 2026-08 | 1,978,587.54 | 1,916,193.70 | -12,999.43 | -82,098.96 | 32,704.55 | -62,393.84 |
| 2026-09 | 2,150,079.23 | 2,149,655.21 | -12,164.67 | -23,593.40 | 35,334.05 | -424.02 |
| 2026-10 | 2,127,392.43 | 2,178,969.47 | -11,417.04 | 34,863.97 | 28,130.11 | 51,577.04 |
| 2026-11 | 2,168,989.05 | 2,163,310.83 | -11,128.07 | -23,189.64 | 28,639.49 | -5,678.22 |
| 2026-12 | 2,253,328.08 | 2,302,856.13 | -12,068.43 | 31,290.81 | 30,305.67 | 49,528.05 |

![Buckets](fig_buckets.png)

![Variance](fig_variance_maintenance.png)

![Runtime](fig_runtime.png)
