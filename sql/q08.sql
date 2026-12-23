WITH customer_night_orders AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM orders
    WHERE created_at >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
      AND is_night
    GROUP BY customer_id
)
SELECT
    100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*) AS repeat_rate_pct,
    COUNT(*) AS customers_with_a_night_order,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_customers
FROM customer_night_orders;
