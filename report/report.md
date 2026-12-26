# CFO memo: midnight-to-4 AM delivery

**Decision:** Do not scale the free-delivery offer yet. Keep the night service as a measured pilot, fix the weakest city/hour economics, and retest a fee or basket threshold before expanding.

## Evidence

1. Night contribution is INR -25.62 per delivered order after rider, packaging, and every night-enabled store-night cost.
2. The weakest city is Hyderabad at INR -56.49 per night order.
3. Free delivery changes night orders per assigned user by 14.85% (95% bootstrap CI 10.18% to 19.58%). Total-margin ITT changes by INR -14.78 per assigned user (95% CI INR -19.23 to -10.38).

## Risks and what to monitor

This randomized test estimates the effect of free delivery among assigned users; it does not estimate the causal effect of night-service availability because both groups could order at night. Customer tenure differed by about 3 days at baseline (p=0.0088), so check a covariate-adjusted sensitivity before using the exact effect size. Monitor weekly assigned-user night orders, total orders and total contribution margin (including delivery-fee revenue), city/hour margin, AOV, repeat behaviour, and whether the lift persists after the novelty period. Interpret subgroup and weekly differences cautiously; the launch window is short, margins depend on the assumed all-night store schedule, and the fixed-cost allocation affects unit economics.

---


# Zippto Night Owl: analysis report

## Executive readout

Since 28 September 2026 IST, night orders average INR -25.62 contribution per delivered order versus INR 53.00 for day orders. The worst night city is Hyderabad at INR -56.49 per night order. The free-delivery assignment changes night orders per assigned user by 14.85% (bootstrap 95% CI 10.18% to 19.58%); see the complete user-level analysis and caveats below.

## 1. Data quality and reconciliation

Raw tables were profiled in `data/clean/source_profile.csv` for row counts, inferred dtypes, nulls, distinct counts, representative values, and timestamp formats. The `created_at` source contract was checked: Z-stamped legacy POS rows are UTC; naive app timestamps are IST. Conversion to IST and city canonicalization happen before duplicate matching and before night labeling.

| issue                                       |   count_before |   rows_affected |   count_after | detected                                                                                                     | fix                                                                                      |
|:--------------------------------------------|---------------:|----------------:|--------------:|:-------------------------------------------------------------------------------------------------------------|:-----------------------------------------------------------------------------------------|
| UTC timestamp rows                          |         340249 |          102224 |        340249 | created_at ends in Z; all such rows are legacy_pos                                                           | Convert UTC to Asia/Kolkata before duplicate matching and night labels                   |
| Non-canonical city spellings                |         340249 |          102359 |        340249 | Raw city differs from trimmed canonical alias mapping                                                        | Map aliases to the four store-dimension city names                                       |
| Duplicate order rows                        |         340249 |            3702 |        336547 | 1,133 raw full-row duplicates; 3,702 duplicates after time/city normalization; 3,702 duplicate order_id rows | Normalize time/city first, prove repeated IDs match, retain one app-provenance row       |
| Test orders                                 |         336547 |             900 |        335647 | is_test rows: 917 raw / 900 unique after dedup; missing customer keys checked against customer dimension     | Exclude is_test rows; do not remove valid orders solely for missing-key status           |
| Refund rows                                 |         335647 |           10005 |        325642 | 10,128 raw refund rows / 10,005 unique after dedup; negative GMV and -R order ID suffix                      | Link all refunds to delivered base order, add positive refunded_gmv, exclude refund rows |
| Cancelled orders                            |         325642 |            8661 |        316981 | Status counts after dedup: {'DELIVERED': 316981, 'REFUNDED': 10005, 'CANCELLED': 8661}                       | Exclude cancelled records; answer business questions on delivered orders only            |
| Promo code/value inconsistencies            |         336547 |               0 |        336547 | Unknown codes=0; code with zero discount=0; discount without code=0                                          | Preserve recorded discount/fee amounts; no code is inferred or overwritten               |
| Null or impossible delivery-time fields     |         316981 |               0 |        316981 | Checked delivered rows for null, zero, or negative delivery durations                                        | No delivered rows had these values; fail the pipeline if this changes                    |
| Impossible delivered-order financial values |         316981 |               0 |        316981 | Checked GMV, discount, delivery fee, and linked refund ranges                                                | No delivered rows had these values; fail the pipeline if this changes                    |
| Missing customer dimension references       |         336547 |             900 |        336547 | Order customer_id absent from customers.csv                                                                  | Retain only as diagnostic; test flag is the exclusion rule                               |

