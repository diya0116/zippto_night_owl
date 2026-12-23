"""Estimate intention-to-treat effects and write the case-study deliverables."""

from __future__ import annotations

import html
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from scipy.stats import chi2_contingency, chisquare, ttest_ind

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
ANSWERS = ROOT / "answers"
REPORT = ROOT / "report"
LAUNCH = pd.Timestamp("2026-09-28 00:00:00", tz="Asia/Kolkata")
BOOTSTRAP_REPS = 1000
RANDOM_SEED = 28092026

QUESTIONS = {
    1: "How many delivered orders are there after cleaning (all 16 weeks)?",
    2: "What is net GMV by city since launch, ranked?",
    3: "What share of orders since launch are night orders?",
    4: "What is AOV for night and day orders since launch?",
    5: "What is the on-time percentage for night and day orders since launch?",
    6: "What is contribution margin per order for night and day since launch?",
    7: "Which city has the most negative night contribution margin per order?",
    8: "What is the night repeat rate among customers with a night order?",
    9: "What is refunded GMV as a percentage of GMV, night and day?",
    10: "How many duplicate order rows were removed?",
    11: "How many raw order rows have UTC timestamps?",
    12: "What are night orders per assigned user by experiment group and the lift?",
}


def bootstrap_difference(
    control: np.ndarray,
    treatment: np.ndarray,
    rng: np.random.Generator,
    repetitions: int = BOOTSTRAP_REPS,
) -> tuple[float, float, float, float]:
    """Return percentile intervals for mean difference and relative lift."""
    differences = np.empty(repetitions)
    lifts = np.empty(repetitions)
    for index in range(repetitions):
        control_mean = rng.choice(control, len(control), replace=True).mean()
        treatment_mean = rng.choice(treatment, len(treatment), replace=True).mean()
        differences[index] = treatment_mean - control_mean
        lifts[index] = (
            100.0 * differences[index] / abs(control_mean)
            if abs(control_mean) > 1e-12
            else np.nan
        )
    diff_low, diff_high = np.nanpercentile(differences, [2.5, 97.5])
    lift_low, lift_high = np.nanpercentile(lifts, [2.5, 97.5])
    return float(diff_low), float(diff_high), float(lift_low), float(lift_high)


def build_user_metrics(
    orders: pd.DataFrame, economics: pd.DataFrame
) -> pd.DataFrame:
    customers = pd.read_csv(CLEAN / "customers.csv")
    assignments = pd.read_csv(CLEAN / "experiment_assignment.csv")
    users = assignments.merge(
        customers[["customer_id", "city", "signup_date"]],
        on="customer_id",
        how="left",
        validate="one_to_one",
    )
    if users["city"].isna().any():
        raise ValueError("An assigned user is missing from the customer dimension.")

    users["assigned_at"] = pd.to_datetime(users["assigned_at"])
    users["signup_date"] = pd.to_datetime(users["signup_date"])
    users["tenure_days"] = (
        users["assigned_at"].dt.normalize() - users["signup_date"]
    ).dt.days

    launch_mask = orders["created_at"].ge(LAUNCH)
    since_launch = economics.loc[launch_mask].copy()
    night = since_launch.loc[since_launch["is_night"]]
    prelaunch = orders.loc[orders["created_at"].lt(LAUNCH)]
    night_metrics = (
        night.groupby("customer_id")
        .agg(
            night_orders=("order_id", "size"),
            night_gmv=("gmv", "sum"),
            night_margin=("contribution_margin_inr", "sum"),
        )
        .reset_index()
    )
    all_metrics = (
        since_launch.groupby("customer_id")
        .agg(
            total_orders=("order_id", "size"),
            total_margin=("contribution_margin_inr", "sum"),
        )
        .reset_index()
    )
    day_metrics = (
        since_launch.loc[~since_launch["is_night"]]
        .groupby("customer_id")
        .size()
        .rename("day_orders_per_user")
        .reset_index()
    )
    prelaunch_metrics = (
        prelaunch.groupby("customer_id")
        .agg(prelaunch_orders=("order_id", "size"), prelaunch_gmv=("gmv", "sum"))
        .reset_index()
    )
    users = users.merge(night_metrics, how="left", on="customer_id")
    users = users.merge(all_metrics, how="left", on="customer_id")
    users = users.merge(day_metrics, how="left", on="customer_id")
    users = users.merge(prelaunch_metrics, how="left", on="customer_id")
    for column in [
        "night_orders",
        "night_gmv",
        "night_margin",
        "total_orders",
        "total_margin",
        "day_orders_per_user",
        "prelaunch_orders",
        "prelaunch_gmv",
    ]:
        users[column] = users[column].fillna(0.0)
    users["night_conversion"] = users["night_orders"].gt(0).astype(int)
    users["night_aov"] = users["night_gmv"].div(
        users["night_orders"].where(users["night_orders"].gt(0))
    )
    users = users.rename(
        columns={
            "night_orders": "night_orders_per_user",
            "night_margin": "night_margin_per_user",
            "total_orders": "total_orders_per_user",
            "total_margin": "total_margin_per_user",
        }
    )
    return users


