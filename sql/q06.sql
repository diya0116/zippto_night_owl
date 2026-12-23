SELECT
    CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
    SUM(contribution_margin_inr) / COUNT(*) AS margin_per_order_inr,
    SUM(contribution_margin_inr) AS total_contribution_margin_inr,
    COUNT(*) AS delivered_orders
FROM economics
WHERE created_at >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
GROUP BY is_night
ORDER BY is_night DESC;
