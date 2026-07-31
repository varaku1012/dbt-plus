# dbt-plus Database Context: Schema and Query Patterns

## Overview

This document details all database schemas, query patterns, and performance optimization strategies for the dbt-plus data ingestion framework. The system uses 3 control tables and a two-zone architecture (RAW → Refined) in Snowflake.

## Table Schemas

### 1. Control Table: config.file_load_control

**Purpose:** Metadata-driven configuration for all data ingestion mappings

**Schema (30+ columns):**

```sql
CREATE TABLE config.file_load_control (
  -- Primary Key
  mapping_id NUMBER AUTOINCREMENT PRIMARY KEY,

  -- Source Configuration (6 columns)
  stage_name VARCHAR(200) NOT NULL,                    -- External stage name
  stage_path VARCHAR(500),                             -- Subdirectory within stage (optional)
  source_file_pattern VARCHAR(500) NOT NULL,           -- File pattern (e.g., orders_*.csv)
  file_format VARCHAR(20) NOT NULL,                    -- CSV, JSON, or PARQUET
  file_format_options VARIANT,                         -- JSON with format-specific options

  -- Target Configuration (4 columns)
  database_name VARCHAR(200) NOT NULL,                 -- Target database
  raw_schema VARCHAR(200) NOT NULL,                    -- RAW zone schema
  refined_schema VARCHAR(200) NOT NULL,                -- Refined zone schema
  target_table_name VARCHAR(200) NOT NULL,             -- Base table name (no raw_/refined_ prefix)

  -- Load Behavior (6 columns)
  load_mode VARCHAR(20) NOT NULL,                      -- FULL or INCREMENTAL
  unique_key_columns VARCHAR(500),                     -- Comma-delimited for INCREMENTAL
  collision_handling_strategy VARCHAR(20) DEFAULT 'LAST_WRITE_WINS',  -- Or FIRST_WRITE_WINS
  allow_schema_evolution BOOLEAN DEFAULT TRUE,         -- Auto-add new columns?
  enable_delete_detection BOOLEAN DEFAULT FALSE,       -- Mark missing records as not current?
  load_once BOOLEAN DEFAULT FALSE,                     -- Load only once?

  -- State Tracking (3 columns)
  last_loaded_ts TIMESTAMP_NTZ,                        -- Last successful load timestamp
  etag_checksum VARCHAR(64),                           -- Last successful file ETag
  force_reload BOOLEAN DEFAULT FALSE,                  -- Override idempotency?

  -- Orchestration (5 columns)
  is_active BOOLEAN DEFAULT TRUE,                      -- Process this mapping?
  priority_order NUMBER DEFAULT 100,                   -- Processing order (ASC)
  dependency_tags VARCHAR(500),                        -- For future dependency management
  group_tags VARCHAR(500),                             -- Filter by group (e.g., 'daily', 'hourly')

  -- Audit Metadata (2 columns)
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
  updated_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);
```

**Indexes and Constraints:**
```sql
-- Composite uniqueness (enforced by validation macro, not database constraint)
-- Unique: (stage_name, stage_path, source_file_pattern, target_table_name, raw_schema, refined_schema)
--         among active mappings only

-- Recommended indexes for query performance
CREATE INDEX idx_file_load_control_active ON config.file_load_control (is_active, priority_order, mapping_id);
CREATE INDEX idx_file_load_control_group ON config.file_load_control (group_tags, is_active);
```

**Column Constraints:**
- `load_mode`: Must be 'FULL' or 'INCREMENTAL' (validated by validate_control_table)
- `file_format`: Must be 'CSV', 'JSON', or 'PARQUET' (validated)
- `collision_handling_strategy`: Must be 'LAST_WRITE_WINS' or 'FIRST_WRITE_WINS' (validated)
- `unique_key_columns`: Required for INCREMENTAL mode (validated)

**Sample Queries:**

```sql
-- Get all active mappings for processing
SELECT
  mapping_id, stage_name, stage_path, source_file_pattern,
  target_table_name, load_mode, unique_key_columns,
  collision_handling_strategy, allow_schema_evolution, enable_delete_detection
FROM config.file_load_control
WHERE is_active = TRUE
ORDER BY priority_order ASC, mapping_id ASC;

-- Filter by group tag
SELECT * FROM config.file_load_control
WHERE is_active = TRUE
  AND (group_tags LIKE '%daily%' OR group_tags IS NULL)
ORDER BY priority_order ASC;

-- Find mappings needing reload
SELECT mapping_id, target_table_name, last_loaded_ts
FROM config.file_load_control
WHERE is_active = TRUE
  AND (last_loaded_ts IS NULL OR force_reload = TRUE);
```