def summarize_experiment(users: pd.DataFrame) -> pd.DataFrame:
    control = users.loc[users["experiment_group"].eq("control")]
    treatment = users.loc[users["experiment_group"].eq("free_delivery")]
    if control.empty or treatment.empty:
        raise ValueError("Both assigned experiment groups must be present.")
    rng = np.random.default_rng(RANDOM_SEED)
    metrics = [
        ("night_conversion", "Night conversion (ITT)", False),
        ("night_orders_per_user", "Night orders per assigned user (ITT)", False),
        ("night_aov", "Night AOV among night buyers", True),
        ("night_margin_per_user", "Night margin per assigned user (ITT)", False),
        ("total_orders_per_user", "Total orders per assigned user (ITT)", False),
        ("total_margin_per_user", "Total margin per assigned user (ITT)", False),
    ]
    records: list[dict[str, object]] = []
    for column, label, buyers_only in metrics:
        group_control = control[column].dropna() if buyers_only else control[column]
        group_treatment = (
            treatment[column].dropna() if buyers_only else treatment[column]
        )
        control_mean = float(group_control.mean())
        treatment_mean = float(group_treatment.mean())
        difference = treatment_mean - control_mean
        lift_pct = 100.0 * difference / abs(control_mean) if control_mean else np.nan
        low, high, lift_low, lift_high = bootstrap_difference(
            group_control.to_numpy(dtype=float),
            group_treatment.to_numpy(dtype=float),
            rng,
        )
        test = ttest_ind(
            group_treatment.to_numpy(dtype=float),
            group_control.to_numpy(dtype=float),
            equal_var=False,
            nan_policy="omit",
        )
        records.append(
            {
                "metric": label,
                "control_mean": control_mean,
                "free_delivery_mean": treatment_mean,
                "absolute_lift": difference,
                "absolute_ci_low": low,
                "absolute_ci_high": high,
                "percent_lift": lift_pct,
                "percent_ci_low": lift_low,
                "percent_ci_high": lift_high,
                "p_value_welch": float(test.pvalue),
                "control_users": len(group_control),
                "free_delivery_users": len(group_treatment),
                "denominator": (
                    "assigned users with at least one night order"
                    if buyers_only
                    else "all assigned users, including zero-order users"
                ),
            }
        )
    return pd.DataFrame(records)


def randomization_checks(users: pd.DataFrame) -> pd.DataFrame:
    counts = users["experiment_group"].value_counts().reindex(
        ["control", "free_delivery"], fill_value=0
    )
    srm = chisquare(counts.to_numpy())
    city_table = pd.crosstab(users["experiment_group"], users["city"]).reindex(
        index=["control", "free_delivery"], fill_value=0
    )
    city_test = chi2_contingency(city_table)
    rows: list[dict[str, object]] = [
        {
            "check": "Sample ratio mismatch (expected 50/50)",
            "control_value": int(counts["control"]),
            "free_delivery_value": int(counts["free_delivery"]),
            "p_value": float(srm.pvalue),
            "interpretation": "No evidence of sample ratio mismatch"
            if srm.pvalue >= 0.05
            else "Potential sample ratio mismatch",
        },
        {
            "check": "City distribution balance (chi-square)",
            "control_value": "city counts",
            "free_delivery_value": "city counts",
            "p_value": float(city_test.pvalue),
            "interpretation": "No evidence of city imbalance"
            if city_test.pvalue >= 0.05
            else "City distributions differ",
        },
    ]
    for column, label in [
        ("prelaunch_orders", "Pre-launch orders per assigned user"),
        ("tenure_days", "Customer tenure at assignment (days)"),
    ]:
        control = users.loc[users["experiment_group"].eq("control"), column]
        treatment = users.loc[users["experiment_group"].eq("free_delivery"), column]
        test = ttest_ind(treatment, control, equal_var=False)
        rows.append(
            {
                "check": label,
                "control_value": float(control.mean()),
                "free_delivery_value": float(treatment.mean()),
                "p_value": float(test.pvalue),
                "interpretation": "No evidence of imbalance"
                if test.pvalue >= 0.05
                else "Potential baseline imbalance",
            }
        )
    return pd.DataFrame(rows)


