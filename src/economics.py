"""Build order-level contribution and answer the first eleven questions."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "dataset"
if not (RAW / "orders.csv").exists():
    RAW = ROOT / "data" / "raw"
CLEAN = ROOT / "data" / "clean"
ANSWERS = ROOT / "answers"
LAUNCH_DATE = pd.Timestamp("2026-09-28", tz="Asia/Kolkata")


def build_order_economics() -> tuple[pd.DataFrame, pd.DataFrame]:
    orders = pd.read_parquet(CLEAN / "orders.parquet")
    stores = pd.read_csv(CLEAN / "stores.csv")
    rider_costs = pd.read_csv(RAW / "cost_rider_by_hour.csv")
    cost_sheet = json.loads((RAW / "cost_sheet.json").read_text(encoding="utf-8"))
    orders["night_date"] = orders["created_at"].dt.date

    cleaning_summary = pd.read_csv(CLEAN / "cleaning_summary.csv").set_index("metric")
    last_night = pd.Timestamp(
        cleaning_summary.loc["last_observed_order_date", "value"]
    ).date()
    nights = pd.date_range(
        LAUNCH_DATE.tz_localize(None).normalize(), pd.Timestamp(last_night), freq="D"
    )
    open_stores = stores.loc[stores["night_enabled"].astype(bool), ["store_id", "city"]]
    calendar = open_stores.merge(
        pd.DataFrame({"night_date": nights.date}), how="cross"
    )
    night_orders = orders.loc[
        orders["is_night"] & orders["created_at"].ge(LAUNCH_DATE)
    ]
    order_counts = (
        night_orders.groupby(["store_id", "night_date"])
        .size()
        .rename("night_orders")
        .reset_index()
    )
    calendar = calendar.merge(
        order_counts, how="left", on=["store_id", "night_date"]
    )
    calendar["night_orders"] = calendar["night_orders"].fillna(0).astype(int)
    calendar["fixed_cost_inr"] = float(
        cost_sheet["night_store_cost_per_store_per_night_inr"]
    )
    calendar["allocated_per_order_inr"] = calendar["fixed_cost_inr"].div(
        calendar["night_orders"].where(calendar["night_orders"].gt(0))
    ).fillna(0.0)
    calendar["stranded_cost_inr"] = calendar["fixed_cost_inr"].where(
        calendar["night_orders"].eq(0), 0.0
    )

    active_costs = calendar.loc[
        calendar["night_orders"].gt(0),
        ["store_id", "night_date", "allocated_per_order_inr"],
    ]
    orders = orders.merge(
        active_costs, how="left", on=["store_id", "night_date"]
    )
    orders["allocated_per_order_inr"] = orders["allocated_per_order_inr"].fillna(0.0)

    # Empty store-nights still cost money; spread that stranded city cost over
    # that city's night orders so the reported contribution includes it.
    stranded_by_city = (
        calendar.groupby("city")["stranded_cost_inr"].sum().rename("stranded_city_cost")
    )
    city_night_counts = (
        night_orders.groupby("city").size().rename("city_night_orders")
    )
    all_night_count = int(len(night_orders))
    no_order_city_cost = float(
        stranded_by_city.loc[
            ~stranded_by_city.index.isin(city_night_counts.index)
        ].sum()
    )
    global_stranded_share = (
        no_order_city_cost / all_night_count if all_night_count else 0.0
    )
    city_cost_share = (
        stranded_by_city.sub(
            stranded_by_city.index.map(
                lambda city: (
                    no_order_city_cost
                    if city not in city_night_counts.index
                    else 0.0
                )
            )
        )
        .div(city_night_counts)
        .fillna(0.0)
    )
    orders["stranded_cost_per_order_inr"] = 0.0
    city_night_mask = orders["is_night"] & orders["created_at"].ge(LAUNCH_DATE)
    orders.loc[city_night_mask, "stranded_cost_per_order_inr"] = (
        orders.loc[city_night_mask, "city"]
        .map(city_cost_share)
        .fillna(0.0)
        .astype(float)
        + global_stranded_share
    )

    rider_map = rider_costs.set_index("hour")["rider_cost_per_order"]
    orders["rider_cost_inr"] = orders["hour"].map(rider_map)
    if orders["rider_cost_inr"].isna().any():
        raise ValueError("A delivered order has no rider cost for its hour.")
    orders["packaging_cost_inr"] = float(cost_sheet["packaging_cost_per_order"])
    orders["product_margin_rate"] = float(cost_sheet["gross_margin_on_goods"])
    orders["net_revenue_inr"] = (
        orders["product_margin_rate"]
        * (orders["gmv"] - orders["discount"] - orders["refunded_gmv"])
        + orders["delivery_fee"]
    )
    orders["contribution_margin_inr"] = (
        orders["net_revenue_inr"]
        - orders["rider_cost_inr"]
        - orders["packaging_cost_inr"]
        - orders["allocated_per_order_inr"]
        - orders["stranded_cost_per_order_inr"]
    )
    orders["hour_band"] = orders["hour"].map(hour_band)

    # Store fixed costs without any order are included through a city allocation
    # above; this check prevents a hidden loss in the reported waterfall.
    fixed_cost_total = float(calendar["fixed_cost_inr"].sum())
    allocated_total = float(
        (
            orders.loc[city_night_mask, "allocated_per_order_inr"]
            + orders.loc[city_night_mask, "stranded_cost_per_order_inr"]
        ).sum()
    )
    if abs(fixed_cost_total - allocated_total) > 0.01:
        raise AssertionError(
            f"Night fixed costs do not reconcile: {fixed_cost_total} vs {allocated_total}"
        )

    calendar.to_csv(CLEAN / "store_night_calendar.csv", index=False)
    orders.to_parquet(CLEAN / "economics.parquet", index=False)
    return orders, calendar


def hour_band(hour: int) -> str:
    if hour < 4:
        return f"{hour:02d}-{hour + 1:02d}"
    if hour < 6:
        return "04-06"
    if hour < 9:
        return "06-09"
    if hour < 12:
        return "09-12"
    if hour < 15:
        return "12-15"
    if hour < 18:
        return "15-18"
    if hour < 21:
        return "18-21"
    return "21-24"


def run_sql_questions(orders: pd.DataFrame, economics: pd.DataFrame) -> dict[int, pd.DataFrame]:
    assignments = pd.read_csv(CLEAN / "experiment_assignment.csv")
    cleaning_summary = pd.read_csv(CLEAN / "cleaning_summary.csv")
    connection = duckdb.connect()
    connection.register("orders", orders)
    connection.register("economics", economics)
    connection.register("assignments", assignments)
    connection.register("cleaning_summary", cleaning_summary)
    results: dict[int, pd.DataFrame] = {}
    output_dir = ANSWERS / "sql_outputs"
    output_dir.mkdir(parents=True, exist_ok=True)
    for question_number in range(1, 12):
        query_path = ROOT / "sql" / f"q{question_number:02d}.sql"
        result = connection.execute(query_path.read_text(encoding="utf-8")).fetchdf()
        result.to_csv(output_dir / f"q{question_number:02d}.csv", index=False)
        results[question_number] = result
    connection.close()
    return results


def pandas_cross_checks(
    orders: pd.DataFrame, economics: pd.DataFrame, results: dict[int, pd.DataFrame]
) -> pd.DataFrame:
    launch_orders = orders.loc[
        orders["created_at"].ge(pd.Timestamp("2026-09-28", tz="Asia/Kolkata"))
    ]
    launch_economics = economics.loc[
        economics["created_at"].ge(pd.Timestamp("2026-09-28", tz="Asia/Kolkata"))
    ]
    checks: list[dict[str, object]] = []

    def check(number: int, expected: object, observed: object) -> None:
        if isinstance(expected, (float, int)) and isinstance(observed, (float, int)):
            passed = abs(float(expected) - float(observed)) < 1e-7
        else:
            passed = expected == observed
        checks.append(
            {
                "query": f"q{number:02d}.sql",
                "pandas_value": expected,
                "duckdb_value": observed,
                "passed": passed,
            }
        )

    check(1, len(orders), int(results[1].iloc[0, 0]))
    pandas_q2 = (
        launch_orders.groupby("city")["net_gmv"].sum().sort_values(ascending=False)
    )
    sql_q2 = results[2].set_index("city")["net_gmv_inr"]
    for city, city_value in pandas_q2.items():
        check(2, float(city_value), float(sql_q2.loc[city]))
    night = launch_orders["is_night"]
    check(
        3,
        float(night.mean() * 100),
        float(results[3].iloc[0]["night_order_share_pct"]),
    )
    pandas_aov = launch_orders.assign(period=night.map({True: "night", False: "day"}))
    for period, group in pandas_aov.groupby("period"):
        row = results[4].set_index("period").loc[period]
        check(4, float(group["gmv"].mean()), float(row["average_order_value_inr"]))
    pandas_ontime = launch_orders.assign(
        on_time=launch_orders["delivered_minutes"].le(
            launch_orders["promised_minutes"]
        ),
        period=night.map({True: "night", False: "day"}),
    )
    for period, group in pandas_ontime.groupby("period"):
        row = results[5].set_index("period").loc[period]
        check(5, float(group["on_time"].mean() * 100), float(row["on_time_pct"]))
    pandas_margin = launch_economics.assign(
        period=launch_economics["is_night"].map({True: "night", False: "day"})
    )
    for period, group in pandas_margin.groupby("period"):
        row = results[6].set_index("period").loc[period]
        check(
            6,
            float(group["contribution_margin_inr"].mean()),
            float(row["margin_per_order_inr"]),
        )
    night_margin = pandas_margin.loc[pandas_margin["period"].eq("night")]
    city_margin = night_margin.groupby("city")["contribution_margin_inr"].mean()
    check(
        7,
        str(city_margin.idxmin()),
        str(results[7].iloc[0]["city"]),
    )
    customers = launch_orders.loc[launch_orders["is_night"]].groupby("customer_id").size()
    repeat_rate = float(customers.ge(2).mean() * 100)
    check(8, repeat_rate, float(results[8].iloc[0]["repeat_rate_pct"]))
    for period, group in pandas_aov.groupby("period"):
        row = results[9].set_index("period").loc[period]
        check(
            9,
            float(group["refunded_gmv"].sum() / group["gmv"].sum() * 100),
            float(row["refunded_gmv_pct"]),
        )
    summary = pd.read_csv(CLEAN / "cleaning_summary.csv").set_index("metric")["value"]
    check(10, int(summary["duplicate_order_rows_removed"]), int(results[10].iloc[0, 0]))
    check(11, int(summary["raw_utc_rows"]), int(results[11].iloc[0, 0]))

    frame = pd.DataFrame(checks)
    frame.to_csv(CLEAN / "sql_pandas_cross_checks.csv", index=False)
    if not frame["passed"].all():
        raise AssertionError(frame.loc[~frame["passed"]].to_string(index=False))
    return frame


def make_hour_and_city_summaries(economics: pd.DataFrame) -> None:
    cost_sheet = json.loads((RAW / "cost_sheet.json").read_text(encoding="utf-8"))
    launch = economics.loc[
        economics["created_at"].ge(pd.Timestamp("2026-09-28", tz="Asia/Kolkata"))
    ].copy()
    for column, filename in [("hour_band", "economics_by_hour.csv")]:
        summary = (
            launch.groupby(column)
            .agg(
                orders=("order_id", "size"),
                gmv_inr=("gmv", "sum"),
                net_gmv_inr=("net_gmv", "sum"),
                net_revenue_inr=("net_revenue_inr", "sum"),
                rider_cost_inr=("rider_cost_inr", "sum"),
                packaging_cost_inr=("packaging_cost_inr", "sum"),
                store_cost_inr=(
                    "allocated_per_order_inr",
                    "sum",
                ),
                stranded_store_cost_inr=(
                    "stranded_cost_per_order_inr",
                    "sum",
                ),
                contribution_margin_inr=("contribution_margin_inr", "sum"),
            )
            .reset_index()
        )
        summary["margin_per_order_inr"] = (
            summary["contribution_margin_inr"] / summary["orders"]
        )
        summary.to_csv(CLEAN / filename, index=False)
    city_summary = (
        launch.assign(period=launch["is_night"].map({True: "night", False: "day"}))
        .groupby(["city", "period"])
        .agg(
            orders=("order_id", "size"),
            gmv_inr=("gmv", "sum"),
            net_gmv_inr=("net_gmv", "sum"),
            net_revenue_inr=("net_revenue_inr", "sum"),
            rider_cost_inr=("rider_cost_inr", "sum"),
            packaging_cost_inr=("packaging_cost_inr", "sum"),
            store_cost_inr=("allocated_per_order_inr", "sum"),
            stranded_store_cost_inr=("stranded_cost_per_order_inr", "sum"),
            contribution_margin_inr=("contribution_margin_inr", "sum"),
        )
        .reset_index()
    )
    city_summary["margin_per_order_inr"] = (
        city_summary["contribution_margin_inr"] / city_summary["orders"]
    )
    city_summary.to_csv(CLEAN / "economics_by_city.csv", index=False)
    night_orders = launch.loc[launch["is_night"]].copy()
    night_orders["variable_contribution_inr"] = (
        night_orders["net_revenue_inr"]
        - night_orders["rider_cost_inr"]
        - night_orders["packaging_cost_inr"]
    )
    store_calendar = pd.read_csv(CLEAN / "store_night_calendar.csv")
    open_nights = (
        store_calendar.groupby("city")["night_date"]
        .size()
        .rename("enabled_store_nights")
    )
    break_even = (
        night_orders.groupby("city")
        .agg(
            night_orders=("order_id", "size"),
            observed_aov_inr=("gmv", "mean"),
            average_variable_contribution_inr=("variable_contribution_inr", "mean"),
            average_delivery_fee_inr=("delivery_fee", "mean"),
            average_discount_inr=("discount", "mean"),
            average_refund_inr=("refunded_gmv", "mean"),
            average_rider_cost_inr=("rider_cost_inr", "mean"),
            average_fixed_cost_per_order_inr=(
                "allocated_per_order_inr",
                "mean",
            ),
            average_stranded_cost_per_order_inr=(
                "stranded_cost_per_order_inr",
                "mean",
            ),
        )
        .join(open_nights)
        .reset_index()
    )
    break_even["observed_orders_per_enabled_store_night"] = (
        break_even["night_orders"] / break_even["enabled_store_nights"]
    )
    break_even["orders_per_store_night_to_cover_fixed_cost"] = (
        cost_sheet["night_store_cost_per_store_per_night_inr"]
        / break_even["average_variable_contribution_inr"].where(
            break_even["average_variable_contribution_inr"].gt(0)
        )
    )
    break_even["break_even_aov_at_current_fees_inr"] = (
        break_even["average_discount_inr"]
        + break_even["average_refund_inr"]
        + (
            break_even["average_rider_cost_inr"]
            + cost_sheet["packaging_cost_per_order"]
            + break_even["average_fixed_cost_per_order_inr"]
            + break_even["average_stranded_cost_per_order_inr"]
            - break_even["average_delivery_fee_inr"]
        )
        / cost_sheet["gross_margin_on_goods"]
    )
    break_even["break_even_fee_at_current_basket_inr"] = (
        break_even["average_rider_cost_inr"]
        + cost_sheet["packaging_cost_per_order"]
        + break_even["average_fixed_cost_per_order_inr"]
        + break_even["average_stranded_cost_per_order_inr"]
        - cost_sheet["gross_margin_on_goods"]
        * (
            break_even["observed_aov_inr"]
            - break_even["average_discount_inr"]
            - break_even["average_refund_inr"]
        )
    )
    break_even.to_csv(CLEAN / "break_even_by_city.csv", index=False)
    waterfall = (
        launch.assign(
            product_gross_margin_inr=(
                launch["product_margin_rate"]
                * (launch["gmv"] - launch["discount"] - launch["refunded_gmv"])
            )
        )
        .assign(period=launch["is_night"].map({True: "night", False: "day"}))
        .groupby("period")
        .agg(
            gmv_inr=("gmv", "sum"),
            discounts_inr=("discount", "sum"),
            refunded_gmv_inr=("refunded_gmv", "sum"),
            product_gross_margin_inr=("product_gross_margin_inr", "sum"),
            delivery_fees_inr=("delivery_fee", "sum"),
            rider_cost_inr=("rider_cost_inr", "sum"),
            packaging_cost_inr=("packaging_cost_inr", "sum"),
            store_cost_inr=("allocated_per_order_inr", "sum"),
            stranded_store_cost_inr=("stranded_cost_per_order_inr", "sum"),
            contribution_margin_inr=("contribution_margin_inr", "sum"),
        )
        .reset_index()
    )
    waterfall.to_csv(CLEAN / "margin_waterfall.csv", index=False)
    identity = (
        waterfall["product_gross_margin_inr"]
        + waterfall["delivery_fees_inr"]
        - waterfall["rider_cost_inr"]
        - waterfall["packaging_cost_inr"]
        - waterfall["store_cost_inr"]
        - waterfall["stranded_store_cost_inr"]
    )
    if not (identity - waterfall["contribution_margin_inr"]).abs().lt(0.01).all():
        raise AssertionError("The contribution-margin waterfall does not reconcile.")


def main() -> None:
    orders, calendar = build_order_economics()
    results = run_sql_questions(orders, orders)
    checks = pandas_cross_checks(orders, orders, results)
    make_hour_and_city_summaries(orders)
    print("Store-nights:", len(calendar))
    print("SQL/Pandas checks passed:", len(checks))
    print("Answers Q1-Q11 written under answers/sql_outputs/")


if __name__ == "__main__":
    main()
