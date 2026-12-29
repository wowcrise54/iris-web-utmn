-- Run in psql in iris_db, and separately in iris_tasks, after a representative
-- observation window. No reset, statement text, parameters, or application data.
\set ON_ERROR_STOP on
BEGIN READ ONLY;
SET LOCAL statement_timeout = '15s';
SELECT current_database() AS database, now() AS captured_at,
       current_setting('shared_buffers') AS shared_buffers,
       current_setting('work_mem') AS work_mem,
       current_setting('max_connections') AS max_connections;
SELECT stats_reset, temp_files, pg_size_pretty(temp_bytes) AS temp_writes,
       blks_read, blks_hit, deadlocks
FROM pg_stat_database WHERE datname = current_database();
SELECT relname, n_live_tup, seq_scan, seq_tup_read, idx_scan
FROM pg_stat_user_tables
WHERE relname IN ('alerts', 'alert_analysis', 'similar_alerts_cache',
                  'alert_iocs_association', 'alert_assets_association', 'celery_taskmeta')
ORDER BY seq_tup_read DESC;

SELECT EXISTS (SELECT FROM pg_extension WHERE extname = 'pg_stat_statements')
       AND 'pg_stat_statements' = ANY(regexp_split_to_array(
           current_setting('shared_preload_libraries'), '\s*,\s*')) AS has_profile \gset
\if :has_profile
SELECT stats_reset FROM pg_stat_statements_info;
SELECT queryid, calls, rows, round(total_exec_time::numeric, 1) AS total_ms,
       round(mean_exec_time::numeric, 2) AS mean_ms,
       shared_blks_hit, shared_blks_read, temp_blks_read, temp_blks_written
FROM pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND toplevel AND queryid IS NOT NULL
ORDER BY total_exec_time DESC LIMIT 20;
\else
\echo 'No pg_stat_statements in this database or preload list. See v3/ALERT-PERFORMANCE.md.'
\endif

SELECT current_database() = 'iris_tasks'
       AND to_regclass('public.celery_taskmeta') IS NOT NULL AS has_tasks \gset
\if :has_tasks
EXPLAIN (ANALYZE, BUFFERS)
SELECT * FROM public.celery_taskmeta WHERE task_id = 'iris-performance-missing-task-id';
\endif
COMMIT;
