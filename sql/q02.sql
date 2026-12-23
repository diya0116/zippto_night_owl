SELECT
    city,
    SUM(net_gmv) AS net_gmv_inr
FROM orders
WHERE created_at >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
GROUP BY city
ORDER BY net_gmv_inr DESC;
