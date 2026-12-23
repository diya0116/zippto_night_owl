SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    100.0 * SUM(refunded_gmv) / SUM(gmv) AS refunded_gmv_pct,
    SUM(refunded_gmv) AS refunded_gmv_inr,
    SUM(gmv) AS gross_gmv_inr
FROM orders
WHERE created_at >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
GROUP BY is_night
ORDER BY is_night DESC;