### 2. Audit Log: config.dbt_audit_log

**Purpose:** Track every load operation with detailed metrics and error information

**Schema (25+ columns):**

```sql
CREATE TABLE config.dbt_audit_log (
  -- Primary Key
  audit_id NUMBER AUTOINCREMENT PRIMARY KEY,

  -- Run Context (3 columns)
  run_id VARCHAR(200) NOT NULL,                        -- Unique run identifier
  mapping_id NUMBER,                                   -- FK to file_load_control
  zone VARCHAR(10),                                    -- RAW or Refined (for future per-zone tracking)

  -- File Metadata (6 columns)
  source_file_pattern VARCHAR(500),                    -- Pattern from control table
  file_path VARCHAR(1000),                             -- Actual file path processed
  etag_checksum VARCHAR(64),                           -- MD5(file_path|size|last_modified)
  file_size_bytes NUMBER,                              -- File size
  file_last_modified TIMESTAMP_NTZ,                    -- File modification timestamp

  -- Target Metadata (2 columns)
  target_table_name VARCHAR(200),                      -- Destination table
  load_mode VARCHAR(20),                               -- FULL or INCREMENTAL

  -- Execution Metrics (4 columns)
  execution_start_ts TIMESTAMP_NTZ,                    -- When load started
  execution_end_ts TIMESTAMP_NTZ,                      -- When load completed
  execution_duration_seconds NUMBER,                   -- DATEDIFF(SECOND, start, end)

  -- Status and Errors (5 columns)
  status VARCHAR(20),                                  -- IN_PROGRESS, SUCCESS, FAILED, SKIPPED
  error_type VARCHAR(50),                              -- CONFIG, VALIDATION, RUNTIME, DATA
  error_message VARCHAR(5000),                         -- Detailed error text
  skip_reason VARCHAR(100),                            -- ALREADY_LOADED, LOAD_ONCE_COMPLETED, FILE_NOT_FOUND
  idempotency_decision VARCHAR(50),                    -- FORCE_RELOAD, SKIP_LOAD_ONCE, SKIP_DUPLICATE, NEW_LOAD

  -- Data Metrics (4 columns)
  rows_read NUMBER,                                    -- From RAW COPY INTO
  rows_inserted NUMBER,                                -- From Refined MERGE
  rows_updated NUMBER,                                 -- From Refined MERGE
  rows_deleted NUMBER,                                 -- From delete detection

  -- Audit Metadata (1 column)
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);
```

**Indexes and Performance:**
```sql
-- Recommended clustering key for audit log
ALTER TABLE config.dbt_audit_log
CLUSTER BY (run_id, created_ts);

-- Additional indexes for common query patterns
CREATE INDEX idx_audit_log_run ON config.dbt_audit_log (run_id, status);
CREATE INDEX idx_audit_log_file ON config.dbt_audit_log (file_path, etag_checksum, status);
CREATE INDEX idx_audit_log_mapping ON config.dbt_audit_log (mapping_id, created_ts);
```

**Status Values:**
- `IN_PROGRESS`: Load started but not completed
- `SUCCESS`: Load completed successfully
- `FAILED`: Load failed with error
- `SKIPPED`: Load skipped due to idempotency or missing file

**Error Type Values:**
- `CONFIG`: Control table misconfiguration
- `VALIDATION`: Schema or data validation failure
- `RUNTIME`: Infrastructure or connection issue
- `DATA`: Source data quality problem

**Sample Queries:**

