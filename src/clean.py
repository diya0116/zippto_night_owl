"""Profile and clean the supplied Zippto source tables."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
RAW = ROOT / "data" / "raw"
if not (RAW / "orders.csv").exists():
    RAW = DATASET
CLEAN = ROOT / "data" / "clean"
LAUNCH = pd.Timestamp("2026-09-28 00:00:00", tz="Asia/Kolkata")

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


def profile_sources() -> pd.DataFrame:
    """Capture row/column quality facts before changing source data."""
    records: list[dict[str, object]] = []
    for path in sorted(RAW.glob("*.csv")):
        frame = pd.read_csv(path, low_memory=False)
        for column in frame.columns:
            values = frame[column]
            examples = values.dropna().astype(str).drop_duplicates().head(5).tolist()
            timestamp_formats = ""
            if "time" in column.lower() or "date" in column.lower():
                observed = values.dropna().astype(str).head(1000)
                labels = set()
                for value in observed:
                    if value.endswith("Z"):
                        labels.add("ISO datetime with UTC Z suffix")
                    elif "T" in value:
                        labels.add("ISO datetime with naive T separator")
                    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                        labels.add("ISO calendar date")
                    elif " " in value:
                        labels.add("naive datetime with space separator")
                    else:
                        labels.add("other")
                timestamp_formats = "; ".join(sorted(labels))
            records.append(
                {
                    "table": path.name,
                    "rows": len(frame),
                    "column": column,
                    "dtype": str(values.dtype),
                    "nulls": int(values.isna().sum()),
                    "distinct": int(values.nunique(dropna=True)),
                    "examples": " | ".join(examples),
                    "timestamp_formats": timestamp_formats,
                }
            )
    cost_path = RAW / "cost_sheet.json"
    if cost_path.exists():
        cost_sheet = json.loads(cost_path.read_text(encoding="utf-8"))
        for key, value in cost_sheet.items():
            records.append(
                {
                    "table": cost_path.name,
                    "rows": len(cost_sheet),
                    "column": key,
                    "dtype": type(value).__name__,
                    "nulls": int(value is None),
                    "distinct": int(value is not None),
                    "examples": str(value),
                    "timestamp_formats": "",
                }
            )
    return pd.DataFrame(records)


def normalize_order_times(frame: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Interpret Z-stamped legacy rows as UTC and naive app rows as IST."""
    raw_time = frame["created_at"].astype(str)
    utc_mask = raw_time.str.endswith("Z")
    expected_utc = frame["source_system"].eq("legacy_pos")
    if not utc_mask.equals(expected_utc):
        raise ValueError("Timestamp suffix and source_system do not agree.")

    ist_time = pd.Series(pd.NaT, index=frame.index, dtype="datetime64[ns]")
    ist_time.loc[utc_mask] = (
        pd.to_datetime(raw_time.loc[utc_mask], format="mixed", utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    ist_time.loc[~utc_mask] = pd.to_datetime(
        raw_time.loc[~utc_mask], format="mixed"
    )
    return ist_time.dt.tz_localize("Asia/Kolkata"), utc_mask


def write_decisions(quality: pd.DataFrame, reconciliation: pd.DataFrame) -> None:
    """Keep the rationale and measured impact of cleaning choices beside the code."""
    quality_rows = "\n".join(
        f"| {r.issue} | {r.count_before:,} | {r.rows_affected:,} | "
        f"{r.count_after:,} | {r.detected} | {r.fix} |"
        for r in quality.itertuples(index=False)
    )
    recon_rows = "\n".join(
        f"| {r.step} | {r.rows:,} |" for r in reconciliation.itertuples(index=False)
    )
    text = f"""# Data and method decisions

## Cleaning decisions

| Issue | Before | Affected | After | Detection | Fix and reason |
|---|---:|---:|---:|---|---|
{quality_rows}

## Reconciliation

| Stage | Rows |
|---|---:|
{recon_rows}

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
"""
    (ROOT / "decisions.md").write_text(text, encoding="utf-8")


def main() -> None:
    CLEAN.mkdir(parents=True, exist_ok=True)
    profile = profile_sources()
    profile.to_csv(CLEAN / "source_profile.csv", index=False)

    raw = pd.read_csv(RAW / "orders.csv", low_memory=False)
    original_rows = len(raw)
    raw_full_duplicates = int(raw.duplicated().sum())
    raw_test_rows = int(raw["is_test"].astype(bool).sum())
    raw_refund_rows = int(raw["status"].eq("REFUNDED").sum())
    utc_mask_count = int(raw["created_at"].astype(str).str.endswith("Z").sum())
    normalized_time, _ = normalize_order_times(raw)
    raw["created_at"] = normalized_time
    raw["city_raw"] = raw["city"]
    raw["city"] = raw["city"].astype(str).str.strip().str.lower().map(CITY_MAP)
    if raw["city"].isna().any():
        raise ValueError("An order city did not match the canonical city map.")
    city_changed = int(
        (raw["city_raw"].astype(str) != raw["city"].astype(str)).sum()
    )

    # Source-system is provenance, not part of order identity.
    identity = raw.drop(columns=["city_raw", "source_system"])
    normalized_full_duplicates = int(identity.duplicated().sum())
    duplicate_ids = int(raw["order_id"].duplicated(keep="first").sum())
    canonical_duplicates = identity.duplicated(
        subset=["order_id"], keep=False
    )
    conflicting_ids = int(
        identity.loc[canonical_duplicates]
        .drop_duplicates()
        .groupby("order_id", dropna=False)
        .size()
        .gt(1)
        .sum()
    )
    if conflicting_ids:
        raise ValueError(
            f"{conflicting_ids} repeated order IDs have conflicting canonical data."
        )
    # Keep the app record for provenance after proving the normalized rows match.
    raw["_source_priority"] = raw["source_system"].eq("app").astype(int)
    raw = raw.sort_values("_source_priority", ascending=False)
    deduped = raw.drop_duplicates("order_id", keep="first").drop(
        columns="_source_priority"
    )
    after_dedup = len(deduped)
    last_observed_order_date = deduped["created_at"].max().date().isoformat()

    customers = pd.read_csv(RAW / "customers.csv", low_memory=False)
    assignments = pd.read_csv(RAW / "experiment_assignment.csv", low_memory=False)
    stores = pd.read_csv(RAW / "stores.csv", low_memory=False)
    riders = pd.read_csv(RAW / "riders.csv", low_memory=False)
    customer_ids = set(customers["customer_id"])
    missing_customer_rows = int((~deduped["customer_id"].isin(customer_ids)).sum())

    tests = deduped["is_test"].astype(bool)
    test_rows = int(tests.sum())
    non_test = deduped.loc[~tests].copy()
    refund_rows = non_test.loc[non_test["status"].eq("REFUNDED")].copy()
    refund_rows["original_order_id"] = refund_rows["order_id"].str.replace(
        r"-R$", "", regex=True
    )
    delivered_ids = set(non_test.loc[non_test["status"].eq("DELIVERED"), "order_id"])
    if not refund_rows["original_order_id"].isin(delivered_ids).all():
        raise ValueError("A refund row does not link to a delivered order.")
    refunded = (
        refund_rows.assign(refunded_gmv=-refund_rows["gmv"])
        .groupby("original_order_id", as_index=False)["refunded_gmv"]
        .sum()
        .rename(columns={"original_order_id": "order_id"})
    )
    delivered = non_test.loc[non_test["status"].eq("DELIVERED")].copy()
    delivered = delivered.merge(refunded, how="left", on="order_id")
    delivered["refunded_gmv"] = delivered["refunded_gmv"].fillna(0.0)
    delivered["net_gmv"] = (
        delivered["gmv"] - delivered["refunded_gmv"]
    )
    delivered["is_night"] = delivered["created_at"].dt.hour.lt(4)
    delivered["hour"] = delivered["created_at"].dt.hour.astype("int8")

    stores["city"] = stores["city"].astype(str).str.strip()
    riders["city"] = riders["city"].astype(str).str.strip()
    assignments["experiment_group"] = assignments["experiment_group"].str.strip()
    if assignments["customer_id"].duplicated().any():
        raise ValueError("Experiment assignment has duplicate customers.")
    if set(assignments["experiment_group"]) != {"control", "free_delivery"}:
        raise ValueError("Unexpected experiment assignment labels.")

    CLEAN.mkdir(parents=True, exist_ok=True)
    delivered.to_parquet(CLEAN / "orders.parquet", index=False)
    customers.to_csv(CLEAN / "customers.csv", index=False)
    assignments.to_csv(CLEAN / "experiment_assignment.csv", index=False)
    stores.to_csv(CLEAN / "stores.csv", index=False)
    riders.to_csv(CLEAN / "riders.csv", index=False)

    promo_unknown = int(
        (~deduped["promo_code"].dropna().isin(["SAVE15", "NIGHT15"])).sum()
    )
    promo_without_discount = int(
        (deduped["promo_code"].notna() & deduped["discount"].eq(0)).sum()
    )
    discount_without_code = int(
        (deduped["promo_code"].isna() & deduped["discount"].gt(0)).sum()
    )
    delivered_missing_minutes = int(delivered["delivered_minutes"].isna().sum())
    delivered_impossible_duration = int(
        (
            delivered["delivered_minutes"].le(0)
            | delivered["promised_minutes"].le(0)
        ).sum()
    )
    if delivered_missing_minutes or delivered_impossible_duration:
        raise ValueError("Delivered rows have missing or impossible delivery times.")
    delivered_financial_issues = int(
        (
            delivered["gmv"].le(0)
            | delivered["discount"].lt(0)
            | delivered["discount"].gt(delivered["gmv"])
            | delivered["delivery_fee"].lt(0)
            | delivered["refunded_gmv"].gt(delivered["gmv"])
        ).sum()
    )
    if delivered_financial_issues:
        raise ValueError("Delivered rows contain impossible financial values.")
    non_test_status_counts = non_test["status"].value_counts()
    refund_separated_rows = len(non_test) - len(refund_rows)
    cancelled_rows = int(non_test_status_counts.get("CANCELLED", 0))

    quality = pd.DataFrame(
        [
            {
                "issue": "UTC timestamp rows",
                "count_before": original_rows,
                "rows_affected": utc_mask_count,
                "count_after": original_rows,
                "detected": "created_at ends in Z; all such rows are legacy_pos",
                "fix": "Convert UTC to Asia/Kolkata before duplicate matching and night labels",
            },
            {
                "issue": "Non-canonical city spellings",
                "count_before": original_rows,
                "rows_affected": city_changed,
                "count_after": original_rows,
                "detected": "Raw city differs from trimmed canonical alias mapping",
                "fix": "Map aliases to the four store-dimension city names",
            },
            {
                "issue": "Duplicate order rows",
                "count_before": original_rows,
                "rows_affected": duplicate_ids,
                "count_after": after_dedup,
                "detected": f"{raw_full_duplicates:,} raw full-row duplicates; {normalized_full_duplicates:,} duplicates after time/city normalization; {duplicate_ids:,} duplicate order_id rows",
                "fix": "Normalize time/city first, prove repeated IDs match, retain one app-provenance row",
            },
            {
                "issue": "Test orders",
                "count_before": after_dedup,
                "rows_affected": test_rows,
                "count_after": len(non_test),
                "detected": f"is_test rows: {raw_test_rows:,} raw / {test_rows:,} unique after dedup; missing customer keys checked against customer dimension",
                "fix": "Exclude is_test rows; do not remove valid orders solely for missing-key status",
            },
            {
                "issue": "Refund rows",
                "count_before": len(non_test),
                "rows_affected": len(refund_rows),
                "count_after": refund_separated_rows,
                "detected": f"{raw_refund_rows:,} raw refund rows / {len(refund_rows):,} unique after dedup; negative GMV and -R order ID suffix",
                "fix": "Link all refunds to delivered base order, add positive refunded_gmv, exclude refund rows",
            },
            {
                "issue": "Cancelled orders",
                "count_before": refund_separated_rows,
                "rows_affected": cancelled_rows,
                "count_after": len(delivered),
                "detected": f"Status counts after dedup: {non_test_status_counts.to_dict()}",
                "fix": "Exclude cancelled records; answer business questions on delivered orders only",
            },
            {
                "issue": "Promo code/value inconsistencies",
                "count_before": after_dedup,
                "rows_affected": promo_unknown + promo_without_discount + discount_without_code,
                "count_after": after_dedup,
                "detected": f"Unknown codes={promo_unknown}; code with zero discount={promo_without_discount}; discount without code={discount_without_code}",
                "fix": "Preserve recorded discount/fee amounts; no code is inferred or overwritten",
            },
            {
                "issue": "Null or impossible delivery-time fields",
                "count_before": len(delivered),
                "rows_affected": delivered_missing_minutes + delivered_impossible_duration,
                "count_after": len(delivered),
                "detected": "Checked delivered rows for null, zero, or negative delivery durations",
                "fix": "No delivered rows had these values; fail the pipeline if this changes",
            },
            {
                "issue": "Impossible delivered-order financial values",
                "count_before": len(delivered),
                "rows_affected": delivered_financial_issues,
                "count_after": len(delivered),
                "detected": "Checked GMV, discount, delivery fee, and linked refund ranges",
                "fix": "No delivered rows had these values; fail the pipeline if this changes",
            },
            {
                "issue": "Missing customer dimension references",
                "count_before": after_dedup,
                "rows_affected": missing_customer_rows,
                "count_after": after_dedup,
                "detected": "Order customer_id absent from customers.csv",
                "fix": "Retain only as diagnostic; test flag is the exclusion rule",
            },
        ]
    )
    quality.to_csv(CLEAN / "data_quality.csv", index=False)

    reconciliation = pd.DataFrame(
        [
            {"step": "Raw order rows", "rows": original_rows},
            {"step": "After timestamp/city normalization", "rows": original_rows},
            {"step": "After duplicate order removal", "rows": after_dedup},
            {"step": "After test-order removal", "rows": len(non_test)},
            {
                "step": "After refund rows separated",
                "rows": refund_separated_rows,
            },
            {"step": "After cancelled rows removed", "rows": len(delivered)},
            {"step": "Final cleaned delivered orders", "rows": len(delivered)},
        ]
    )
    reconciliation.to_csv(CLEAN / "reconciliation.csv", index=False)

    summary = pd.DataFrame(
        [
            ("raw_order_rows", original_rows),
            ("raw_utc_rows", utc_mask_count),
            ("duplicate_order_rows_removed", duplicate_ids),
            ("test_order_rows_removed", test_rows),
            ("raw_test_order_rows", raw_test_rows),
            ("refund_rows_linked", len(refund_rows)),
            ("raw_refund_rows", raw_refund_rows),
            ("cancelled_rows_removed", cancelled_rows),
            ("clean_delivered_orders", len(delivered)),
            ("last_delivered_order_date", delivered["created_at"].max().date().isoformat()),
            ("last_observed_order_date", last_observed_order_date),
            ("missing_customer_reference_rows", missing_customer_rows),
            ("raw_full_row_duplicates", raw_full_duplicates),
            ("normalized_full_row_duplicates", normalized_full_duplicates),
        ],
        columns=["metric", "value"],
    )
    summary.to_csv(CLEAN / "cleaning_summary.csv", index=False)
    write_decisions(quality, reconciliation)
    print("Source profiles:", len(profile), "columns across source tables")
    print(reconciliation.to_string(index=False))
    print("UTC rows:", utc_mask_count, "| duplicate order rows removed:", duplicate_ids)
    print("Test rows:", test_rows, "| refunds linked:", len(refund_rows))
    print("Final delivered orders:", len(delivered))


if __name__ == "__main__":
    main()