Reconciliation from the full raw file:

| step                               |   rows |
|:-----------------------------------|-------:|
| Raw order rows                     | 340249 |
| After timestamp/city normalization | 340249 |
| After duplicate order removal      | 336547 |
| After test-order removal           | 335647 |
| After refund rows separated        | 325642 |
| After cancelled rows removed       | 316981 |
| Final cleaned delivered orders     | 316981 |

Refund rows are separately linked by the `-R` suffix, their negative GMV is retained as positive `refunded_gmv` on the original delivered order, and they are never included in order counts. Net GMV for Q2 is `GMV - refunded_gmv`. Test rows use the explicit `is_test` flag. Cancelled and refund records do not enter the delivered-order analysis.

## 2. Unit economics

The cost-sheet formula is applied at order level: merchandise contribution = 22% × (GMV − discount − refunded GMV); add the recorded delivery fee; subtract hour-specific rider cost and INR 7 packaging. The fee waiver is represented by the actual zero delivery fee for treated orders. Since launch, each night-enabled store has a INR 2,300 fixed cost for every calendar night through the last observed order date (57 dates). Each active store-night's cost is divided by its night-order count. Zero-order store-night expenses are retained and allocated across the city's night orders over the observed period; their total appears separately in the waterfall.

| Period | GMV | Discount | Refunded GMV | Product gross margin | Delivery fees | Rider | Packaging | Store fixed costs | Contribution margin |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Night | INR 13,940,154.26 | INR 318,078.94 | INR 378,998.28 | INR 2,913,476.95 | INR 339,725.00 | INR 1,701,894.00 | INR 205,401.00 | INR 2,097,600.00 | INR -751,693.05 |
| Day | INR 83,063,651.18 | INR 1,693,106.82 | INR 1,503,782.75 | INR 17,570,687.55 | INR 2,165,745.00 | INR 5,026,270.00 | INR 1,010,681.00 | INR 6,047,688.66 | INR 7,651,792.89 |

| Period | Margin per delivered order |
|---|---:|
| Night | INR -25.62 |
| Day | INR 53.00 |

### By hour band

| hour_band   |   orders |     gmv_inr |   net_revenue_inr |   contribution_margin_inr |   margin_per_order_inr |
|:------------|---------:|------------:|------------------:|--------------------------:|-----------------------:|
| 00-01       |    12281 |  5841368.25 |        1362247.64 |                -312179.59 |                 -25.42 |
| 01-02       |     8796 |  4164579.29 |         973066.60 |                -225746.37 |                 -25.66 |
| 02-03       |     5303 |  2519532.77 |         589521.20 |                -135640.12 |                 -25.58 |
| 03-04       |     2963 |  1414673.95 |         328366.51 |                 -78126.97 |                 -26.37 |
| 06-09       |     8626 |  4953847.31 |        1176589.25 |                 457562.91 |                  53.04 |
| 09-12       |    21919 | 12564076.76 |        2985032.62 |                1173855.37 |                  53.55 |
| 12-15       |    23278 | 13506115.37 |        3205518.85 |                1272437.68 |                  54.66 |
| 15-18       |    26356 | 15145207.10 |        3601492.64 |                1419191.87 |                  53.85 |
| 18-21       |    37835 | 21697483.21 |        5158384.08 |                2015419.79 |                  53.27 |
| 21-24       |    26369 | 15196921.43 |        3609415.11 |                1313325.26 |                  49.81 |

### By city

