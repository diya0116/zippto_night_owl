SELECT CAST(value AS BIGINT) AS duplicate_order_rows_removed
FROM cleaning_summary
WHERE metric = 'duplicate_order_rows_removed';
