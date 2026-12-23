WITH group_metrics AS (
    SELECT
        a.experiment_group,
        COUNT(DISTINCT a.customer_id) AS assigned_users,
        COUNT(o.order_id) AS night_orders,
        COUNT(o.order_id) * 1.0 / COUNT(DISTINCT a.customer_id)
            AS night_orders_per_assigned_user
    FROM assignments AS a
    LEFT JOIN orders AS o
        ON o.customer_id = a.customer_id
       AND o.created_at >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
       AND o.is_night
    GROUP BY a.experiment_group
)
SELECT
    group_metrics.*,
    100.0 * (
        free_delivery.night_orders_per_assigned_user
        - control.night_orders_per_assigned_user
    ) / control.night_orders_per_assigned_user AS percent_lift_vs_control
FROM group_metrics
CROSS JOIN (
    SELECT night_orders_per_assigned_user
    FROM group_metrics
    WHERE experiment_group = 'control'
) AS control
CROSS JOIN (
    SELECT night_orders_per_assigned_user
    FROM group_metrics
    WHERE experiment_group = 'free_delivery'
) AS free_delivery
ORDER BY group_metrics.experiment_group;
