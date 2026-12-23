# Data and method decisions

## Cleaning decisions

| Issue | Before | Affected | After | Detection | Fix and reason |
|---|---:|---:|---:|---|---|
| UTC timestamp rows | 340,249 | 102,224 | 340,249 | created_at ends in Z; all such rows are legacy_pos | Convert UTC to Asia/Kolkata before duplicate matching and night labels |
| Non-canonical city spellings | 340,249 | 102,359 | 340,249 | Raw city differs from trimmed canonical alias mapping | Map aliases to the four store-dimension city names |
| Duplicate order rows | 340,249 | 3,702 | 336,547 | 1,133 raw full-row duplicates; 3,702 duplicates after time/city normalization; 3,702 duplicate order_id rows | Normalize time/city first, prove repeated IDs match, retain one app-provenance row |
| Test orders | 336,547 | 900 | 335,647 | is_test rows: 917 raw / 900 unique after dedup; missing customer keys checked against customer dimension | Exclude is_test rows; do not remove valid orders solely for missing-key status |
| Refund rows | 335,647 | 10,005 | 325,642 | 10,128 raw refund rows / 10,005 unique after dedup; negative GMV and -R order ID suffix | Link all refunds to delivered base order, add positive refunded_gmv, exclude refund rows |
| Cancelled orders | 325,642 | 8,661 | 316,981 | Status counts after dedup: {'DELIVERED': 316981, 'REFUNDED': 10005, 'CANCELLED': 8661} | Exclude cancelled records; answer business questions on delivered orders only |
| Promo code/value inconsistencies | 336,547 | 0 | 336,547 | Unknown codes=0; code with zero discount=0; discount without code=0 | Preserve recorded discount/fee amounts; no code is inferred or overwritten |
| Null or impossible delivery-time fields | 316,981 | 0 | 316,981 | Checked delivered rows for null, zero, or negative delivery durations | No delivered rows had these values; fail the pipeline if this changes |
| Impossible delivered-order financial values | 316,981 | 0 | 316,981 | Checked GMV, discount, delivery fee, and linked refund ranges | No delivered rows had these values; fail the pipeline if this changes |
| Missing customer dimension references | 336,547 | 900 | 336,547 | Order customer_id absent from customers.csv | Retain only as diagnostic; test flag is the exclusion rule |

## Reconciliation

| Stage | Rows |
|---|---:|
| Raw order rows | 340,249 |
| After timestamp/city normalization | 340,249 |
| After duplicate order removal | 336,547 |
| After test-order removal | 335,647 |
| After refund rows separated | 325,642 |
| After cancelled rows removed | 316,981 |
| Final cleaned delivered orders | 316,981 |

## Assumptions

- `created_at` ending in `Z` and `source_system=legacy_pos` identifies UTC; all naive `app` timestamps are IST. The full source was checked for this one-to-one rule before conversion.
- City aliases are mapped using the store/city dimension: BLR/Bangalore → Bengaluru, Bombay → Mumbai, Gurgaon → Gurugram, and Hyd → Hyderabad.
- An order row is a duplicate when its canonicalized fields match. Duplicate `order_id`s are then removed, keeping the app copy where available. This preserves one real order after timezone and city normalization.
- Refund rows carry the original order ID with `-R`; their negative GMV is stored as a positive `refunded_gmv` on the delivered order, and refund rows never count as orders.
- `is_test=True` is the authoritative test-order flag. Missing customer dimension matches are used as a cross-check, not an independent exclusion rule.
- Missing promo code means no promotion. The recorded `discount` and `delivery_fee` are used as supplied; codes or values are not reverse-engineered from labels.
- Store metadata has no dated operating schedule. Every `night_enabled=True` store is assumed open each calendar night from launch through the maximum normalized raw-order date, including zero-order nights.
- Merchandise contribution is `22% × (GMV − discount − refunded GMV) + delivery fee`. Fixed night-store expense is allocated first within each store-night; costs from zero-order store-nights are allocated to that city's night orders over the observed period. This retains otherwise stranded fixed expense in contribution margin.
- The experiment is intention-to-treat across every assigned customer, including people with no orders. Night margin per assigned user includes the treatment-specific observed delivery fee and an equal per-assigned-user share of any city store-night expense that cannot be allocated to an order.
- The supplied brief says 16 weeks, but observed data bounds determine the actual calendar period; all launch comparisons use the exact 28 September 2026 IST cutoff.

Generated from the source audit by `src/clean.py`.