```sql
-- Failed loads in specific run
SELECT
  file_path, target_table_name, error_type, error_message,
  execution_start_ts, execution_duration_seconds
FROM config.dbt_audit_log
WHERE run_id = 'load_files_prod_20250121_143022'
  AND status = 'FAILED'
ORDER BY execution_start_ts;

-- Idempotency decision breakdown
SELECT
  idempotency_decision,
  COUNT(*) AS file_count,
  SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS success_count
FROM config.dbt_audit_log
WHERE run_id = 'load_files_prod_20250121_143022'
GROUP BY idempotency_decision;

-- Check if file already loaded (used by check_idempotency)
SELECT COUNT(*) AS success_count
FROM config.dbt_audit_log
WHERE file_path = 'sales/orders_2025_01_21.csv'
  AND etag_checksum = 'abc123...'
  AND status = 'SUCCESS';

-- Performance metrics by mapping
SELECT
  mapping_id,
  target_table_name,
  COUNT(*) AS total_loads,
  AVG(execution_duration_seconds) AS avg_duration_sec,
  SUM(rows_read) AS total_rows_read,
  SUM(rows_inserted) AS total_rows_inserted
FROM config.dbt_audit_log
WHERE status = 'SUCCESS'
  AND created_ts >= DATEADD(DAY, -7, CURRENT_TIMESTAMP())
GROUP BY mapping_id, target_table_name;
```

### 3. Run Summary: config.dbt_run_summary

**Purpose:** Aggregated metrics for each run execution

**Schema (13 columns):**

```sql
CREATE TABLE config.dbt_run_summary (
  -- Primary Key
  summary_id NUMBER AUTOINCREMENT PRIMARY KEY,

  -- Run Context (1 column)
  run_id VARCHAR(200) NOT NULL,                        -- Unique run identifier

  -- Execution Timing (3 columns)
  run_start_ts TIMESTAMP_NTZ,                          -- MIN(execution_start_ts)
  run_end_ts TIMESTAMP_NTZ,                            -- MAX(execution_end_ts)
  execution_duration_seconds NUMBER,                   -- DATEDIFF(SECOND, start, end)

  -- Status Counts (4 columns)
  total_mappings NUMBER,                               -- COUNT(DISTINCT mapping_id)
  success_count NUMBER,                                -- COUNT WHERE status = 'SUCCESS'
  failed_count NUMBER,                                 -- COUNT WHERE status = 'FAILED'
  skipped_count NUMBER,                                -- COUNT WHERE status = 'SKIPPED'

  -- Data Metrics (4 columns)
  total_rows_read NUMBER,                              -- SUM(rows_read)
  total_rows_inserted NUMBER,                          -- SUM(rows_inserted)
  total_rows_updated NUMBER,                           -- SUM(rows_updated)
  total_rows_deleted NUMBER,                           -- SUM(rows_deleted)

  -- Audit Metadata (1 column)
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);
```

**Indexes:**
```sql
CREATE INDEX idx_run_summary_run_id ON config.dbt_run_summary (run_id);
CREATE INDEX idx_run_summary_created ON config.dbt_run_summary (created_ts);
```

**Sample Queries:**

```sql
-- Recent run history
SELECT
  run_id,
  run_start_ts,
  execution_duration_seconds,
  total_mappings,
  success_count,
  failed_count,
  skipped_count,
  total_rows_inserted
FROM config.dbt_run_summary
ORDER BY run_start_ts DESC
LIMIT 20;

-- Daily load statistics
SELECT
  DATE(run_start_ts) AS load_date,
  COUNT(*) AS runs_per_day,
  SUM(total_rows_inserted) AS daily_rows_inserted,
  AVG(execution_duration_seconds) AS avg_duration_sec
FROM config.dbt_run_summary
WHERE run_start_ts >= DATEADD(DAY, -30, CURRENT_TIMESTAMP())
GROUP BY DATE(run_start_ts)
ORDER BY load_date DESC;
```

### 4. RAW Zone Tables

**Naming Convention:**
```
<database>.raw.<raw_schema>.raw_<target_table_name>

Example: analytics.raw.sales.raw_orders
```

**Schema Structure:**

```sql
-- Example RAW table (CSV/Parquet)
CREATE TABLE analytics.raw.sales.raw_orders (
  -- Data columns (inferred from file via INFER_SCHEMA)
  customer_id INTEGER,
  order_date DATE,
  amount DECIMAL(10,2),
  product_name VARCHAR(200),

  -- Metadata columns (added by load_to_raw macro)
  _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),  -- When loaded
  _source_file VARCHAR(1000),                          -- Source file path
  _dbt_run_id VARCHAR(200),                            -- Run identifier
  _row_hash VARCHAR(64)                                -- MD5 hash for change detection
);

-- Example RAW table (JSON)
CREATE TABLE analytics.raw.events.raw_clickstream (
  -- JSON data column
  json_data VARIANT,                                   -- Full JSON object

  -- Metadata columns
  _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
  _source_file VARCHAR(1000),
  _dbt_run_id VARCHAR(200),
  _row_hash VARCHAR(64)                                -- MD5(TO_VARCHAR(json_data))
);
```

