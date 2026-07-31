-- ============================================================================
-- Audit Log Table DDL
-- ============================================================================
-- 
-- This script creates the comprehensive audit log table that tracks all load
-- operations with detailed execution metadata, idempotency tracking, and
-- error classification.
--
-- Key Features:
-- - One audit entry per file (not per pattern) for file-level lineage
-- - Idempotency tracking via (file_path, etag_checksum) for SUCCESS entries
-- - Error classification (CONFIG, VALIDATION, RUNTIME, DATA)
-- - Captures source pattern from control table for traceability
--
-- Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7
-- ============================================================================

USE ROLE dbt_role;
USE DATABASE <your_database>;
USE SCHEMA config;

-- ============================================================================
-- Audit Log Table Schema
-- ============================================================================

CREATE TABLE IF NOT EXISTS config.dbt_audit_log (
  -- ============================================================================
  -- Identity
  -- ============================================================================
  audit_id INTEGER AUTOINCREMENT PRIMARY KEY
    COMMENT 'Auto-incrementing primary key for audit entries',
  
  -- ============================================================================
  -- Run Context
  -- ============================================================================
  run_id VARCHAR(200) NOT NULL
    COMMENT 'Run identifier (format: pipeline_env_timestamp). Groups all loads in single execution.',
  
  mapping_id INTEGER
    COMMENT 'Foreign key to file_load_control.mapping_id. NULL if mapping deleted.',
  
  source_file_pattern VARCHAR(500)
    COMMENT 'Pattern from control table that matched this file. Enables traceability from pattern to resolved files.',
  
  -- ============================================================================
  -- File Identification
  -- ============================================================================
  file_path VARCHAR(1000) NOT NULL
    COMMENT 'Full path to the loaded file (e.g., sales/orders_20250121.csv). Resolved from pattern match.',
  
  etag_checksum VARCHAR(64) NOT NULL
    COMMENT 'Checksum computed from metadata$filename + metadata$file_size + metadata$file_last_modified. Used for idempotency.',
  
  -- ============================================================================
  -- Target Information
  -- ============================================================================
  target_table_name VARCHAR(200)
    COMMENT 'Target table name (without raw_/refined_ prefix)',
  
  zone VARCHAR(20)
    COMMENT 'Data zone: RAW or REFINED',
  
  -- ============================================================================
  -- Load Configuration
  -- ============================================================================
  load_mode VARCHAR(20)
    COMMENT 'Load mode from control table: FULL or INCREMENTAL',
  
  -- ============================================================================
  -- Execution Timing
  -- ============================================================================
  execution_start_ts TIMESTAMP_NTZ
    COMMENT 'Timestamp when load operation started',
  
  execution_end_ts TIMESTAMP_NTZ
    COMMENT 'Timestamp when load operation completed (success or failure)',
  
  execution_duration_seconds NUMBER(10,2)
    COMMENT 'Duration of load operation in seconds. Computed as (end_ts - start_ts).',
  
  -- ============================================================================
  -- Data Metrics
  -- ============================================================================
  rows_read INTEGER DEFAULT 0
    COMMENT 'Number of rows read from source file',
  
  rows_inserted INTEGER DEFAULT 0
    COMMENT 'Number of rows inserted into target table',
  
  rows_updated INTEGER DEFAULT 0
    COMMENT 'Number of rows updated in target table (INCREMENTAL mode only)',
  
  rows_deleted INTEGER DEFAULT 0
    COMMENT 'Number of rows marked as deleted (delete detection only)',
  
  -- ============================================================================
  -- Status and Idempotency
  -- ============================================================================
  status VARCHAR(20) NOT NULL
    COMMENT 'Load status: SUCCESS, FAILED, or SKIPPED',
  
  skip_reason VARCHAR(200)
    COMMENT 'Reason for skip: FILE_NOT_FOUND, ALREADY_LOADED, LOAD_ONCE_COMPLETED, etc.',
  
  idempotency_decision VARCHAR(50)
    COMMENT 'Idempotency decision: SKIP_DUPLICATE, SKIP_LOAD_ONCE, FORCE_RELOAD, NEW_LOAD',
  
  -- ============================================================================
  -- Error Details
  -- ============================================================================
  error_code VARCHAR(50)
    COMMENT 'Snowflake error code (if applicable)',
  
  error_type VARCHAR(50)
    COMMENT 'Error classification: CONFIG, VALIDATION, RUNTIME, DATA',
  
  error_message VARCHAR(5000)
    COMMENT 'Error message with PII redacted. Truncated if exceeds 5000 chars.',
  
  -- ============================================================================
  -- Audit Metadata
  -- ============================================================================
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
    COMMENT 'Timestamp when audit entry was created'
);