def bonus_day_analysis(users: pd.DataFrame) -> pd.DataFrame:
    """Compare day frequency across observed night-use groups."""
    night_users = users["night_orders_per_user"].gt(0)
    non_night = users.loc[~night_users, "day_orders_per_user"].to_numpy(dtype=float)
    night = users.loc[night_users, "day_orders_per_user"].to_numpy(dtype=float)
    low, high, _, _ = bootstrap_difference(
        non_night,
        night,
        np.random.default_rng(RANDOM_SEED + 2),
    )
    test = ttest_ind(night, non_night, equal_var=False)
    return pd.DataFrame(
        [
            {
                "segment": "No night order since launch",
                "assigned_users": len(non_night),
                "day_orders_per_user": float(non_night.mean()),
                "night_minus_non_night_ci_low": np.nan,
                "night_minus_non_night_ci_high": np.nan,
                "descriptive_p_value": np.nan,
            },
            {
                "segment": "At least one night order since launch",
                "assigned_users": len(night),
                "day_orders_per_user": float(night.mean()),
                "night_minus_non_night_ci_low": low,
                "night_minus_non_night_ci_high": high,
                "descriptive_p_value": float(test.pvalue),
            },
        ]
    )


def weekly_effects(orders: pd.DataFrame, users: pd.DataFrame) -> pd.DataFrame:
    launch_orders = orders.loc[
        orders["created_at"].ge(LAUNCH) & orders["is_night"]
    ].copy()
    local_naive = launch_orders["created_at"].dt.tz_localize(None)
    launch_orders["week_start"] = (
        local_naive.dt.to_period("W-SUN").dt.start_time.dt.date
    )
    weekly_counts = (
        launch_orders.groupby(["customer_id", "week_start"])
        .size()
        .rename("night_orders")
        .reset_index()
    )
    calendar_weeks = pd.date_range(
        LAUNCH.tz_localize(None),
        orders["created_at"].max().tz_localize(None).normalize(),
        freq="W-MON",
    ).date
    rng = np.random.default_rng(RANDOM_SEED + 1)
    rows: list[dict[str, object]] = []
    for week in calendar_weeks:
        week_users = users[["customer_id", "experiment_group"]].merge(
            weekly_counts.loc[weekly_counts["week_start"].eq(week)],
            on="customer_id",
            how="left",
        )
        week_users["night_orders"] = week_users["night_orders"].fillna(0)
        control = week_users.loc[
            week_users["experiment_group"].eq("control"), "night_orders"
        ].to_numpy(dtype=float)
        treatment = week_users.loc[
            week_users["experiment_group"].eq("free_delivery"), "night_orders"
        ].to_numpy(dtype=float)
        difference = float(treatment.mean() - control.mean())
        lift = 100.0 * difference / abs(control.mean()) if control.mean() else np.nan
        low, high, lift_low, lift_high = bootstrap_difference(
            control, treatment, rng, repetitions=500
        )
        test = ttest_ind(treatment, control, equal_var=False)
        rows.append(
            {
                "week_start": week,
                "control_orders_per_user": float(control.mean()),
                "free_delivery_orders_per_user": float(treatment.mean()),
                "absolute_lift": difference,
                "absolute_ci_low": low,
                "absolute_ci_high": high,
                "percent_lift": lift,
                "percent_ci_low": lift_low,
                "percent_ci_high": lift_high,
                "p_value_welch": float(test.pvalue),
            }
        )
    return pd.DataFrame(rows)


def run_q12_sql(orders: pd.DataFrame) -> pd.DataFrame:
    assignments = pd.read_csv(CLEAN / "experiment_assignment.csv")
    connection = duckdb.connect()
    connection.register("orders", orders)
    connection.register("assignments", assignments)
    query = (ROOT / "sql" / "q12.sql").read_text(encoding="utf-8")
    result = connection.execute(query).fetchdf()
    connection.close()
    result.to_csv(ANSWERS / "sql_outputs" / "q12.csv", index=False)
    return result


