SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    100.0 * AVG(
        CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END
    ) AS on_time_pct,
    COUNT(*) AS delivered_orders
FROM orders
WHERE created_at >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
GROUP BY is_night
ORDER BY is_night DESC;