**Key Characteristics:**
- Schema inferred from source files (INFER_SCHEMA or VARIANT)
- Metadata columns prefixed with underscore
- All data columns from source preserved
- No deduplication (stores all records from COPY INTO)

**Recommended Optimizations:**

```sql
-- Clustering key on _load_ts for time-based queries
ALTER TABLE analytics.raw.sales.raw_orders
CLUSTER BY (_load_ts);

-- Automatic clustering for large tables
ALTER TABLE analytics.raw.sales.raw_orders
SET AUTOMATIC_CLUSTERING = TRUE;
```

### 5. Refined Zone Tables

**Naming Convention:**
```
<database>.refined.<refined_schema>.refined_<target_table_name>

Example: analytics.refined.sales.refined_orders
```

**Schema Structure:**

```sql
CREATE TABLE analytics.refined.sales.refined_orders (
  -- Data columns (same as RAW table, excluding RAW metadata)
  customer_id INTEGER,
  order_date DATE,
  amount DECIMAL(10,2),
  product_name VARCHAR(200),

  -- RAW metadata columns (inherited from RAW table)
  _load_ts TIMESTAMP_NTZ,
  _source_file VARCHAR(1000),
  _dbt_run_id VARCHAR(200),
  _row_hash VARCHAR(64),

  -- Refined metadata columns (added by load_to_refined macro)
  _insert_ts TIMESTAMP_NTZ,                            -- When record first inserted
  _update_ts TIMESTAMP_NTZ,                            -- When record last updated
  _record_hash VARCHAR(64),                            -- Hash of current record state
  _source_raw_table VARCHAR(200),                      -- Source RAW table name
  _is_current BOOLEAN DEFAULT TRUE,                    -- For delete detection
  _load_batch_id VARCHAR(200)                          -- Run identifier for this batch
);
```

**Key Characteristics:**
- Deduplicated based on unique_key_columns (INCREMENTAL mode)
- Change tracking via _insert_ts, _update_ts, _record_hash
- Delete detection via _is_current flag
- Business-ready data with all metadata

**Recommended Optimizations:**

```sql
-- Clustering key on unique key columns for MERGE performance
ALTER TABLE analytics.refined.sales.refined_orders
CLUSTER BY (customer_id, order_date);

-- Additional clustering on _is_current for delete detection queries
ALTER TABLE analytics.refined.sales.refined_orders
CLUSTER BY (_is_current, customer_id);
```

## Query Patterns

### 1. COPY INTO (RAW Zone Loading)

**Pattern: Schema Inference for CSV/Parquet**

```sql
-- Step 1: Create table with inferred schema
CREATE TABLE analytics.raw.sales.raw_orders
USING TEMPLATE (
  SELECT *
  FROM @config.adls_stage/sales/orders_2025_01_21.csv
  FILE_FORMAT => 'config.ff_csv'
);

-- Step 2: Add metadata columns
ALTER TABLE analytics.raw.sales.raw_orders
ADD COLUMN "_load_ts" TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
ADD COLUMN "_source_file" VARCHAR(1000),
ADD COLUMN "_dbt_run_id" VARCHAR(200),
ADD COLUMN "_row_hash" VARCHAR(64);

-- Step 3: COPY INTO with metadata
COPY INTO analytics.raw.sales.raw_orders (
  customer_id, order_date, amount, product_name,
  "_load_ts", "_source_file", "_dbt_run_id", "_row_hash"
)
FROM (
  SELECT
    $1 AS customer_id,
    $2 AS order_date,
    $3 AS amount,
    $4 AS product_name,
    CURRENT_TIMESTAMP() AS "_load_ts",
    'sales/orders_2025_01_21.csv' AS "_source_file",
    'load_files_prod_20250121_143022' AS "_dbt_run_id",
    MD5(TO_JSON(OBJECT_CONSTRUCT(
      'customer_id', $1,
      'order_date', $2,
      'amount', $3,
      'product_name', $4
    ))) AS "_row_hash"
  FROM @config.adls_stage/sales/orders_2025_01_21.csv
)
FILE_FORMAT = 'config.ff_csv'
ON_ERROR = ABORT_STATEMENT;
```