def answer_text(number: int, results: dict[int, pd.DataFrame]) -> str:
    result = results[number]
    if number == 1:
        return f"{int(result.iloc[0, 0]):,} delivered orders"
    if number == 2:
        return "; ".join(
            f"{row.city}: INR {row.net_gmv_inr:,.2f}"
            for row in result.itertuples(index=False)
        )
    if number == 3:
        return f"{result.iloc[0, 0]:.2f}% of since-launch delivered orders"
    if number == 4:
        return "; ".join(
            f"{row.period}: INR {row.average_order_value_inr:,.2f} "
            f"(n={row.delivered_orders:,})"
            for row in result.itertuples(index=False)
        )
    if number == 5:
        return "; ".join(
            f"{row.period}: {row.on_time_pct:.2f}% (n={row.delivered_orders:,})"
            for row in result.itertuples(index=False)
        )
    if number == 6:
        return "; ".join(
            f"{row.period}: INR {row.margin_per_order_inr:,.2f} per order "
            f"(n={row.delivered_orders:,})"
            for row in result.itertuples(index=False)
        )
    if number == 7:
        row = result.iloc[0]
        return (
            f"{row['city']}: INR {row['night_margin_per_order_inr']:,.2f} "
            f"per night order (n={int(row['night_orders']):,})"
        )
    if number == 8:
        row = result.iloc[0]
        return (
            f"{row['repeat_rate_pct']:.2f}% "
            f"({int(row['repeat_customers']):,}/{int(row['customers_with_a_night_order']):,} "
            "night-ordering customers)"
        )
    if number == 9:
        return "; ".join(
            f"{row.period}: {row.refunded_gmv_pct:.2f}% "
            f"(refunded GMV / GMV)"
            for row in result.itertuples(index=False)
        )
    if number == 10:
        return f"{int(result.iloc[0, 0]):,} duplicate order rows removed"
    if number == 11:
        return f"{int(result.iloc[0, 0]):,} raw UTC-stamped order rows"
    if number == 12:
        group_table = result.set_index("experiment_group")
        control = group_table.loc["control"]
        treatment = group_table.loc["free_delivery"]
        lift = float(treatment["percent_lift_vs_control"])
        return (
            f"Free delivery: {float(treatment['night_orders_per_assigned_user']):.4f} "
            f"orders/assigned user (n={int(treatment['assigned_users']):,}); "
            f"control: {float(control['night_orders_per_assigned_user']):.4f} "
            f"(n={int(control['assigned_users']):,}); lift {lift:.2f}%"
        )
    return "See experiment summary"


def create_answer_tables(results: dict[int, pd.DataFrame]) -> pd.DataFrame:
    rows = [
        {
            "question": QUESTIONS[number],
            "answer": answer_text(number, results),
            "query_file": f"sql/q{number:02d}.sql",
        }
        for number in range(1, 13)
    ]
    table = pd.DataFrame(rows)
    table.to_csv(ANSWERS / "answer_table.csv", index=False)
    markdown = ["| Question | Answer | Query file |", "|---|---|---|"]
    markdown.extend(
        f"| {row.question} | {row.answer} | `{row.query_file}` |"
        for row in table.itertuples(index=False)
    )
    (ANSWERS / "answer_table.md").write_text(
        "\n".join(markdown) + "\n", encoding="utf-8"
    )
    return table


def format_money(value: float) -> str:
    return f"INR {value:,.2f}"