-- ============================================================================
-- Comments on Table
-- ============================================================================

COMMENT ON TABLE config.dbt_audit_log IS 
  'Audit log for all load operations. One entry per file (not per pattern) for file-level lineage and idempotency tracking.';

-- ============================================================================
-- Indexes for Performance
-- ============================================================================

-- Index on run_id for run-level queries and summary generation
CREATE INDEX IF NOT EXISTS idx_audit_run_id 
  ON config.dbt_audit_log (run_id);

-- Index on (file_path, etag_checksum) for idempotency checks
CREATE INDEX IF NOT EXISTS idx_audit_idempotency 
  ON config.dbt_audit_log (file_path, etag_checksum);

-- Index on status for filtering SUCCESS/FAILED/SKIPPED entries
CREATE INDEX IF NOT EXISTS idx_audit_status 
  ON config.dbt_audit_log (status);

-- Index on mapping_id for tracing loads by mapping
CREATE INDEX IF NOT EXISTS idx_audit_mapping 
  ON config.dbt_audit_log (mapping_id);

-- Index on execution_start_ts for time-based queries
CREATE INDEX IF NOT EXISTS idx_audit_start_ts 
  ON config.dbt_audit_log (execution_start_ts);

-- ============================================================================
-- Partial Unique Constraint Workaround
-- ============================================================================
-- 
-- Snowflake does not support partial unique constraints (WHERE clause).
-- The desired constraint is:
--   UNIQUE (file_path, etag_checksum) WHERE status = 'SUCCESS'
--
-- This constraint will be enforced via application logic in the load_files macro:
-- 1. Before inserting SUCCESS entry, check if (file_path, etag_checksum, status='SUCCESS') exists
-- 2. If exists, skip the load (idempotency)
-- 3. If not exists, proceed with load and insert SUCCESS entry
--
-- A dbt test will validate this constraint is not violated.
-- See: tests/assert_audit_log_unique_success.sql
--
-- ============================================================================

-- ============================================================================
-- Verification
-- ============================================================================

-- Describe table structure
DESC TABLE config.dbt_audit_log;

-- Verify indexes
SHOW INDEXES IN TABLE config.dbt_audit_log;

-- ============================================================================
-- Sample Insert (for testing)
-- ============================================================================

-- Example: Successful load
INSERT INTO config.dbt_audit_log (
  run_id,
  mapping_id,
  source_file_pattern,
  file_path,
  etag_checksum,
  target_table_name,
  zone,
  load_mode,
  execution_start_ts,
  execution_end_ts,
  execution_duration_seconds,
  rows_read,
  rows_inserted,
  rows_updated,
  rows_deleted,
  status,
  idempotency_decision
) VALUES (
  'test_dev_20250121_120000',
  1,
  'sales/orders_*.csv',
  'sales/orders_20250121.csv',
  'a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6',
  'orders',
  'RAW',
  'FULL',
  '2025-01-21 12:00:00',
  '2025-01-21 12:01:30',
  90.00,
  1000,
  1000,
  0,
  0,
  'SUCCESS',
  'NEW_LOAD'
);

-- Example: Skipped load (already loaded)
INSERT INTO config.dbt_audit_log (
  run_id,
  mapping_id,
  source_file_pattern,
  file_path,
  etag_checksum,
  target_table_name,
  zone,
  load_mode,
  execution_start_ts,
  execution_end_ts,
  execution_duration_seconds,
  rows_read,
  rows_inserted,
  rows_updated,
  rows_deleted,
  status,
  skip_reason,
  idempotency_decision
) VALUES (
  'test_dev_20250121_130000',
  1,
  'sales/orders_*.csv',
  'sales/orders_20250121.csv',
  'a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6',
  'orders',
  'RAW',
  'FULL',
  '2025-01-21 13:00:00',
  '2025-01-21 13:00:01',
  1.00,
  0,
  0,
  0,
  0,
  'SKIPPED',
  'ALREADY_LOADED',
  'SKIP_DUPLICATE'
);

