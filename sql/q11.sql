SELECT CAST(value AS BIGINT) AS raw_utc_rows
FROM cleaning_summary
WHERE metric = 'raw_utc_rows';
