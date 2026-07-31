# dbt-plus Domain Context: Business Rules Catalog

## Overview

This document catalogs all business rules, decision logic, and domain semantics embedded in the dbt-plus data ingestion framework. These rules govern how data flows from ADLS to Snowflake with strong guarantees around idempotency, data quality, and auditability.

## Load Mode Semantics

### FULL Mode (Complete Replacement)

**Business Rule:** FULL mode replaces the entire Refined table with the current RAW batch.

**Detailed Behavior:**
```sql
-- Step 1: Remove all existing data
TRUNCATE TABLE refined.sales.refined_orders;

-- Step 2: Insert current RAW batch
INSERT INTO refined.sales.refined_orders (...)
SELECT
  <data_columns>,
  CURRENT_TIMESTAMP() AS _insert_ts,
  NULL AS _update_ts,
  _row_hash AS _record_hash,
  '<raw_table_name>' AS _source_raw_table,
  TRUE AS _is_current,
  '<run_id>' AS _load_batch_id
FROM raw.sales.raw_orders
WHERE _dbt_run_id = '<run_id>';
```

**Use Cases:**
- **Snapshot Data:** Complete state at point in time (e.g., current stock levels)
- **Reference Data:** Small, slowly changing tables (e.g., country codes)
- **Daily Extracts:** Full export from source system

**Constraints:**
- No unique_key_columns required (ignored if provided)
- enable_delete_detection ignored (TRUNCATE removes all records anyway)
- collision_handling_strategy ignored (no deduplication in FULL mode)

**Idempotency:**
- Same file loaded twice → Same result (TRUNCATE + INSERT is deterministic)
- File modification → New version loaded (detected by ETag change)

**Example Control Table Entry:**
```csv
load_mode: FULL
unique_key_columns: NULL
enable_delete_detection: FALSE
```

### INCREMENTAL Mode (Merge/Upsert)

**Business Rule:** INCREMENTAL mode merges RAW batch into Refined table based on unique_key_columns with change detection.

**Detailed Behavior:**
```sql
-- Step 1: Deduplicate RAW batch
WITH deduped AS (
  SELECT *, ROW_NUMBER() OVER (
    PARTITION BY customer_id, order_date
    ORDER BY _load_ts DESC  -- LAST_WRITE_WINS
  ) AS rn
  FROM raw.sales.raw_orders
  WHERE _dbt_run_id = '<run_id>'
)
-- Step 2: MERGE into Refined
MERGE INTO refined.sales.refined_orders AS tgt
USING (SELECT * EXCLUDE (rn) FROM deduped WHERE rn = 1) AS src
ON tgt.customer_id = src.customer_id
   AND tgt.order_date = src.order_date
WHEN MATCHED AND src._row_hash != tgt._record_hash THEN
  UPDATE SET
    <all_data_columns> = src.<columns>,
    _update_ts = CURRENT_TIMESTAMP(),
    _record_hash = src._row_hash,
    _load_batch_id = '<run_id>'
WHEN NOT MATCHED THEN
  INSERT (...) VALUES (src.<columns>, CURRENT_TIMESTAMP(), ...)
```

**Use Cases:**
- **Transactional Data:** Order-by-order, event-by-event updates
- **Change Data Capture:** Only modified records sent from source
- **Large Tables:** Where full replacement is inefficient

**Constraints:**
- unique_key_columns MUST be specified (validation enforced)
- Columns in unique_key_columns MUST exist in source file
- Multi-column keys supported (comma-delimited)

**Idempotency:**
- Same file loaded twice → No duplicates (MERGE uses unique key)
- File with same data but different timestamp → UPDATE if hash differs
- Deleted records → Handled by enable_delete_detection flag

**Example Control Table Entry:**
```csv
load_mode: INCREMENTAL
unique_key_columns: customer_id,order_date
collision_handling_strategy: LAST_WRITE_WINS
enable_delete_detection: TRUE
```

## Idempotency Rules (4-Level Decision Cascade)

### Rule Hierarchy

