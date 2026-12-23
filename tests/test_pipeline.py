"""Focused consistency checks for generated analysis outputs."""

import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN = ROOT / "data" / "clean"


class PipelineChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.orders = pd.read_parquet(CLEAN / "orders.parquet")
        cls.economics = pd.read_parquet(CLEAN / "economics.parquet")

    def test_orders_are_unique_and_timestamps_are_ist(self) -> None:
        self.assertFalse(self.orders["order_id"].duplicated().any())
        self.assertEqual(
            str(self.orders["created_at"].dt.tz),
            "Asia/Kolkata",
        )

    def test_night_flag_uses_ist_clock_hour(self) -> None:
        expected = self.orders["created_at"].dt.hour.lt(4)
        pd.testing.assert_series_equal(
            self.orders["is_night"].astype(bool), expected, check_names=False
        )

    def test_fixed_store_costs_and_waterfall_reconcile(self) -> None:
        calendar = pd.read_csv(CLEAN / "store_night_calendar.csv")
        expected_fixed_cost = calendar["fixed_cost_inr"].sum()
        night = self.economics.loc[
            self.economics["is_night"]
            & self.economics["created_at"].ge(
                pd.Timestamp("2026-09-28", tz="Asia/Kolkata")
            )
        ]
        allocated_cost = (
            night["allocated_per_order_inr"]
            + night["stranded_cost_per_order_inr"]
        ).sum()
        self.assertAlmostEqual(expected_fixed_cost, allocated_cost, places=2)

        waterfall = pd.read_csv(CLEAN / "margin_waterfall.csv")
        calculated_margin = (
            waterfall["product_gross_margin_inr"]
            + waterfall["delivery_fees_inr"]
            - waterfall["rider_cost_inr"]
            - waterfall["packaging_cost_inr"]
            - waterfall["store_cost_inr"]
            - waterfall["stranded_store_cost_inr"]
        )
        self.assertTrue(
            (calculated_margin - waterfall["contribution_margin_inr"])
            .abs()
            .lt(0.01)
            .all()
        )

    def test_sql_results_match_independent_pandas_checks(self) -> None:
        checks = pd.read_csv(CLEAN / "sql_pandas_cross_checks.csv")
        self.assertTrue(checks["passed"].all())


if __name__ == "__main__":
    unittest.main()