-- Example: Failed load
INSERT INTO config.dbt_audit_log (
  run_id,
  mapping_id,
  source_file_pattern,
  file_path,
  etag_checksum,
  target_table_name,
  zone,
  load_mode,
  execution_start_ts,
  execution_end_ts,
  execution_duration_seconds,
  rows_read,
  rows_inserted,
  rows_updated,
  rows_deleted,
  status,
  error_code,
  error_type,
  error_message
) VALUES (
  'test_dev_20250121_140000',
  2,
  'events/clickstream.json',
  'events/clickstream_20250121.json',
  'b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7',
  'clickstream',
  'RAW',
  'INCREMENTAL',
  '2025-01-21 14:00:00',
  '2025-01-21 14:00:15',
  15.00,
  0,
  0,
  0,
  0,
  'FAILED',
  '100038',
  'DATA',
  'Schema mismatch: column event_type has incompatible type (expected VARCHAR, found NUMBER)'
);

-- Verify inserts
SELECT 
  audit_id,
  run_id,
  file_path,
  status,
  skip_reason,
  idempotency_decision,
  rows_read,
  rows_inserted,
  error_type
FROM config.dbt_audit_log
ORDER BY created_ts DESC;

-- ============================================================================
-- Usage Examples
-- ============================================================================

-- Query 1: Check if file already loaded (idempotency check)
SELECT COUNT(*) as already_loaded
FROM config.dbt_audit_log
WHERE file_path = 'sales/orders_20250121.csv'
  AND etag_checksum = 'a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6'
  AND status = 'SUCCESS';

-- Query 2: Get all loads for a specific run
SELECT 
  file_path,
  status,
  rows_read,
  rows_inserted,
  execution_duration_seconds,
  error_type
FROM config.dbt_audit_log
WHERE run_id = 'test_dev_20250121_120000'
ORDER BY execution_start_ts;

-- Query 3: Get failed loads with error details
SELECT 
  run_id,
  file_path,
  target_table_name,
  error_type,
  error_code,
  error_message,
  execution_start_ts
FROM config.dbt_audit_log
WHERE status = 'FAILED'
ORDER BY execution_start_ts DESC
LIMIT 10;

-- Query 4: Get load history for a specific file pattern
SELECT 
  run_id,
  file_path,
  status,
  rows_read,
  execution_start_ts
FROM config.dbt_audit_log
WHERE source_file_pattern = 'sales/orders_*.csv'
ORDER BY execution_start_ts DESC;

-- Query 5: Get idempotency statistics
SELECT 
  idempotency_decision,
  COUNT(*) as count
FROM config.dbt_audit_log
GROUP BY idempotency_decision
ORDER BY count DESC;

-- ============================================================================
-- Notes
-- ============================================================================
-- 
-- Per-File Audit Entries:
-- - One entry per file (not per pattern) for file-level lineage
-- - source_file_pattern captured for traceability from pattern to files
-- - Enables precise idempotency tracking and retry logic
--
-- ETag Computation:
-- - Computed from metadata$filename + metadata$file_size + metadata$file_last_modified
-- - Must use metadata columns from LIST/COPY context (not separate queries)
-- - Ensures checksum matches the actual file being loaded
--
-- Idempotency Logic:
-- - Check (file_path, etag_checksum, status='SUCCESS') before loading
-- - If exists: skip load, insert SKIPPED entry with skip_reason='ALREADY_LOADED'
-- - If not exists: proceed with load, insert SUCCESS entry
-- - force_reload flag bypasses this check
--
-- Status Values:
-- - SUCCESS: Load completed successfully
-- - FAILED: Load failed with error
-- - SKIPPED: Load skipped (already loaded, file not found, load_once, etc.)
--
-- Skip Reasons:
-- - ALREADY_LOADED: File with same etag already loaded successfully
-- - LOAD_ONCE_COMPLETED: Mapping has load_once=true and last_loaded_ts set
-- - FILE_NOT_FOUND: File pattern matched no files in stage
-- - VALIDATION_ERROR: Mapping configuration invalid
--
-- Idempotency Decisions:
-- - SKIP_DUPLICATE: File already loaded (same etag)
-- - SKIP_LOAD_ONCE: load_once flag prevents reload
-- - FORCE_RELOAD: force_reload flag bypasses idempotency
-- - NEW_LOAD: File not previously loaded
--
-- Error Types:
-- - CONFIG: Configuration error (invalid credentials, missing stage)
-- - VALIDATION: Validation error (invalid mapping, missing unique keys)
-- - RUNTIME: Runtime error (network timeout, warehouse provisioning)
-- - DATA: Data error (schema mismatch, type conversion, constraint violation)
--
-- PII Redaction:
-- - error_message should have PII redacted before storage
-- - Scan for patterns: emails, SSNs, credit cards
-- - Replace with [REDACTED] while preserving context
--
-- ============================================================================
