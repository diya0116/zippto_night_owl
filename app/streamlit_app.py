"""Flat editorial dashboard for Zippto night-delivery performance."""

from __future__ import annotations

from pathlib import Path
from typing import TypeVar

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"
ACCENT = "#B36A80"
BACKGROUND = "#FFF6F8"
GREY = "#858B88"
TEXT = "#171A19"
GRID = "#E8DDE1"
LAUNCH_DATE = pd.Timestamp("2026-09-28").date()
FilterValue = TypeVar("FilterValue")

st.set_page_config(
    page_title="Zippto Night Owl",
    page_icon=None,
    layout="wide",
    initial_sidebar_state="auto",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600&family=Poppins:wght@500;600;700&display=swap');
    html, body, [class*="css"] { font-family: 'Montserrat', sans-serif; color: #171A19; }
    .stApp { background-color: #FFF6F8; }
    h1, h2, h3, [data-testid="stMetricValue"] { font-family: 'Poppins', sans-serif; }
    [data-testid="stMetric"] { background: transparent; border: 0; box-shadow: none; padding: 0; }
    [data-testid="stMetricLabel"] { color: #747A77; font-size: 0.78rem; }
    [data-testid="stMetricValue"] { font-size: 1.3rem; line-height: 1.35; }
    [data-testid="stCheckbox"] label,
    [data-testid="stCheckbox"] label p { font-size: 0.84rem; }
    hr { border: 0; border-top: 1px solid #E9DEE2; }
    .block-container { padding-top: 2rem; padding-bottom: 3rem; }
    @media (max-width: 900px) {
      [data-testid="stHorizontalBlock"] { flex-wrap: wrap; }
      [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { flex: 1 1 48% !important; min-width: 0 !important; }
      [data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]) > [data-testid="stColumn"] { flex: 1 1 45% !important; }
      [data-testid="stMetricValue"] { font-size: clamp(0.85rem, 3vw, 1.1rem); }
    }
    @media (max-width: 560px) {
      [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] { flex-basis: 100% !important; }
      [data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]) > [data-testid="stColumn"] { flex-basis: 45% !important; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data
def load_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    orders = pd.read_parquet(CLEAN / "economics.parquet")
    assignments = pd.read_csv(CLEAN / "experiment_assignment.csv")
    customers = pd.read_csv(CLEAN / "customers.csv")
    orders = orders.merge(
        assignments[["customer_id", "experiment_group"]],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )
    users = assignments.merge(
        customers[["customer_id", "city"]],
        on="customer_id",
        how="left",
        validate="one_to_one",
    )
    local_time = orders["created_at"].dt.tz_localize(None)
    orders["week_start"] = local_time.dt.to_period("W-SUN").dt.start_time.dt.date
    return orders, users, assignments


def chart_layout(fig: go.Figure, height: int = 340) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=12, r=52, t=16, b=12),
        font=dict(family="Montserrat, sans-serif", size=12, color=TEXT),
        paper_bgcolor=BACKGROUND,
        plot_bgcolor=BACKGROUND,
        legend=dict(orientation="h", y=1.12, x=0),
        xaxis=dict(showgrid=False, linecolor=GRID, zeroline=False),
        yaxis=dict(showgrid=True, gridcolor=GRID, zeroline=False),
    )
    return fig


def set_filter_group(all_key: str, option_keys: list[str]) -> None:
    for key in option_keys:
        st.session_state[key] = st.session_state[all_key]


def sync_filter_group(all_key: str, option_keys: list[str]) -> None:
    st.session_state[all_key] = all(st.session_state[key] for key in option_keys)


def checkbox_filter(
    label: str,
    options: list[FilterValue],
    key_prefix: str,
    expanded: bool = False,
) -> list[FilterValue]:
    all_key = f"filter_{key_prefix}_all"
    option_keys = [f"filter_{key_prefix}_{option}" for option in options]
    for key in [all_key, *option_keys]:
        st.session_state.setdefault(key, True)
    selected_count = sum(st.session_state.get(key, True) for key in option_keys)

    with st.expander(f"{label} · {selected_count}/{len(options)}", expanded=expanded):
        st.checkbox(
            "Select all",
            key=all_key,
            on_change=set_filter_group,
            args=(all_key, option_keys),
        )
        for option, key in zip(options, option_keys):
            st.checkbox(
                str(option),
                key=key,
                on_change=sync_filter_group,
                args=(all_key, option_keys),
            )

    return [option for option, key in zip(options, option_keys) if st.session_state[key]]


orders, user_frame, _ = load_data()
orders["period"] = orders["is_night"].map({True: "night", False: "day"})
orders["on_time"] = orders["delivered_minutes"].le(orders["promised_minutes"])

st.title("Zippto | Night Owl")
st.caption("Contribution economics and user behaviour · IST · cleaned delivered orders")
st.markdown("---")

with st.sidebar:
    st.header("Filters")
    city_options = sorted(orders["city"].dropna().unique())
    band_options = sorted(orders["hour_band"].dropna().unique())
    week_options = sorted(orders["week_start"].dropna().unique())
    group_options = ["control", "free_delivery"]
    selected_cities = checkbox_filter("City", city_options, "city", expanded=True)
    selected_bands = checkbox_filter("Hour band", band_options, "band")
    selected_weeks = checkbox_filter("Week starting", week_options, "week")
    selected_groups = checkbox_filter("Experiment group", group_options, "group")
    st.caption("Select any combination. Use Select all to reset a section.")

filtered = orders.loc[
    orders["city"].isin(selected_cities)
    & orders["hour_band"].isin(selected_bands)
    & orders["week_start"].isin(selected_weeks)
    & orders["experiment_group"].isin(selected_groups)
].copy()

st.subheader("At a glance")
order_count = len(filtered)
gross_gmv = float(filtered["gmv"].sum())
aov = float(filtered["gmv"].mean()) if order_count else 0.0
margin_per_order = (
    float(filtered["contribution_margin_inr"].mean()) if order_count else 0.0
)
night_orders = filtered.loc[filtered["is_night"]]
night_customer_counts = night_orders.groupby("customer_id").size()
repeat_rate = (
    float(night_customer_counts.ge(2).sum() / len(night_customer_counts) * 100)
    if len(night_customer_counts)
    else 0.0
)
on_time_pct = float(filtered["on_time"].mean() * 100) if order_count else 0.0
with st.container(key="kpi-row"):
    metrics = st.columns([1, 1.7, 0.9, 1.25, 1, 1])
    for column, label, value in [
        (0, "Orders", f"{order_count:,}"),
        (1, "Gross GMV", f"INR {gross_gmv:,.0f}"),
        (2, "AOV", f"INR {aov:,.0f}"),
        (3, "Margin / order", f"INR {margin_per_order:,.2f}"),
        (4, "Night repeat", f"{repeat_rate:.1f}%"),
        (5, "On-time", f"{on_time_pct:.1f}%"),
    ]:
        metrics[column].metric(label, value)
st.caption(
    "All KPIs and charts use the selected city, hour band, week, and assigned-user group. "
    "Night repeat denominator: customers with at least one selected night order."
)
st.markdown("---")

st.subheader("Order trend")
weekly = (
    filtered.groupby(["week_start", "period"])
    .size()
    .rename("orders")
    .reset_index()
)
trend = go.Figure()
for period, color in [("day", GREY), ("night", ACCENT)]:
    line = weekly.loc[weekly["period"].eq(period)].sort_values("week_start")
    if not line.empty:
        trend.add_trace(
            go.Scatter(
                x=line["week_start"].astype(str),
                y=line["orders"],
                mode="lines+markers",
                name=period,
                line=dict(color=color, width=2),
                marker=dict(size=5),
                showlegend=True,
            )
        )
    if not line.empty:
        trend.add_annotation(
            x=1.01,
            y=float(line.iloc[-1]["orders"]),
            xref="paper",
            yref="y",
            text=period,
            showarrow=False,
            xanchor="left",
            font=dict(color=color, family="Montserrat, sans-serif"),
        )
st.plotly_chart(chart_layout(trend, 300), use_container_width=True, key="order-trend")
st.markdown("---")

left, right = st.columns(2, gap="large")
with left:
    st.subheader("Contribution margin by hour band")
    hour_summary = (
        filtered.groupby(["hour_band", "period"])["contribution_margin_inr"]
        .mean()
        .reset_index(name="margin_per_order")
    )
    hour_order = [
        band for band in band_options if band in set(hour_summary["hour_band"])
    ]
    figure = go.Figure()
    for period, color in [("day", GREY), ("night", ACCENT)]:
        values = hour_summary.loc[hour_summary["period"].eq(period)].set_index(
            "hour_band"
        )
        bands = [band for band in hour_order if band in values.index]
        figure.add_trace(
            go.Bar(
                x=bands,
                y=[values.loc[band, "margin_per_order"] for band in bands],
                marker_color=color,
                name=period,
                showlegend=True,
            )
        )
    st.plotly_chart(
        chart_layout(figure), use_container_width=True, key="margin-by-hour"
    )
with right:
    st.subheader("Contribution margin by city")
    city_summary = (
        filtered.groupby(["city", "period"])["contribution_margin_inr"]
        .mean()
        .reset_index(name="margin_per_order")
    )
    figure = go.Figure()
    for period, color in [("day", GREY), ("night", ACCENT)]:
        values = city_summary.loc[city_summary["period"].eq(period)]
        figure.add_trace(
            go.Bar(
                x=values["city"],
                y=values["margin_per_order"],
                marker_color=color,
                name=period,
                showlegend=True,
            )
        )
    st.plotly_chart(
        chart_layout(figure), use_container_width=True, key="margin-by-city"
    )
st.markdown("---")

st.subheader("Free-delivery lift by week")
eligible_users = user_frame.loc[
    user_frame["city"].isin(selected_cities)
    & user_frame["experiment_group"].isin(selected_groups)
].copy()
selected_night_orders = filtered.loc[filtered["is_night"]]
week_counts = (
    selected_night_orders.groupby(["customer_id", "week_start"])
    .size()
    .rename("night_orders")
    .reset_index()
)
weekly_lift = []
if {"control", "free_delivery"}.issubset(set(selected_groups)):
    launch_weeks = sorted(week for week in selected_weeks if week >= LAUNCH_DATE)
    for week in launch_weeks:
        users_for_week = eligible_users.merge(
            week_counts.loc[week_counts["week_start"].eq(week)],
            on="customer_id",
            how="left",
        )
        users_for_week["night_orders"] = users_for_week["night_orders"].fillna(0)
        means = users_for_week.groupby("experiment_group")["night_orders"].mean()
        control_mean = float(means.get("control", 0.0))
        treatment_mean = float(means.get("free_delivery", 0.0))
        weekly_lift.append(
            {
                "week_start": str(week),
                "lift_pct": (
                    100 * (treatment_mean - control_mean) / control_mean
                    if control_mean
                    else None
                ),
            }
        )
    lift_frame = pd.DataFrame(weekly_lift)
    if lift_frame.empty:
        st.info("Select at least one week on or after the launch date.")
    else:
        figure = go.Figure(
            go.Bar(
                x=lift_frame["week_start"],
                y=lift_frame["lift_pct"],
                marker_color=ACCENT,
                showlegend=False,
            )
        )
        figure.add_hline(y=0, line_color=GREY, line_width=1)
        figure.update_yaxes(ticksuffix="%")
        st.plotly_chart(
            chart_layout(figure, 300), use_container_width=True, key="weekly-lift"
        )
        if lift_frame["lift_pct"].isna().any():
            st.caption("Lift is omitted for weeks with zero control night orders.")
else:
    st.info("Select both experiment groups to compare weekly night-order lift.")
st.markdown("---")

with st.expander("Drill down: city → hour band → week"):
    drill_cities = sorted(filtered["city"].dropna().unique())
    if drill_cities:
        drill_city = st.selectbox("Drill-down city", drill_cities)
        city_rows = filtered.loc[filtered["city"].eq(drill_city)]
        drill_bands = sorted(city_rows["hour_band"].dropna().unique())
        if drill_bands:
            drill_band = st.selectbox("Drill-down hour band", drill_bands)
            band_rows = city_rows.loc[city_rows["hour_band"].eq(drill_band)]
            drill_weeks = sorted(band_rows["week_start"].dropna().unique())
            if drill_weeks:
                drill_week = st.selectbox(
                    "Drill-down week", drill_weeks, format_func=str
                )
                drill_rows = band_rows.loc[band_rows["week_start"].eq(drill_week)]
                st.write(
                    f"{len(drill_rows):,} delivered orders · "
                    f"INR {drill_rows['contribution_margin_inr'].sum():,.2f} total margin · "
                    f"INR {drill_rows['contribution_margin_inr'].mean():,.2f} per order"
                )
                st.dataframe(
                    drill_rows[
                        [
                            "order_id",
                            "created_at",
                            "customer_id",
                            "gmv",
                            "net_gmv",
                            "delivery_fee",
                            "contribution_margin_inr",
                            "experiment_group",
                        ]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
    else:
        st.caption("No orders match the selected filters.")

with st.expander("Underlying selected delivered orders"):
    st.dataframe(
        filtered[
            [
                "order_id",
                "created_at",
                "city",
                "hour_band",
                "customer_id",
                "gmv",
                "net_gmv",
                "contribution_margin_inr",
                "experiment_group",
            ]
        ].sort_values("created_at", ascending=False),
        use_container_width=True,
        hide_index=True,
    )
