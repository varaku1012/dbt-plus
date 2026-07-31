-- ============================================================================
-- Run Summary Table DDL
-- ============================================================================
-- 
-- This script creates the run summary table that aggregates run-level metrics
-- for observability and monitoring. One row per run_id with aggregated counts
-- and metrics from the audit log.
--
-- Requirements: 13.6, 13.7
-- ============================================================================

USE ROLE dbt_role;
USE DATABASE <your_database>;
USE SCHEMA config;

-- ============================================================================
-- Run Summary Table Schema
-- ============================================================================

CREATE TABLE IF NOT EXISTS config.dbt_run_summary (
  -- ============================================================================
  -- Identity
  -- ============================================================================
  summary_id INTEGER AUTOINCREMENT PRIMARY KEY
    COMMENT 'Auto-incrementing primary key for summary entries',
  
  run_id VARCHAR(200) NOT NULL UNIQUE
    COMMENT 'Run identifier (format: pipeline_env_timestamp). Unique per execution.',
  
  -- ============================================================================
  -- Execution Timing
  -- ============================================================================
  run_start_ts TIMESTAMP_NTZ NOT NULL
    COMMENT 'Timestamp when run started (first mapping processed)',
  
  run_end_ts TIMESTAMP_NTZ
    COMMENT 'Timestamp when run completed (last mapping processed)',
  
  execution_duration_seconds NUMBER(10,2)
    COMMENT 'Total duration of run in seconds. Computed as (run_end_ts - run_start_ts).',
  
  -- ============================================================================
  -- Mapping Counts
  -- ============================================================================
  total_mappings INTEGER
    COMMENT 'Total number of mappings processed in this run',
  
  success_count INTEGER DEFAULT 0
    COMMENT 'Number of mappings that completed successfully',
  
  failed_count INTEGER DEFAULT 0
    COMMENT 'Number of mappings that failed with errors',
  
  skipped_count INTEGER DEFAULT 0
    COMMENT 'Number of mappings that were skipped (idempotency, file not found, etc.)',
  
  -- ============================================================================
  -- Data Metrics (Aggregated)
  -- ============================================================================
  total_rows_read INTEGER DEFAULT 0
    COMMENT 'Total rows read from all source files in this run',
  
  total_rows_inserted INTEGER DEFAULT 0
    COMMENT 'Total rows inserted across all target tables in this run',
  
  total_rows_updated INTEGER DEFAULT 0
    COMMENT 'Total rows updated across all target tables in this run (INCREMENTAL mode)',
  
  total_rows_deleted INTEGER DEFAULT 0
    COMMENT 'Total rows marked as deleted in this run (delete detection)',
  
  -- ============================================================================
  -- Audit Metadata
  -- ============================================================================
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
    COMMENT 'Timestamp when summary entry was created'
);

-- ============================================================================
-- Comments on Table
-- ============================================================================

COMMENT ON TABLE config.dbt_run_summary IS 
  'Run-level summary with aggregated metrics from audit log. One row per run_id for observability and monitoring.';

-- ============================================================================
-- Indexes for Performance
-- ============================================================================

-- Index on run_start_ts for time-based queries and dashboards
CREATE INDEX IF NOT EXISTS idx_summary_start_ts 
  ON config.dbt_run_summary (run_start_ts);

-- ============================================================================
-- Verification
-- ============================================================================

-- Describe table structure
DESC TABLE config.dbt_run_summary;

-- Verify indexes
SHOW INDEXES IN TABLE config.dbt_run_summary;

-- ============================================================================
-- Sample Insert (for testing)
-- ============================================================================

-- Example: Successful run with mixed results
INSERT INTO config.dbt_run_summary (
  run_id,
  run_start_ts,
  run_end_ts,
  execution_duration_seconds,
  total_mappings,
  success_count,
  failed_count,
  skipped_count,
  total_rows_read,
  total_rows_inserted,
  total_rows_updated,
  total_rows_deleted
) VALUES (
  'test_dev_20250121_120000',
  '2025-01-21 12:00:00',
  '2025-01-21 12:05:30',
  330.00,
  5,
  3,
  1,
  1,
  15000,
  14500,
  200,
  50
);

-- Example: Run with all skipped (no work)
INSERT INTO config.dbt_run_summary (
  run_id,
  run_start_ts,
  run_end_ts,
  execution_duration_seconds,
  total_mappings,
  success_count,
  failed_count,
  skipped_count,
  total_rows_read,
  total_rows_inserted,
  total_rows_updated,
  total_rows_deleted
) VALUES (
  'test_dev_20250121_130000',
  '2025-01-21 13:00:00',
  '2025-01-21 13:00:05',
  5.00,
  3,
  0,
  0,
  3,
  0,
  0,
  0,
  0
);