**Priority 1 (Highest): force_reload Flag**
```
IF control_table.force_reload == TRUE OR run_args.force_reload == TRUE
THEN decision = 'FORCE_RELOAD'
     → Load file regardless of audit log state
```

**Use Cases:**
- Manual data fixes (reload corrected file)
- Backfilling historical data
- Testing and debugging

**Priority 2: load_once Flag**
```
ELSE IF control_table.load_once == TRUE
        AND control_table.last_loaded_ts IS NOT NULL
THEN decision = 'SKIP_LOAD_ONCE'
     → Skip file (mapping marked as one-time load)
```

**Use Cases:**
- Initial data seeding
- Historical backfills
- One-time migration loads

**Priority 3: Audit Log Check (ETag-Based)**
```
ELSE IF EXISTS (
  SELECT 1 FROM config.dbt_audit_log
  WHERE file_path = '<file_path>'
    AND etag_checksum = '<etag_checksum>'
    AND status = 'SUCCESS'
)
THEN decision = 'SKIP_DUPLICATE'
     → Skip file (already successfully loaded)
```

**ETag Formula:**
```python
etag_string = file_path + '|' + file_size + '|' + file_last_modified
etag_checksum = MD5(etag_string)
```

**Key Insight:** ETag changes if file is modified, triggering NEW_LOAD

**Priority 4 (Default): NEW_LOAD**
```
ELSE decision = 'NEW_LOAD'
     → Proceed with load
```

**Use Cases:**
- First time loading file
- File modified since last load (ETag changed)
- Previous load attempt failed (no SUCCESS entry)

### Decision Examples

| Scenario | force_reload | load_once | last_loaded_ts | Audit Log | Decision | Rationale |
|----------|--------------|-----------|----------------|-----------|----------|-----------|
| First load | FALSE | FALSE | NULL | No entry | NEW_LOAD | Default case |
| Retry after failure | FALSE | FALSE | NULL | FAILED entry | NEW_LOAD | Only SUCCESS blocks |
| Duplicate load | FALSE | FALSE | NULL | SUCCESS entry | SKIP_DUPLICATE | Already loaded |
| Manual override | TRUE | FALSE | NULL | SUCCESS entry | FORCE_RELOAD | force_reload highest priority |
| One-time seed | FALSE | TRUE | 2025-01-15 | SUCCESS entry | SKIP_LOAD_ONCE | load_once checked before audit log |
| File modified | FALSE | FALSE | NULL | SUCCESS (old ETag) | NEW_LOAD | New ETag detected |

## Schema Evolution Rules

### Allowed Changes (Additive Only)

**Business Rule:** Schema evolution supports adding new columns but prohibits modifications or deletions.

**Allowed Operations:**
```sql
-- ✅ Add new column
ALTER TABLE raw.sales.raw_orders
ADD COLUMN discount_amount DECIMAL(10,2);

-- Behavior:
-- - Existing records: discount_amount = NULL
-- - New loads: discount_amount populated from file
```

**Detection Logic:**
```sql
-- 1. Infer file schema using Snowflake INFER_SCHEMA
SELECT column_name, data_type
FROM TABLE(INFER_SCHEMA(
  LOCATION => '@stage/path/file.csv',
  FILE_FORMAT => 'config.ff_csv'
));

-- 2. Compare with existing table columns
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'RAW_ORDERS';

-- 3. Identify new columns (in file, not in table)
-- 4. Apply if allow_schema_evolution = TRUE
```

**Control via allow_schema_evolution Flag:**
| Flag Value | New Columns | Behavior |
|------------|-------------|----------|
| TRUE | Detected | Auto-add columns with ALTER TABLE |
| FALSE | Detected | Fail with error: "Schema drift detected..." |
| TRUE/FALSE | None | No action needed |

### Forbidden Changes (Breaking)

**Business Rule:** Type changes and deletions always fail regardless of allow_schema_evolution flag.

**Forbidden Operations:**
```sql
-- ❌ Change column type
ALTER TABLE raw.sales.raw_orders
ALTER COLUMN amount TYPE VARCHAR(50);
-- Error: "Schema drift detected. Column type changes are not allowed"

-- ❌ Drop column
ALTER TABLE raw.sales.raw_orders
DROP COLUMN amount;
-- Error: Column present in table but missing in file
```