**Pattern: VARIANT for JSON**

```sql
-- Step 1: Create table with VARIANT column
CREATE TABLE analytics.raw.events.raw_clickstream (
  json_data VARIANT,
  _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
  _source_file VARCHAR(1000),
  _dbt_run_id VARCHAR(200),
  _row_hash VARCHAR(64)
);

-- Step 2: COPY INTO with metadata
COPY INTO analytics.raw.events.raw_clickstream (
  json_data, _load_ts, _source_file, _dbt_run_id, _row_hash
)
FROM (
  SELECT
    $1 AS json_data,
    CURRENT_TIMESTAMP() AS _load_ts,
    'events/clickstream_2025_01_21.json' AS _source_file,
    'load_files_prod_20250121_143022' AS _dbt_run_id,
    MD5(TO_VARCHAR($1)) AS _row_hash
  FROM @config.adls_stage/events/clickstream_2025_01_21.json
)
FILE_FORMAT = 'config.ff_json'
ON_ERROR = ABORT_STATEMENT;
```

### 2. Deduplication (RAW Batch Processing)

**Pattern: LAST_WRITE_WINS**

```sql
-- Deduplicate RAW batch using window function
WITH ranked AS (
  SELECT *,
    ROW_NUMBER() OVER (
      PARTITION BY customer_id, order_date  -- unique_key_columns
      ORDER BY _load_ts DESC                -- Latest wins
    ) AS rn
  FROM analytics.raw.sales.raw_orders
  WHERE _dbt_run_id = 'load_files_prod_20250121_143022'
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn = 1;
```

**Pattern: FIRST_WRITE_WINS**

```sql
WITH ranked AS (
  SELECT *,
    ROW_NUMBER() OVER (
      PARTITION BY sensor_id, reading_timestamp
      ORDER BY _load_ts ASC                 -- Earliest wins
    ) AS rn
  FROM analytics.raw.iot.raw_sensor_data
  WHERE _dbt_run_id = 'load_files_prod_20250121_143022'
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn = 1;
```

### 3. MERGE (Refined Zone INCREMENTAL Loading)

**Pattern: INCREMENTAL with Change Detection**

```sql
MERGE INTO analytics.refined.sales.refined_orders AS tgt
USING (
  -- Deduplicated RAW batch (see deduplication pattern above)
  WITH ranked AS (...)
  SELECT * EXCLUDE (rn) FROM ranked WHERE rn = 1
) AS src
ON tgt.customer_id = src.customer_id
   AND tgt.order_date = src.order_date
WHEN MATCHED AND src._row_hash != tgt._record_hash THEN
  UPDATE SET
    tgt.amount = src.amount,
    tgt.product_name = src.product_name,
    tgt._update_ts = CURRENT_TIMESTAMP(),
    tgt._record_hash = src._row_hash,
    tgt._load_batch_id = 'load_files_prod_20250121_143022'
WHEN NOT MATCHED THEN
  INSERT (
    customer_id, order_date, amount, product_name,
    _load_ts, _source_file, _dbt_run_id, _row_hash,
    _insert_ts, _update_ts, _record_hash, _source_raw_table, _is_current, _load_batch_id
  )
  VALUES (
    src.customer_id, src.order_date, src.amount, src.product_name,
    src._load_ts, src._source_file, src._dbt_run_id, src._row_hash,
    CURRENT_TIMESTAMP(), NULL, src._row_hash, 'analytics.raw.sales.raw_orders', TRUE, 'load_files_prod_20250121_143022'
  );
```

**MERGE Statistics:**
```sql
-- Get MERGE statistics from last query
SELECT
  number_of_rows_inserted,
  number_of_rows_updated
FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));
```

### 4. Delete Detection

**Pattern: Soft Delete for Missing Records**

```sql
-- After MERGE, mark missing records as not current
UPDATE analytics.refined.sales.refined_orders AS tgt
SET
  _is_current = FALSE,
  _update_ts = CURRENT_TIMESTAMP()
WHERE tgt._is_current = TRUE
  AND NOT EXISTS (
    SELECT 1
    FROM (
      -- Deduplicated RAW batch
      WITH ranked AS (...)
      SELECT * EXCLUDE (rn) FROM ranked WHERE rn = 1
    ) AS src
    WHERE tgt.customer_id = src.customer_id
      AND tgt.order_date = src.order_date
  );

-- Get delete count
SELECT COALESCE(number_of_rows_updated, 0) AS deleted_count
FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));
```

