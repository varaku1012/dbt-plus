-- ============================================================================
-- Enhanced Control Table DDL
-- ============================================================================
-- 
-- This script creates the comprehensive control table that drives the
-- metadata-driven ingestion process. Each row represents a mapping from
-- a source file pattern in ADLS to target tables in Snowflake.
--
-- Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8
-- ============================================================================

USE ROLE dbt_role;
USE DATABASE <your_database>;
USE SCHEMA config;

-- ============================================================================
-- Control Table Schema
-- ============================================================================

CREATE TABLE IF NOT EXISTS config.file_load_control (
  -- ============================================================================
  -- Identity
  -- ============================================================================
  mapping_id INTEGER AUTOINCREMENT PRIMARY KEY,
  
  -- ============================================================================
  -- Source Configuration
  -- ============================================================================
  stage_name VARCHAR(200) NOT NULL 
    COMMENT 'Name of the Snowflake external stage (e.g., config.adls_stage)',
  
  stage_path VARCHAR(500) 
    COMMENT 'Optional subdirectory within stage (e.g., raw/sales/). NULL for stage root.',
  
  source_file_pattern VARCHAR(500) NOT NULL 
    COMMENT 'File pattern to match (e.g., sales_*.csv, data/orders.parquet). Supports wildcards.',
  
  -- ============================================================================
  -- Target Configuration
  -- ============================================================================
  database_name VARCHAR(200) NOT NULL DEFAULT CURRENT_DATABASE()
    COMMENT 'Target Snowflake database',
  
  raw_schema VARCHAR(200) NOT NULL 
    COMMENT 'Schema for RAW zone table (e.g., sales, events)',
  
  refined_schema VARCHAR(200) NOT NULL 
    COMMENT 'Schema for Refined zone table (e.g., sales, events)',
  
  target_table_name VARCHAR(200) NOT NULL 
    COMMENT 'Base table name without prefix (e.g., orders). System adds raw_/refined_ prefix.',
  
  -- ============================================================================
  -- File Format Configuration
  -- ============================================================================
  file_format VARCHAR(20) NOT NULL 
    CHECK (file_format IN ('CSV', 'JSON', 'PARQUET'))
    COMMENT 'File format type. Must be CSV, JSON, or PARQUET.',
  
  file_format_options VARIANT 
    COMMENT 'JSON object with format-specific overrides. Example: {"delimiter": "|", "quote": "''", "null_if": ["NA", "NULL"]}',
  
  -- ============================================================================
  -- Load Configuration
  -- ============================================================================
  load_mode VARCHAR(20) NOT NULL 
    CHECK (load_mode IN ('FULL', 'INCREMENTAL'))
    COMMENT 'Load mode. FULL: truncate and reload. INCREMENTAL: merge based on unique keys.',
  
  unique_key_columns VARCHAR(500) 
    COMMENT 'Comma-delimited list of columns for INCREMENTAL merge (e.g., customer_id,order_date). Required for INCREMENTAL mode.',
  
  collision_handling_strategy VARCHAR(20) DEFAULT 'LAST_WRITE_WINS' 
    CHECK (collision_handling_strategy IN ('LAST_WRITE_WINS', 'FIRST_WRITE_WINS'))
    COMMENT 'Strategy for handling duplicate keys within RAW batch. LAST_WRITE_WINS: keep max _load_ts. FIRST_WRITE_WINS: keep min _load_ts.',
  
  -- ============================================================================
  -- Schema Evolution
  -- ============================================================================
  allow_schema_evolution BOOLEAN DEFAULT TRUE 
    COMMENT 'If TRUE, automatically add new columns from files. If FALSE, fail on schema drift. Only additive changes allowed.',
  
  -- ============================================================================
  -- Incremental Options
  -- ============================================================================
  enable_delete_detection BOOLEAN DEFAULT FALSE 
    COMMENT 'If TRUE, mark records in Refined as _is_current=FALSE when missing from RAW batch. Only for INCREMENTAL mode.',
  
  -- ============================================================================
  -- Idempotency Configuration
  -- ============================================================================
  load_once BOOLEAN DEFAULT FALSE 
    COMMENT 'If TRUE, load file only once (skip if last_loaded_ts is set). Useful for one-time historical loads.',
  
  last_loaded_ts TIMESTAMP_NTZ 
    COMMENT 'Timestamp of last successful load. Updated after each SUCCESS. Used with load_once flag.',
  
  etag_checksum VARCHAR(64) 
    COMMENT 'Checksum of last loaded file version. Computed from metadata$filename + size + last_modified.',
  
  force_reload BOOLEAN DEFAULT FALSE 
    COMMENT 'If TRUE, bypass idempotency checks and reload file. Overrides load_once and etag checks.',
  
  -- ============================================================================
  -- Orchestration
  -- ============================================================================
  is_active BOOLEAN DEFAULT TRUE 
    COMMENT 'If FALSE, mapping is skipped during load_files execution.',
  
  priority_order INTEGER DEFAULT 100 
    COMMENT 'Processing order (ascending). Lower numbers process first. Ties broken by mapping_id.',
  
  dependency_tags VARCHAR(500) 
    COMMENT 'Comma-delimited tags for custom dependency resolution (future enhancement).',
  
  group_tags VARCHAR(500) 
    COMMENT 'Comma-delimited tags for selective execution (e.g., daily, hourly). Filter with --args {group: "daily"}.',
  
  -- ============================================================================
  -- Audit Metadata
  -- ============================================================================
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP() 
    COMMENT 'Timestamp when mapping was created',
  
  updated_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP() 
    COMMENT 'Timestamp when mapping was last updated',
  
  -- ============================================================================
  -- Constraints
  -- ============================================================================
  
  -- Composite unique constraint: prevents duplicate mappings while allowing multi-target fan-out
  -- Same source can map to different targets (different schemas or table names)
  CONSTRAINT uq_mapping UNIQUE (
    stage_name, 
    stage_path, 
    source_file_pattern, 
    target_table_name, 
    raw_schema, 
    refined_schema
  )
);