| city      | period   |   orders |     gmv_inr |   net_gmv_inr |   contribution_margin_inr |   margin_per_order_inr |
|:----------|:---------|---------:|------------:|--------------:|--------------------------:|-----------------------:|
| Bengaluru | day      |    48679 | 27962302.45 |   27450950.65 |                3141499.12 |                  64.53 |
| Bengaluru | night    |    10070 |  4806626.25 |    4672821.09 |                 -56452.86 |                  -5.61 |
| Gurugram  | day      |    25770 | 14882048.36 |   14615217.51 |                 946075.77 |                  36.71 |
| Gurugram  | night    |     5239 |  2469618.56 |    2402155.15 |                -289421.90 |                 -55.24 |
| Hyderabad | day      |    25581 | 14712791.02 |   14453824.82 |                 863845.08 |                  33.77 |
| Hyderabad | night    |     5061 |  2420228.80 |    2362027.70 |                -285900.42 |                 -56.49 |
| Mumbai    | day      |    44353 | 25506509.35 |   25039875.45 |                2700372.93 |                  60.88 |
| Mumbai    | night    |     8973 |  4243680.65 |    4124152.04 |                -119917.87 |                 -13.36 |

Night orders are contribution-negative on average after fixed store costs. Every city shown has negative total night-period margin per order. Negative night hour bands (if any): 00-01, 01-02, 02-03, 03-04.

### Simple break-even scenarios

The table uses observed order mix and discounts by city. Orders per store-night to cover the fixed INR 2,300 assumes current average variable contribution per night order; break-even AOV holds current fees/costs constant; break-even delivery fee holds current basket and costs constant. These are one-factor scenarios, not forecasts.

| city      |   observed_orders_per_enabled_store_night |   orders_per_store_night_to_cover_fixed_cost |   observed_aov_inr |   break_even_aov_at_current_fees_inr |   average_delivery_fee_inr |   break_even_fee_at_current_basket_inr |
|:----------|------------------------------------------:|---------------------------------------------:|-------------------:|-------------------------------------:|---------------------------:|---------------------------------------:|
| Bengaluru |                                     44.17 |                                        49.49 |             477.32 |                               502.80 |                      11.75 |                                  17.35 |
| Gurugram  |                                     22.98 |                                        51.28 |             471.39 |                               722.50 |                      11.38 |                                  66.62 |
| Hyderabad |                                     22.20 |                                        48.81 |             478.21 |                               734.99 |                      11.89 |                                  68.38 |
| Mumbai    |                                     39.36 |                                        51.02 |             472.94 |                               533.69 |                      11.33 |                                  24.70 |

At current mix, increasing store-night volume spreads the fixed cost across more orders; increasing average basket or delivery fee improves variable contribution directly. A city with non-positive average variable contribution cannot break even through volume alone. This is a contribution analysis, not a fully-loaded company profit estimate.

Hand-check procedure: select an order in `data/clean/economics.parquet`, multiply `(GMV - discount - refunded_gmv)` by 0.22, add `delivery_fee`, then subtract the rider cost for its IST hour, INR 7 packaging, and its allocated store-night costs. `tests/test_pipeline.py` checks the same waterfall identity and total store-cost reconciliation.

## 3. Twelve business questions

Denominators are explicit in the answer strings: order shares use cleaned delivered orders since launch; repeat rate uses only customers with at least one night order; experiment frequency uses every assigned user, including zero-order users. Query file links are relative to the repository.

| question                                                                  | answer                                                                                                             | query_file   |
|:--------------------------------------------------------------------------|:-------------------------------------------------------------------------------------------------------------------|:-------------|
| How many delivered orders are there after cleaning (all 16 weeks)?        | 316,981 delivered orders                                                                                           | sql/q01.sql  |
| What is net GMV by city since launch, ranked?                             | Bengaluru: INR 32,123,771.74; Mumbai: INR 29,164,027.49; Gurugram: INR 17,017,372.66; Hyderabad: INR 16,815,852.52 | sql/q02.sql  |
| What share of orders since launch are night orders?                       | 16.89% of since-launch delivered orders                                                                            | sql/q03.sql  |
| What is AOV for night and day orders since launch?                        | night: INR 475.08 (n=29,343); day: INR 575.30 (n=144,383)                                                          | sql/q04.sql  |
| What is the on-time percentage for night and day orders since launch?     | night: 80.31% (n=29,343); day: 66.58% (n=144,383)                                                                  | sql/q05.sql  |
| What is contribution margin per order for night and day since launch?     | night: INR -25.62 per order (n=29,343); day: INR 53.00 per order (n=144,383)                                       | sql/q06.sql  |
| Which city has the most negative night contribution margin per order?     | Hyderabad: INR -56.49 per night order (n=5,061)                                                                    | sql/q07.sql  |
| What is the night repeat rate among customers with a night order?         | 85.72% (7,687/8,968 night-ordering customers)                                                                      | sql/q08.sql  |
| What is refunded GMV as a percentage of GMV, night and day?               | night: 2.72% (refunded GMV / GMV); day: 1.81% (refunded GMV / GMV)                                                 | sql/q09.sql  |
| How many duplicate order rows were removed?                               | 3,702 duplicate order rows removed                                                                                 | sql/q10.sql  |
| How many raw order rows have UTC timestamps?                              | 102,224 raw UTC-stamped order rows                                                                                 | sql/q11.sql  |
| What are night orders per assigned user by experiment group and the lift? | Free delivery: 0.7467 orders/assigned user (n=21,098); control: 0.6501 (n=20,902); lift 14.85%                     | sql/q12.sql  |