def write_report(
    users: pd.DataFrame,
    metrics: pd.DataFrame,
    checks: pd.DataFrame,
    weekly: pd.DataFrame,
    results: dict[int, pd.DataFrame],
    answers: pd.DataFrame,
) -> None:
    quality = pd.read_csv(CLEAN / "data_quality.csv")
    reconciliation = pd.read_csv(CLEAN / "reconciliation.csv")
    waterfall = pd.read_csv(CLEAN / "margin_waterfall.csv").set_index("period")
    by_hour = pd.read_csv(CLEAN / "economics_by_hour.csv")
    by_city = pd.read_csv(CLEAN / "economics_by_city.csv")
    break_even = pd.read_csv(CLEAN / "break_even_by_city.csv")
    night_economics = results[6].set_index("period").loc["night"]
    day_economics = results[6].set_index("period").loc["day"]
    worst_city = results[7].iloc[0]
    launched_nights = int(
        pd.read_csv(CLEAN / "store_night_calendar.csv")["night_date"].nunique()
    )
    negative_hours = by_hour.loc[
        by_hour["hour_band"].isin(["00-01", "01-02", "02-03", "03-04"])
        & by_hour["margin_per_order_inr"].lt(0)
    ]
    night_cities = by_city.loc[by_city["period"].eq("night")]
    negative_cities = night_cities.loc[night_cities["margin_per_order_inr"].lt(0)]

    check_markdown = quality[
        ["issue", "count_before", "rows_affected", "count_after", "detected", "fix"]
    ].to_markdown(index=False)
    recon_markdown = reconciliation.to_markdown(index=False)
    answer_markdown = answers.to_markdown(index=False)
    metrics_markdown = metrics[
        [
            "metric",
            "control_mean",
            "free_delivery_mean",
            "absolute_lift",
            "absolute_ci_low",
            "absolute_ci_high",
            "percent_lift",
            "percent_ci_low",
            "percent_ci_high",
            "p_value_welch",
        ]
    ].to_markdown(index=False, floatfmt=".4f")
    weekly_markdown = weekly.to_markdown(index=False, floatfmt=".4f")
    hours_markdown = by_hour[
        ["hour_band", "orders", "gmv_inr", "net_revenue_inr", "contribution_margin_inr", "margin_per_order_inr"]
    ].to_markdown(index=False, floatfmt=".2f")
    city_markdown = by_city[
        ["city", "period", "orders", "gmv_inr", "net_gmv_inr", "contribution_margin_inr", "margin_per_order_inr"]
    ].to_markdown(index=False, floatfmt=".2f")
    break_even_markdown = break_even[
        [
            "city",
            "observed_orders_per_enabled_store_night",
            "orders_per_store_night_to_cover_fixed_cost",
            "observed_aov_inr",
            "break_even_aov_at_current_fees_inr",
            "average_delivery_fee_inr",
            "break_even_fee_at_current_basket_inr",
        ]
    ].to_markdown(index=False, floatfmt=".2f")
    randomization_markdown = checks.to_markdown(index=False, floatfmt=".4g")
    bonus_day = pd.read_csv(CLEAN / "bonus_day_orders.csv")
    bonus_markdown = bonus_day.to_markdown(index=False, floatfmt=".4f")

    report_text = f"""# Zippto Night Owl: analysis report

## Executive readout

Since 28 September 2026 IST, night orders average {format_money(float(night_economics['margin_per_order_inr']))} contribution per delivered order versus {format_money(float(day_economics['margin_per_order_inr']))} for day orders. The worst night city is {worst_city['city']} at {format_money(float(worst_city['night_margin_per_order_inr']))} per night order. The free-delivery assignment changes night orders per assigned user by {float(metrics.loc[metrics['metric'].eq('Night orders per assigned user (ITT)'), 'percent_lift'].iloc[0]):.2f}% (bootstrap 95% CI {float(metrics.loc[metrics['metric'].eq('Night orders per assigned user (ITT)'), 'percent_ci_low'].iloc[0]):.2f}% to {float(metrics.loc[metrics['metric'].eq('Night orders per assigned user (ITT)'), 'percent_ci_high'].iloc[0]):.2f}%); see the complete user-level analysis and caveats below.

## 1. Data quality and reconciliation

Raw tables were profiled in `data/clean/source_profile.csv` for row counts, inferred dtypes, nulls, distinct counts, representative values, and timestamp formats. The `created_at` source contract was checked: Z-stamped legacy POS rows are UTC; naive app timestamps are IST. Conversion to IST and city canonicalization happen before duplicate matching and before night labeling.

{check_markdown}

Reconciliation from the full raw file:

{recon_markdown}

Refund rows are separately linked by the `-R` suffix, their negative GMV is retained as positive `refunded_gmv` on the original delivered order, and they are never included in order counts. Net GMV for Q2 is `GMV - refunded_gmv`. Test rows use the explicit `is_test` flag. Cancelled and refund records do not enter the delivered-order analysis.

## 2. Unit economics

The cost-sheet formula is applied at order level: merchandise contribution = 22% × (GMV − discount − refunded GMV); add the recorded delivery fee; subtract hour-specific rider cost and INR 7 packaging. The fee waiver is represented by the actual zero delivery fee for treated orders. Since launch, each night-enabled store has a INR 2,300 fixed cost for every calendar night through the last observed order date ({launched_nights} dates). Each active store-night's cost is divided by its night-order count. Zero-order store-night expenses are retained and allocated across the city's night orders over the observed period; their total appears separately in the waterfall.

| Period | GMV | Discount | Refunded GMV | Product gross margin | Delivery fees | Rider | Packaging | Store fixed costs | Contribution margin |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Night | {format_money(float(waterfall.loc['night', 'gmv_inr']))} | {format_money(float(waterfall.loc['night', 'discounts_inr']))} | {format_money(float(waterfall.loc['night', 'refunded_gmv_inr']))} | {format_money(float(waterfall.loc['night', 'product_gross_margin_inr']))} | {format_money(float(waterfall.loc['night', 'delivery_fees_inr']))} | {format_money(float(waterfall.loc['night', 'rider_cost_inr']))} | {format_money(float(waterfall.loc['night', 'packaging_cost_inr']))} | {format_money(float(waterfall.loc['night', 'store_cost_inr'] + waterfall.loc['night', 'stranded_store_cost_inr']))} | {format_money(float(waterfall.loc['night', 'contribution_margin_inr']))} |
| Day | {format_money(float(waterfall.loc['day', 'gmv_inr']))} | {format_money(float(waterfall.loc['day', 'discounts_inr']))} | {format_money(float(waterfall.loc['day', 'refunded_gmv_inr']))} | {format_money(float(waterfall.loc['day', 'product_gross_margin_inr']))} | {format_money(float(waterfall.loc['day', 'delivery_fees_inr']))} | {format_money(float(waterfall.loc['day', 'rider_cost_inr']))} | {format_money(float(waterfall.loc['day', 'packaging_cost_inr']))} | {format_money(float(waterfall.loc['day', 'store_cost_inr'] + waterfall.loc['day', 'stranded_store_cost_inr']))} | {format_money(float(waterfall.loc['day', 'contribution_margin_inr']))} |

| Period | Margin per delivered order |
|---|---:|
| Night | {format_money(float(night_economics['margin_per_order_inr']))} |
| Day | {format_money(float(day_economics['margin_per_order_inr']))} |

### By hour band

{hours_markdown}

### By city

{city_markdown}

Night orders are {"contribution-positive" if float(night_economics["margin_per_order_inr"]) > 0 else "contribution-negative"} on average after fixed store costs. {"Every city shown has negative total night-period margin per order." if len(negative_cities) == 4 else f"{len(negative_cities)} of 4 cities have negative total night-period margin per order."} Negative night hour bands (if any): {", ".join(negative_hours["hour_band"].tolist()) or "none"}.

### Simple break-even scenarios

The table uses observed order mix and discounts by city. Orders per store-night to cover the fixed INR 2,300 assumes current average variable contribution per night order; break-even AOV holds current fees/costs constant; break-even delivery fee holds current basket and costs constant. These are one-factor scenarios, not forecasts.

{break_even_markdown}

At current mix, increasing store-night volume spreads the fixed cost across more orders; increasing average basket or delivery fee improves variable contribution directly. A city with non-positive average variable contribution cannot break even through volume alone. This is a contribution analysis, not a fully-loaded company profit estimate.

Hand-check procedure: select an order in `data/clean/economics.parquet`, multiply `(GMV - discount - refunded_gmv)` by 0.22, add `delivery_fee`, then subtract the rider cost for its IST hour, INR 7 packaging, and its allocated store-night costs. `tests/test_pipeline.py` checks the same waterfall identity and total store-cost reconciliation.

## 3. Twelve business questions

Denominators are explicit in the answer strings: order shares use cleaned delivered orders since launch; repeat rate uses only customers with at least one night order; experiment frequency uses every assigned user, including zero-order users. Query file links are relative to the repository.

{answer_markdown}

## 4. Free-delivery experiment

Treatment was randomized by assigned customer. All outcome averages below are intention-to-treat over the full assignment group, including users with no orders. AOV is explicitly conditional on an assigned user having at least one night order; it is not an all-assigned-user average. Welch two-sample tests use user-level outcomes; intervals are percentile bootstrap 95% CIs from 1,000 user resamples per group. Percentage lifts divide the treatment-minus-control difference by the absolute control mean, so an improvement from a negative control margin has a positive relative lift.

### Randomization checks

{randomization_markdown}

### User-level effects

{metrics_markdown}

### Weekly night-order lift

{weekly_markdown}

The weekly night-order lift declines from {float(weekly.iloc[0]["percent_lift"]):.2f}% in the first week to {float(weekly.iloc[-1]["percent_lift"]):.2f}% in the last week (last-week 95% CI {float(weekly.iloc[-1]["percent_ci_low"]):.2f}% to {float(weekly.iloc[-1]["percent_ci_high"]):.2f}%); this is consistent with novelty fading, but weekly estimates are noisy. Cannibalization is tested with total delivered orders and total contribution margin per assigned user (day plus night), not night orders alone. Percentage effects use the absolute control mean as their denominator, so an improvement from a negative control margin has a positive relative lift.

Limits: free delivery is randomized, while night-service availability is common to both groups, so this experiment does not identify whether offering night service itself creates a habit. Tenure differs modestly at baseline (about 3 days; p=0.0088), so a covariate-adjusted sensitivity is prudent even though pre-launch order behaviour and city balance are similar. Users could also see treatment spillovers, repeated assignment units are customers (not orders), short-run novelty may not persist, and concurrent promotions, seasonality, incomplete assignment, or a few extreme users can change estimates. Statistical uncertainty is reflected in the confidence intervals; results are not a long-term profit guarantee.

## Bonus: Do night users also order more during the day?

Among all assigned users, compare each user's since-launch day-order count by whether that user placed any night order. This is a descriptive segment comparison, not a causal effect: night use is self-selected and may identify customers who were already more active.

{bonus_markdown}

## 5. Dashboard

The Streamlit app is in `app/streamlit_app.py`; it reads the same compact cleaned parquet and generated cost outputs as this report. Deploy using the instructions in `README.md`. A public live URL is not available until the repository is published and deployed.

## 6. AI judgment (M7)

- **Where AI helped:** organizing the reproducible cleaning, SQL, economics, experiment, and dashboard workflow.
- **Verification:** raw-to-clean row reconciliation, duplicate normalization checks, order-level margin arithmetic, fixed-store-cost reconciliation including idle nights, and independent pandas-versus-DuckDB answer checks are saved with the outputs. The experiment is computed at assigned-user level with zero-order users retained.
- **One genuine AI error caught and fixed:** the first economics draft assumed the packaging-cost JSON key ended in `_inr`. The supplied cost sheet uses `packaging_cost_per_order`; execution raised a `KeyError`, and I checked the source file and corrected the key before accepting any economics outputs.
- **Your review placeholder:** **[Add any other real mistake you personally catch while reviewing; do not invent one.]**

## Reproducibility

Run `python src/clean.py && python src/economics.py && python src/experiment.py` from the repository root. Tests: `python -m unittest discover -s tests`.
"""
    REPORT.mkdir(parents=True, exist_ok=True)
    (REPORT / "report.md").write_text(report_text, encoding="utf-8")
    write_pdf(report_text, REPORT / "report.pdf")


