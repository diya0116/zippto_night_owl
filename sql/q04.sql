SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    AVG(gmv) AS average_order_value_inr,
    COUNT(*) AS delivered_orders
FROM orders
WHERE created_at >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
GROUP BY is_night
ORDER BY is_night DESC;