## 4. Free-delivery experiment

Treatment was randomized by assigned customer. All outcome averages below are intention-to-treat over the full assignment group, including users with no orders. AOV is explicitly conditional on an assigned user having at least one night order; it is not an all-assigned-user average. Welch two-sample tests use user-level outcomes; intervals are percentile bootstrap 95% CIs from 1,000 user resamples per group. Percentage lifts divide the treatment-minus-control difference by the absolute control mean, so an improvement from a negative control margin has a positive relative lift.

### Randomization checks

| check                                  | control_value      | free_delivery_value   |   p_value | interpretation                       |
|:---------------------------------------|:-------------------|:----------------------|----------:|:-------------------------------------|
| Sample ratio mismatch (expected 50/50) | 20902              | 21098                 |  0.3389   | No evidence of sample ratio mismatch |
| City distribution balance (chi-square) | city counts        | city counts           |  0.4925   | No evidence of city imbalance        |
| Pre-launch orders per assigned user    | 3.4141230504257964 | 3.40757417764717      |  0.8257   | No evidence of imbalance             |
| Customer tenure at assignment (days)   | 256.56879724428285 | 253.61716750402883    |  0.008847 | Potential baseline imbalance         |

### User-level effects

| metric                               |   control_mean |   free_delivery_mean |   absolute_lift |   absolute_ci_low |   absolute_ci_high |   percent_lift |   percent_ci_low |   percent_ci_high |   p_value_welch |
|:-------------------------------------|---------------:|---------------------:|----------------:|------------------:|-------------------:|---------------:|-----------------:|------------------:|----------------:|
| Night conversion (ITT)               |         0.2118 |               0.2153 |          0.0035 |           -0.0052 |             0.0110 |         1.6675 |          -2.3995 |            5.2707 |          0.3773 |
| Night orders per assigned user (ITT) |         0.6501 |               0.7467 |          0.0966 |            0.0674 |             0.1251 |        14.8550 |          10.1789 |           19.5813 |          0.0000 |
| Night AOV among night buyers         |       474.3380 |             473.8930 |         -0.4450 |           -6.7811 |             5.2709 |        -0.0938 |          -1.4197 |            1.1207 |          0.8845 |
| Night margin per assigned user (ITT) |        -8.0779 |             -27.6257 |        -19.5478 |          -20.9710 |           -18.1157 |      -241.9897 |        -281.4210 |         -208.3478 |          0.0000 |
| Total orders per assigned user (ITT) |         4.0714 |               4.2006 |          0.1292 |            0.0652 |             0.1976 |         3.1735 |           1.5844 |            4.8771 |          0.0001 |
| Total margin per assigned user (ITT) |       171.7126 |             156.9326 |        -14.7800 |          -19.2250 |           -10.3756 |        -8.6074 |         -11.0585 |           -6.0726 |          0.0000 |

### Weekly night-order lift

