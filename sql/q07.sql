SELECT
    city,
    SUM(contribution_margin_inr) / COUNT(*) AS night_margin_per_order_inr,
    SUM(contribution_margin_inr) AS total_night_margin_inr,
    COUNT(*) AS night_orders
FROM economics
WHERE created_at >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
  AND is_night
GROUP BY city
ORDER BY night_margin_per_order_inr ASC
LIMIT 1;