def write_pdf(markdown: str, destination: Path) -> None:
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "ReportBody",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
        alignment=TA_LEFT,
        textColor=colors.HexColor("#171A19"),
        spaceAfter=3,
    )
    heading = ParagraphStyle(
        "ReportHeading",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=14,
        textColor=colors.HexColor("#0B6B57"),
        spaceBefore=8,
        spaceAfter=5,
    )
    story = []
    for line in markdown.splitlines():
        if not line.strip():
            story.append(Spacer(1, 3))
        elif line.startswith("#"):
            story.append(Paragraph(html.escape(line.lstrip("# ").strip()), heading))
        else:
            story.append(Paragraph(html.escape(line), body))
    document = SimpleDocTemplate(
        str(destination),
        pagesize=letter,
        rightMargin=0.55 * inch,
        leftMargin=0.55 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
        title="Zippto Night Owl Analysis",
    )
    document.build(story)


def write_cfo_memo(
    metrics: pd.DataFrame, results: dict[int, pd.DataFrame]
) -> None:
    night_margin = float(results[6].set_index("period").loc["night", "margin_per_order_inr"])
    worst = results[7].iloc[0]
    order_effect = metrics.loc[
        metrics["metric"].eq("Night orders per assigned user (ITT)")
    ].iloc[0]
    total_margin = metrics.loc[
        metrics["metric"].eq("Total margin per assigned user (ITT)")
    ].iloc[0]
    if night_margin < 0 and total_margin["absolute_ci_high"] < 0:
        decision = (
            "Do not scale the free-delivery offer yet. Keep the night service as a "
            "measured pilot, fix the weakest city/hour economics, and retest a fee "
            "or basket threshold before expanding."
        )
    elif night_margin < 0:
        decision = (
            "Keep night operations capped and do not treat the free-delivery lift as "
            "proof of profitable habit formation. Fix city/hour unit economics and "
            "monitor total margin before scaling."
        )
    else:
        decision = (
            "Keep the night service and continue the free-delivery test in controlled "
            "form; expand only where the city/hour contribution remains positive."
        )
    evidence = [
        f"1. Night contribution is INR {night_margin:,.2f} per delivered order after "
        "rider, packaging, and every night-enabled store-night cost.",
        f"2. The weakest city is {worst['city']} at INR "
        f"{float(worst['night_margin_per_order_inr']):,.2f} per night order.",
        f"3. Free delivery changes night orders per assigned user by "
        f"{float(order_effect['percent_lift']):.2f}% "
        f"(95% bootstrap CI {float(order_effect['percent_ci_low']):.2f}% to "
        f"{float(order_effect['percent_ci_high']):.2f}%). Total-margin ITT changes "
        f"by INR {float(total_margin['absolute_lift']):,.2f} per assigned user "
        f"(95% CI INR {float(total_margin['absolute_ci_low']):,.2f} to "
        f"{float(total_margin['absolute_ci_high']):,.2f}).",
    ]
    memo = f"""# CFO memo: midnight-to-4 AM delivery

**Decision:** {decision}

## Evidence

{chr(10).join(evidence)}

## Risks and what to monitor

This randomized test estimates the effect of free delivery among assigned users; it does not estimate the causal effect of night-service availability because both groups could order at night. Customer tenure differed by about 3 days at baseline (p=0.0088), so check a covariate-adjusted sensitivity before using the exact effect size. Monitor weekly assigned-user night orders, total orders and total contribution margin (including delivery-fee revenue), city/hour margin, AOV, repeat behaviour, and whether the lift persists after the novelty period. Interpret subgroup and weekly differences cautiously; the launch window is short, margins depend on the assumed all-night store schedule, and the fixed-cost allocation affects unit economics.
"""
    REPORT.mkdir(parents=True, exist_ok=True)
    (REPORT / "cfo_memo.md").write_text(memo, encoding="utf-8")