## Schema Evolution Detection

**Pattern: INFER_SCHEMA Comparison**

```sql
-- Step 1: Get current table columns
SELECT UPPER(column_name) AS column_name, UPPER(data_type) AS data_type
FROM analytics.information_schema.columns
WHERE table_schema = 'RAW'
  AND table_name = 'RAW_ORDERS'
ORDER BY ordinal_position;

-- Step 2: Infer file schema
SELECT UPPER(column_name) AS column_name, UPPER(data_type) AS data_type
FROM TABLE(INFER_SCHEMA(
  LOCATION => '@config.adls_stage/sales/orders_2025_01_21.csv',
  FILE_FORMAT => 'config.ff_csv',
  FILES => 'sales/orders_2025_01_21.csv'
));

-- Step 3: Detect new columns (in file, not in table)
-- Step 4: Detect type changes (column exists but type differs)
-- Step 5: Apply changes if allow_schema_evolution = TRUE

-- Add new column
ALTER TABLE analytics.raw.sales.raw_orders
ADD COLUMN IF NOT EXISTS "DISCOUNT_AMOUNT" DECIMAL(10,2);
```

## Performance Recommendations

### 1. Clustering Keys

**Audit Log:**
```sql
ALTER TABLE config.dbt_audit_log
CLUSTER BY (run_id, created_ts);
```

**RAW Tables:**
```sql
ALTER TABLE analytics.raw.sales.raw_orders
CLUSTER BY (_load_ts);  -- For time-based queries
```

**Refined Tables:**
```sql
-- Option 1: Cluster by unique key (best for MERGE performance)
ALTER TABLE analytics.refined.sales.refined_orders
CLUSTER BY (customer_id, order_date);

-- Option 2: Cluster by _is_current (best for delete detection queries)
ALTER TABLE analytics.refined.sales.refined_orders
CLUSTER BY (_is_current, customer_id);
```

### 2. Query Optimization

**No N+1 Query Patterns:**
- Single MERGE per mapping (no loop over records)
- Batch file processing (no loop over files per file)
- Window functions for deduplication (no subqueries per row)

**Efficient File Listing:**
```sql
-- Use metadata columns to filter files
SELECT
  metadata$filename AS file_name,
  metadata$file_size AS file_size,
  metadata$file_last_modified AS file_last_modified
FROM @config.adls_stage
WHERE metadata$filename LIKE 'sales/orders_%.csv'
LIMIT 1000;  -- Use max_files parameter to cap results
```

### 3. Warehouse Sizing

**Recommendations by Load Volume:**
| Daily Data Volume | Warehouse Size | Concurrency |
|-------------------|----------------|-------------|
| < 1 GB | X-Small | 1-2 runs |
| 1-10 GB | Small | 2-4 runs |
| 10-100 GB | Medium | 4-8 runs |
| > 100 GB | Large+ | 8+ runs |

**Statement Timeout:**
```bash
# For long-running loads
dbt run-operation load_files --args '{statement_timeout: 3600}'
```

## For AI Agents

### DO:
- ✅ **Use clustering keys** on audit log and Refined tables
- ✅ **Leverage RESULT_SCAN** to get COPY/MERGE statistics
- ✅ **Use EXCLUDE syntax** for window function results (Snowflake 6.0+)
- ✅ **Query audit log** before processing (idempotency check)
- ✅ **Create indexes** on control table for query performance

### DON'T:
- ❌ **Create N+1 query patterns** (batch operations only)
- ❌ **Scan entire audit log** (always filter by run_id or file_path)
- ❌ **Skip CLUSTER BY** on large tables (impacts MERGE performance)
- ❌ **Use SELECT * ** in production (explicit column lists only)
- ❌ **Physically delete** audit log entries (soft delete via filters)

## Cross-References
- **Architecture:** [ARCHITECTURE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/ARCHITECTURE.md)
- **Business Rules:** [DOMAIN_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/DOMAIN_CONTEXT.md)
- **Testing:** [TESTING_GUIDE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/TESTING_GUIDE.md)