| week_start   |   control_orders_per_user |   free_delivery_orders_per_user |   absolute_lift |   absolute_ci_low |   absolute_ci_high |   percent_lift |   percent_ci_low |   percent_ci_high |   p_value_welch |
|:-------------|--------------------------:|--------------------------------:|----------------:|------------------:|-------------------:|---------------:|-----------------:|------------------:|----------------:|
| 2026-09-28   |                    0.0794 |                          0.1084 |          0.0290 |            0.0219 |             0.0363 |        36.5735 |          26.3668 |           48.5463 |          0.0000 |
| 2026-10-05   |                    0.0789 |                          0.1003 |          0.0214 |            0.0147 |             0.0270 |        27.1882 |          18.0600 |           35.4339 |          0.0000 |
| 2026-10-12   |                    0.0851 |                          0.0954 |          0.0103 |            0.0037 |             0.0169 |        12.0466 |           4.2264 |           20.7303 |          0.0023 |
| 2026-10-19   |                    0.0790 |                          0.0904 |          0.0114 |            0.0048 |             0.0177 |        14.4234 |           5.6792 |           23.8153 |          0.0004 |
| 2026-10-26   |                    0.0801 |                          0.0883 |          0.0082 |            0.0019 |             0.0144 |        10.1906 |           2.3911 |           18.8830 |          0.0112 |
| 2026-11-02   |                    0.0815 |                          0.0917 |          0.0102 |            0.0036 |             0.0164 |        12.5093 |           4.3361 |           21.0379 |          0.0017 |
| 2026-11-09   |                    0.0819 |                          0.0880 |          0.0061 |           -0.0006 |             0.0117 |         7.4668 |          -0.6547 |           14.9455 |          0.0620 |
| 2026-11-16   |                    0.0843 |                          0.0842 |         -0.0000 |           -0.0059 |             0.0060 |        -0.0289 |          -6.7250 |            7.2855 |          0.9940 |

The weekly night-order lift declines from 36.57% in the first week to -0.03% in the last week (last-week 95% CI -6.72% to 7.29%); this is consistent with novelty fading, but weekly estimates are noisy. Cannibalization is tested with total delivered orders and total contribution margin per assigned user (day plus night), not night orders alone. Percentage effects use the absolute control mean as their denominator, so an improvement from a negative control margin has a positive relative lift.

Limits: free delivery is randomized, while night-service availability is common to both groups, so this experiment does not identify whether offering night service itself creates a habit. Tenure differs modestly at baseline (about 3 days; p=0.0088), so a covariate-adjusted sensitivity is prudent even though pre-launch order behaviour and city balance are similar. Users could also see treatment spillovers, repeated assignment units are customers (not orders), short-run novelty may not persist, and concurrent promotions, seasonality, incomplete assignment, or a few extreme users can change estimates. Statistical uncertainty is reflected in the confidence intervals; results are not a long-term profit guarantee.

## Bonus: Do night users also order more during the day?

Among all assigned users, compare each user's since-launch day-order count by whether that user placed any night order. This is a descriptive segment comparison, not a causal effect: night use is self-selected and may identify customers who were already more active.

| segment                               |   assigned_users |   day_orders_per_user |   night_minus_non_night_ci_low |   night_minus_non_night_ci_high |   descriptive_p_value |
|:--------------------------------------|-----------------:|----------------------:|-------------------------------:|--------------------------------:|----------------------:|
| No night order since launch           |            33032 |                3.4373 |                       nan      |                        nan      |              nan      |
| At least one night order since launch |             8968 |                3.4391 |                        -0.0703 |                          0.0755 |                0.9602 |

## 5. Dashboard

The Streamlit app is in `app/streamlit_app.py`; it reads the same compact cleaned parquet and generated cost outputs as this report. Deploy using the instructions in `README.md`. A public live URL is not available until the repository is published and deployed.

## 6. AI judgment (M7)

- **Where AI helped:** organizing the reproducible cleaning, SQL, economics, experiment, and dashboard workflow.
- **Verification:** raw-to-clean row reconciliation, duplicate normalization checks, order-level margin arithmetic, fixed-store-cost reconciliation including idle nights, and independent pandas-versus-DuckDB answer checks are saved with the outputs. The experiment is computed at assigned-user level with zero-order users retained.
- **One genuine AI error caught and fixed:** the first economics draft assumed the packaging-cost JSON key ended in `_inr`. The supplied cost sheet uses `packaging_cost_per_order`; execution raised a `KeyError`, and I checked the source file and corrected the key before accepting any economics outputs.
- **Your review placeholder:** **[Add any other real mistake you personally catch while reviewing; do not invent one.]**

## Reproducibility

Run `python src/clean.py && python src/economics.py && python src/experiment.py` from the repository root. Tests: `python -m unittest discover -s tests`.