**Rationale:**
- **Type Changes:** Risk of data loss or corruption (e.g., VARCHAR → INTEGER)
- **Column Deletions:** Would orphan data in existing records
- **Downstream Impact:** Breaking changes affect dependent queries and models

**Workaround for Breaking Changes:**
Create new mapping with different target_table_name:
```sql
INSERT INTO config.file_load_control (...)
VALUES (
  ...,
  'orders_v2',  -- New table name
  ...
);
```

### Schema Evolution Flow

```
1. File arrives with schema: [col1, col2, col3_new]
2. RAW table schema: [col1, col2]

IF allow_schema_evolution = TRUE:
  3. Detect new column: col3_new
  4. ALTER TABLE raw.sales.raw_orders ADD COLUMN col3_new <TYPE>
  5. COPY INTO with all columns
  6. Replicate to Refined table

IF allow_schema_evolution = FALSE:
  3. Detect schema drift
  4. Fail with error message
  5. No data loaded
```

## Collision Handling Strategies

### LAST_WRITE_WINS (Default)

**Business Rule:** When duplicate unique keys exist in RAW batch, keep the record with the maximum _load_ts (most recent).

**Implementation:**
```sql
WITH ranked AS (
  SELECT *,
    ROW_NUMBER() OVER (
      PARTITION BY customer_id, order_date
      ORDER BY _load_ts DESC  -- Latest timestamp
    ) AS rn
  FROM raw.sales.raw_orders
  WHERE _dbt_run_id = '<run_id>'
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn = 1
```

**Use Cases:**
- **Event Streams:** Latest event for same key wins
- **Slowly Changing Dimensions:** Most recent version is current
- **Append-Only Sources:** Newer records correct older ones

**Example:**
```
Records in RAW batch:
  (customer_id=1, order_date='2025-01-15', amount=100, _load_ts='2025-01-21 10:00:00')
  (customer_id=1, order_date='2025-01-15', amount=150, _load_ts='2025-01-21 10:05:00')

Result: amount=150 (later timestamp wins)
```

### FIRST_WRITE_WINS

**Business Rule:** When duplicate unique keys exist in RAW batch, keep the record with the minimum _load_ts (earliest).

**Implementation:**
```sql
WITH ranked AS (
  SELECT *,
    ROW_NUMBER() OVER (
      PARTITION BY customer_id, order_date
      ORDER BY _load_ts ASC  -- Earliest timestamp
    ) AS rn
  FROM raw.sales.raw_orders
  WHERE _dbt_run_id = '<run_id>'
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn = 1
```

**Use Cases:**
- **Immutable Events:** First occurrence is authoritative
- **Time-Series Data:** Preserve original measurement
- **Historical Data:** Earliest record is canonical

**Example:**
```
Records in RAW batch:
  (sensor_id=5, reading_timestamp='2025-01-21 10:00:00', temp=72, _load_ts='10:01:00')
  (sensor_id=5, reading_timestamp='2025-01-21 10:00:00', temp=73, _load_ts='10:02:00')

Result: temp=72 (earlier timestamp wins)
```

### Strategy Selection Guidelines

| Data Characteristics | Recommended Strategy | Reasoning |
|----------------------|----------------------|-----------|
| CDC with updates | LAST_WRITE_WINS | Latest state is correct |
| Append-only logs | FIRST_WRITE_WINS | Original event immutable |
| User-entered data | LAST_WRITE_WINS | Corrections override originals |
| Sensor readings | FIRST_WRITE_WINS | First measurement is accurate |
| Slowly changing dims | LAST_WRITE_WINS | Current version wins |

## Delete Detection Behavior

### Enable Delete Detection (Optional)

**Business Rule:** When enable_delete_detection = TRUE, records present in Refined but missing from current RAW batch are marked as not current (soft delete).