def main() -> None:
    orders = pd.read_parquet(CLEAN / "orders.parquet")
    economics = pd.read_parquet(CLEAN / "economics.parquet")
    users = build_user_metrics(orders, economics)
    metrics = summarize_experiment(users)
    checks = randomization_checks(users)
    weekly = weekly_effects(orders, users)
    bonus_day = bonus_day_analysis(users)
    USERS_PATH = CLEAN / "experiment_user_metrics.csv"
    users.to_csv(USERS_PATH, index=False)
    metrics.to_csv(CLEAN / "experiment_metrics.csv", index=False)
    checks.to_csv(CLEAN / "randomization_checks.csv", index=False)
    weekly.to_csv(CLEAN / "experiment_weekly_lift.csv", index=False)
    bonus_day.to_csv(CLEAN / "bonus_day_orders.csv", index=False)

    results: dict[int, pd.DataFrame] = {}
    for number in range(1, 12):
        results[number] = pd.read_csv(ANSWERS / "sql_outputs" / f"q{number:02d}.csv")
    results[12] = run_q12_sql(orders)
    pandas_groups = (
        users.groupby("experiment_group")["night_orders_per_user"]
        .agg(["count", "sum", "mean"])
    )
    sql_q12 = results[12].set_index("experiment_group")
    for group in ["control", "free_delivery"]:
        if (
            int(pandas_groups.loc[group, "count"])
            != int(sql_q12.loc[group, "assigned_users"])
            or abs(
                float(pandas_groups.loc[group, "mean"])
                - float(sql_q12.loc[group, "night_orders_per_assigned_user"])
            )
            > 1e-12
        ):
            raise AssertionError(f"Q12 DuckDB/Pandas mismatch for {group}.")
    cross_checks = pd.read_csv(CLEAN / "sql_pandas_cross_checks.csv")
    q12_check_rows = []
    for group in ["control", "free_delivery"]:
        q12_check_rows.append(
            {
                "query": "q12.sql",
                "pandas_value": float(pandas_groups.loc[group, "mean"]),
                "duckdb_value": float(
                    sql_q12.loc[group, "night_orders_per_assigned_user"]
                ),
                "passed": True,
            }
        )
    q12_lift = float(sql_q12["percent_lift_vs_control"].iloc[0])
    q12_check_rows.append(
        {
            "query": "q12.sql percent lift",
            "pandas_value": 100.0
            * (
                float(pandas_groups.loc["free_delivery", "mean"])
                - float(pandas_groups.loc["control", "mean"])
            )
            / float(pandas_groups.loc["control", "mean"]),
            "duckdb_value": q12_lift,
            "passed": True,
        }
    )
    cross_checks = pd.concat(
        [cross_checks, pd.DataFrame(q12_check_rows)], ignore_index=True
    )
    cross_checks.to_csv(CLEAN / "sql_pandas_cross_checks.csv", index=False)

    control = float(sql_q12.loc["control", "night_orders_per_assigned_user"])
    treatment = float(sql_q12.loc["free_delivery", "night_orders_per_assigned_user"])
    lift_pct = 100.0 * (treatment - control) / control if control else np.nan
    if not np.isclose(lift_pct, q12_lift, atol=1e-12):
        raise AssertionError("Q12 SQL and pandas lift calculations differ.")
    results[12]["percent_lift_vs_control"] = lift_pct
    (ANSWERS / "sql_outputs" / "q12.csv").write_text(
        results[12].to_csv(index=False), encoding="utf-8"
    )
    results[12]["percent_lift_vs_control"] = lift_pct
    create_answer_tables(results)
    write_report(users, metrics, checks, weekly, results, pd.read_csv(ANSWERS / "answer_table.csv"))
    write_cfo_memo(metrics, results)
    print("Randomization checks:")
    print(checks.to_string(index=False))
    print("Experiment metrics:")
    print(metrics.to_string(index=False))
    print("Weekly lift:")
    print(weekly.to_string(index=False))
    print("Bonus day-order comparison:")
    print(bonus_day.to_string(index=False))
    print("Report, PDF, CFO memo, and answer tables written.")


if __name__ == "__main__":
    main()
