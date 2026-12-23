SELECT
    100.0 * COUNT(*) FILTER (WHERE is_night) / COUNT(*) AS night_order_share_pct
FROM orders
WHERE created_at >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30';