**Implementation:**
```sql
-- After MERGE, mark missing records
UPDATE refined.sales.refined_orders AS tgt
SET
  _is_current = FALSE,
  _update_ts = CURRENT_TIMESTAMP()
WHERE tgt._is_current = TRUE
  AND NOT EXISTS (
    SELECT 1
    FROM <deduped_raw_batch> AS src
    WHERE tgt.customer_id = src.customer_id
      AND tgt.order_date = src.order_date
  )
```

**Scoping:**
- Only compares within unique_key_columns
- Only affects records where _is_current = TRUE
- Never physically deletes records (soft delete only)

**Use Cases:**
- **Full Snapshots:** Each file contains complete current state
- **Product Catalogs:** Discontinued products removed from source
- **Active Accounts:** Closed accounts no longer appear in source

**Example:**
```
Refined table before load:
  (product_id=1, _is_current=TRUE)
  (product_id=2, _is_current=TRUE)
  (product_id=3, _is_current=TRUE)

RAW batch contains:
  (product_id=1, ...)
  (product_id=2, ...)
  -- product_id=3 missing

After load with enable_delete_detection=TRUE:
  (product_id=1, _is_current=TRUE)
  (product_id=2, _is_current=TRUE)
  (product_id=3, _is_current=FALSE, _update_ts=<current_timestamp>)
```

### Disable Delete Detection (Default)

**Business Rule:** When enable_delete_detection = FALSE, missing records are not modified.

**Behavior:**
- MERGE only handles MATCHED and NOT MATCHED cases
- No UPDATE for missing records
- _is_current remains TRUE for all records

**Use Cases:**
- **Incremental Changes:** Source only sends deltas, not full state
- **Event Streams:** Missing events don't indicate deletion
- **Append-Only:** Records never deleted from source

## Error Classification

### Business Rule: All errors categorized into 4 types for targeted remediation

**Error Types:**

#### 1. CONFIG Errors
**Definition:** Control table misconfiguration

**Examples:**
- INCREMENTAL mode without unique_key_columns
- Invalid file_format value (not CSV, JSON, or PARQUET)
- Invalid collision_handling_strategy (not LAST_WRITE_WINS or FIRST_WRITE_WINS)
- Invalid load_mode (not FULL or INCREMENTAL)
- Composite uniqueness violation (duplicate active mappings)

**Remediation:**
- Update config.file_load_control table
- Run validation: `dbt run-operation load_files --args '{dry_run: true}'`

#### 2. VALIDATION Errors
**Definition:** Schema or data validation failures

**Examples:**
- Schema drift detected and allow_schema_evolution = FALSE
- Breaking schema change (type mismatch)
- Missing required columns in source file
- File format mismatch (CSV marked as JSON)

**Remediation:**
- Enable allow_schema_evolution or manually add columns
- Fix source file format
- Update file_format in control table

#### 3. RUNTIME Errors
**Definition:** Infrastructure or connection issues

**Examples:**
- Snowflake warehouse suspended
- Connection timeout
- External stage not accessible
- Insufficient permissions

**Remediation:**
- Check Snowflake status
- Verify network connectivity
- Grant required permissions
- Increase statement_timeout parameter

#### 4. DATA Errors
**Definition:** Source data quality problems

**Examples:**
- Malformed CSV (unmatched quotes)
- Invalid JSON syntax
- NULL values in NOT NULL columns
- Data type conversion failures
- ON_ERROR = ABORT_STATEMENT triggered

**Remediation:**
- Fix source data
- Adjust file_format_options (e.g., null_if)
- Change ON_ERROR to CONTINUE (not recommended)

## Multi-Column Unique Key Parsing

### Business Rule: unique_key_columns supports comma-delimited column names with AND logic in MERGE

**Input Format:**
```csv
unique_key_columns: "customer_id,order_date,line_item_id"
```

**Parsed Output (MERGE ON clause):**
```sql
tgt.customer_id = src.customer_id
AND tgt.order_date = src.order_date
AND tgt.line_item_id = src.line_item_id
```

**Implementation:**
```python
# Macro: build_merge_condition
keys = unique_key_columns.split(',')  # ['customer_id', 'order_date', 'line_item_id']
conditions = []
for key in keys:
    conditions.append(f'tgt."{key.strip()}" = src."{key.strip()}"')
merge_condition = ' AND '.join(conditions)
```