-- Verify inserts
SELECT 
  summary_id,
  run_id,
  run_start_ts,
  total_mappings,
  success_count,
  failed_count,
  skipped_count,
  total_rows_read,
  total_rows_inserted,
  execution_duration_seconds
FROM config.dbt_run_summary
ORDER BY run_start_ts DESC;

-- ============================================================================
-- Usage Examples
-- ============================================================================

-- Query 1: Get latest run summary
SELECT 
  run_id,
  run_start_ts,
  total_mappings,
  success_count,
  failed_count,
  skipped_count,
  total_rows_read,
  total_rows_inserted,
  execution_duration_seconds
FROM config.dbt_run_summary
ORDER BY run_start_ts DESC
LIMIT 1;

-- Query 2: Get run success rate over time
SELECT 
  DATE_TRUNC('day', run_start_ts) as run_date,
  COUNT(*) as total_runs,
  SUM(success_count) as total_success,
  SUM(failed_count) as total_failed,
  SUM(skipped_count) as total_skipped,
  ROUND(SUM(success_count)::FLOAT / NULLIF(SUM(total_mappings), 0) * 100, 2) as success_rate_pct
FROM config.dbt_run_summary
GROUP BY DATE_TRUNC('day', run_start_ts)
ORDER BY run_date DESC;

-- Query 3: Get runs with failures
SELECT 
  run_id,
  run_start_ts,
  total_mappings,
  failed_count,
  execution_duration_seconds
FROM config.dbt_run_summary
WHERE failed_count > 0
ORDER BY run_start_ts DESC;

-- Query 4: Get data volume trends
SELECT 
  DATE_TRUNC('day', run_start_ts) as run_date,
  SUM(total_rows_read) as daily_rows_read,
  SUM(total_rows_inserted) as daily_rows_inserted,
  SUM(total_rows_updated) as daily_rows_updated,
  AVG(execution_duration_seconds) as avg_duration_seconds
FROM config.dbt_run_summary
GROUP BY DATE_TRUNC('day', run_start_ts)
ORDER BY run_date DESC;

-- Query 5: Get run performance statistics
SELECT 
  AVG(execution_duration_seconds) as avg_duration,
  MIN(execution_duration_seconds) as min_duration,
  MAX(execution_duration_seconds) as max_duration,
  PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY execution_duration_seconds) as median_duration,
  PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY execution_duration_seconds) as p95_duration
FROM config.dbt_run_summary
WHERE run_start_ts >= DATEADD('day', -30, CURRENT_TIMESTAMP());

-- ============================================================================
-- Aggregation Query (for generate_run_summary macro)
-- ============================================================================
-- 
-- This query shows how to aggregate audit log entries into run summary.
-- The generate_run_summary macro will use similar logic.

SELECT 
  run_id,
  MIN(execution_start_ts) as run_start_ts,
  MAX(execution_end_ts) as run_end_ts,
  DATEDIFF('second', MIN(execution_start_ts), MAX(execution_end_ts)) as execution_duration_seconds,
  COUNT(DISTINCT mapping_id) as total_mappings,
  SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) as success_count,
  SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) as failed_count,
  SUM(CASE WHEN status = 'SKIPPED' THEN 1 ELSE 0 END) as skipped_count,
  SUM(rows_read) as total_rows_read,
  SUM(rows_inserted) as total_rows_inserted,
  SUM(rows_updated) as total_rows_updated,
  SUM(rows_deleted) as total_rows_deleted
FROM config.dbt_audit_log
WHERE run_id = 'test_dev_20250121_120000'
GROUP BY run_id;

-- ============================================================================
-- Notes
-- ============================================================================
-- 
-- Run Summary Generation:
-- - Generated at end of load_files execution
-- - Aggregates all audit log entries for current run_id
-- - Provides high-level view of run success/failure
-- - Used for monitoring dashboards and alerting
--
-- Metrics Calculation:
-- - total_mappings: COUNT(DISTINCT mapping_id) from audit log
-- - success_count: COUNT(*) WHERE status='SUCCESS'
-- - failed_count: COUNT(*) WHERE status='FAILED'
-- - skipped_count: COUNT(*) WHERE status='SKIPPED'
-- - total_rows_*: SUM(rows_*) across all audit entries
-- - execution_duration: MAX(end_ts) - MIN(start_ts)
--
-- Monitoring Use Cases:
-- - Track success rate over time
-- - Alert on failed_count > threshold
-- - Monitor data volume trends
-- - Identify performance degradation
-- - Generate SLA compliance reports
--
-- Dashboard Queries:
-- - Daily/hourly success rate
-- - Data volume processed per day
-- - Average execution duration
-- - Failure rate by error type (join with audit log)
-- - Top slowest runs
--
-- Retention:
-- - Keep run summaries longer than audit log (lighter weight)
-- - Archive audit log after 90 days, keep summaries for 1 year
-- - Use for historical trend analysis
--
-- ============================================================================