-- ============================================================================
-- Comments on Table
-- ============================================================================

COMMENT ON TABLE config.file_load_control IS 
  'Metadata-driven control table for ADLS to Snowflake ingestion. Each row defines a mapping from source file pattern to target tables.';

-- ============================================================================
-- Indexes for Performance
-- ============================================================================

-- Index on is_active and priority_order for efficient query during load_files
CREATE INDEX IF NOT EXISTS idx_active_priority 
  ON config.file_load_control (is_active, priority_order, mapping_id);

-- Index on group_tags for filtered execution
CREATE INDEX IF NOT EXISTS idx_group_tags 
  ON config.file_load_control (group_tags);

-- ============================================================================
-- Verification
-- ============================================================================

-- Describe table structure
DESC TABLE config.file_load_control;

-- Verify constraints
SHOW CONSTRAINTS IN TABLE config.file_load_control;

-- Verify indexes
SHOW INDEXES IN TABLE config.file_load_control;

-- ============================================================================
-- Sample Insert (for testing)
-- ============================================================================

-- Example: CSV file with FULL load
INSERT INTO config.file_load_control (
  stage_name,
  stage_path,
  source_file_pattern,
  raw_schema,
  refined_schema,
  target_table_name,
  file_format,
  load_mode,
  priority_order,
  group_tags
) VALUES (
  'config.adls_stage',
  'sales/',
  'orders_*.csv',
  'sales',
  'sales',
  'orders',
  'CSV',
  'FULL',
  10,
  'daily'
);

-- Example: JSON file with INCREMENTAL load
INSERT INTO config.file_load_control (
  stage_name,
  stage_path,
  source_file_pattern,
  raw_schema,
  refined_schema,
  target_table_name,
  file_format,
  file_format_options,
  load_mode,
  unique_key_columns,
  collision_handling_strategy,
  enable_delete_detection,
  priority_order,
  group_tags
) VALUES (
  'config.adls_stage',
  'events/',
  'clickstream.json',
  'events',
  'events',
  'clickstream',
  'JSON',
  PARSE_JSON('{"strip_outer_array": true}'),
  'INCREMENTAL',
  'event_id,timestamp',
  'LAST_WRITE_WINS',
  FALSE,
  20,
  'hourly'
);

-- Example: Parquet file with custom delimiter override (CSV)
INSERT INTO config.file_load_control (
  stage_name,
  source_file_pattern,
  raw_schema,
  refined_schema,
  target_table_name,
  file_format,
  file_format_options,
  load_mode,
  unique_key_columns,
  allow_schema_evolution,
  priority_order
) VALUES (
  'config.adls_stage',
  'analytics/pageviews.parquet',
  'analytics',
  'analytics',
  'pageviews',
  'PARQUET',
  NULL,
  'INCREMENTAL',
  'page_id,view_timestamp',
  TRUE,
  30
);

-- Verify inserts
SELECT 
  mapping_id,
  source_file_pattern,
  target_table_name,
  load_mode,
  priority_order,
  is_active
FROM config.file_load_control
ORDER BY priority_order, mapping_id;

-- ============================================================================
-- Validation Rules
-- ============================================================================
-- 
-- The following validation rules are enforced:
--
-- 1. CHECK Constraints (enforced by Snowflake):
--    - file_format IN ('CSV', 'JSON', 'PARQUET')
--    - load_mode IN ('FULL', 'INCREMENTAL')
--    - collision_handling_strategy IN ('LAST_WRITE_WINS', 'FIRST_WRITE_WINS')
--
-- 2. Composite Unique Constraint (enforced by Snowflake):
--    - (stage_name, stage_path, source_file_pattern, target_table_name, 
--       raw_schema, refined_schema) must be unique
--
-- 3. Application-Level Validation (enforced by dbt tests and macros):
--    - INCREMENTAL mode requires non-null unique_key_columns
--    - stage_name must reference an existing stage
--    - target_table_name must be a valid Snowflake identifier
--
-- See tasks 2.2, 2.3, 2.5 for validation tests.
--
-- ============================================================================

-- ============================================================================
-- Usage Notes
-- ============================================================================
-- 
-- Multi-Target Fan-Out:
-- - Same source file can map to multiple targets by varying:
--   - target_table_name (different table names)
--   - raw_schema or refined_schema (different schemas)
-- - Example: Load sales_*.csv to both sales.orders and archive.orders
--
-- File Format Options:
-- - Override default file formats with JSON options
-- - CSV: {"delimiter": "|", "quote": "'", "null_if": ["NA", "NULL"]}
-- - JSON: {"strip_outer_array": false, "strip_null_values": true}
-- - Parquet: Generally no overrides needed (schema inferred)
--
-- Priority and Dependencies:
-- - priority_order controls execution sequence (lower = earlier)
-- - dependency_tags reserved for future dependency resolution
-- - group_tags enables selective execution: dbt run-operation load_files --args '{group: "daily"}'
--
-- Idempotency:
-- - etag_checksum computed from file metadata (filename + size + last_modified)
-- - Files skipped if (file_path, etag_checksum) already SUCCESS in audit log
-- - load_once flag: load file only once regardless of changes
-- - force_reload flag: bypass all idempotency checks
--
-- Schema Evolution:
-- - allow_schema_evolution=TRUE: automatically add new columns (additive only)
-- - allow_schema_evolution=FALSE: fail on schema drift
-- - Breaking changes (type mismatches) always fail fast
--
-- ============================================================================