**Constraints:**
- All columns MUST exist in both source file and target table
- Column names are case-insensitive (Snowflake upper-cases)
- Whitespace around column names is trimmed
- Empty string not allowed (validation enforced for INCREMENTAL)

**Examples:**

| unique_key_columns | Resulting MERGE ON Clause |
|--------------------|---------------------------|
| `customer_id` | `tgt.customer_id = src.customer_id` |
| `customer_id,order_date` | `tgt.customer_id = src.customer_id AND tgt.order_date = src.order_date` |
| `id, effective_date, version` | `tgt.id = src.id AND tgt.effective_date = src.effective_date AND tgt.version = src.version` |

## Run Summary Aggregation

### Business Rule: Every run generates summary record with aggregated metrics

**Data Collected:**
```sql
INSERT INTO config.dbt_run_summary (
  run_id,
  run_start_ts,                     -- MIN(execution_start_ts) from audit log
  run_end_ts,                       -- MAX(execution_end_ts) from audit log
  execution_duration_seconds,       -- DATEDIFF(SECOND, start, end)
  total_mappings,                   -- COUNT(DISTINCT mapping_id)
  success_count,                    -- COUNT(*) WHERE status = 'SUCCESS'
  failed_count,                     -- COUNT(*) WHERE status = 'FAILED'
  skipped_count,                    -- COUNT(*) WHERE status = 'SKIPPED'
  total_rows_read,                  -- SUM(rows_read)
  total_rows_inserted,              -- SUM(rows_inserted)
  total_rows_updated,               -- SUM(rows_updated)
  total_rows_deleted,               -- SUM(rows_deleted)
  created_ts
) SELECT ... FROM config.dbt_audit_log WHERE run_id = '<run_id>';
```

**Use Cases:**
- Run-level monitoring dashboards
- Historical trend analysis
- SLA compliance tracking
- Capacity planning

## For AI Agents

### Critical Rules to Preserve:

1. **Idempotency Cascade Priority:**
   - force_reload > load_once > audit_log > NEW_LOAD
   - Never change this order

2. **Load Mode Semantics:**
   - FULL = TRUNCATE + INSERT (no deduplication)
   - INCREMENTAL = MERGE (requires unique_key_columns)
   - Never mix behaviors

3. **Schema Evolution Constraints:**
   - Additive only (ADD COLUMN)
   - Breaking changes always fail
   - Type changes require new mapping

4. **Collision Handling:**
   - LAST_WRITE_WINS: MAX(_load_ts)
   - FIRST_WRITE_WINS: MIN(_load_ts)
   - Applied during RAW batch deduplication

5. **Delete Detection Scope:**
   - Only when enable_delete_detection = TRUE
   - Only affects _is_current flag (soft delete)
   - Scoped to unique_key_columns

6. **Error Classification:**
   - Always set error_type (CONFIG, VALIDATION, RUNTIME, DATA)
   - Enables targeted remediation
   - Required for error analytics

### DO:
- ✅ Validate control table before processing (validate_control_table macro)
- ✅ Create audit entries for every load attempt (IN_PROGRESS → SUCCESS/FAILED)
- ✅ Respect priority_order in control table (process ASC)
- ✅ Use deterministic naming (raw_<table> and refined_<table>)
- ✅ Generate run summary at end (generate_run_summary macro)

### DON'T:
- ❌ Skip idempotency check (core guarantee of system)
- ❌ Modify ETag formula (breaks historical audit log)
- ❌ Allow breaking schema changes (data loss risk)
- ❌ Delete audit log entries (compliance violation)
- ❌ Change macro signatures (breaks existing control table)

## Cross-References
- **Architecture:** [ARCHITECTURE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/ARCHITECTURE.md)
- **Database Schemas:** [DATABASE_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/DATABASE_CONTEXT.md)
- **Testing:** [TESTING_GUIDE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/TESTING_GUIDE.md)
- **AI Bootstrap:** [AI_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/AI_CONTEXT.md)
