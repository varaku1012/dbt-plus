# Database Quick Reference - dbt-plus

## Schema Quality Score: 8.5/10

**Status**: PRODUCTION-READY ✓

---

## Table Reference

### Control Tables (Config Schema)

```
config.file_load_control      -- Metadata-driven mappings (30+ columns)
config.dbt_audit_log          -- File-level audit trail (25+ columns)
config.dbt_run_summary        -- Run-level aggregates (13 columns)
```

### Data Zone Tables

```
<db>.raw.<schema>.raw_<table>           -- Landing zone with metadata
<db>.refined.<schema>.refined_<table>   -- Curated zone with SCD Type 1
```

---

## Key Indexes (Critical for Performance)

### Control Table
```sql
idx_active_priority (is_active, priority_order, mapping_id)  -- Load orchestration
idx_group_tags (group_tags)                                   -- Filtered execution
```

### Audit Log
```sql
idx_audit_idempotency (file_path, etag_checksum)  -- CRITICAL: Idempotency checks
idx_audit_run_id (run_id)                          -- Run-level queries
idx_audit_status (status)                          -- Status filtering
idx_audit_start_ts (execution_start_ts)            -- Time-based queries
```

---

## Top 3 Performance Recommendations

### 1. Add Clustering Key (HIGH PRIORITY)
```sql
ALTER TABLE config.dbt_audit_log
CLUSTER BY (run_id, execution_start_ts);
```
**Impact**: 50-80% reduction in query costs

### 2. Monitor Delete Detection
- Runs on large tables (>100M rows) can be slow
- Schedule during off-peak hours
- Add clustering keys to Refined tables

### 3. Enable Result Caching
- Snowflake auto-caches for 24 hours
- Dashboard queries get free performance boost

---

## Essential Query Patterns

### Idempotency Check (Before Loading)
```sql
SELECT COUNT(*) 
FROM config.dbt_audit_log
WHERE file_path = '<path>'
  AND etag_checksum = '<etag>'
  AND status = 'SUCCESS'
-- Returns 0 if file not loaded, >0 if already loaded
```

### COPY INTO (RAW Loading)
```sql
COPY INTO <db>.raw.<schema>.raw_<table> (...)
FROM (
  SELECT 
    $1, $2, ...,
    CURRENT_TIMESTAMP() AS "_load_ts",
    '<file_path>' AS "_source_file",
    '<run_id>' AS "_dbt_run_id",
    MD5(TO_JSON(OBJECT_CONSTRUCT(...))) AS "_row_hash"
  FROM @<stage>/<file>
)
FILE_FORMAT = '<format>'
ON_ERROR = ABORT_STATEMENT
```

### MERGE (Refined Synchronization)
```sql
MERGE INTO <refined_table> AS tgt
USING (
  -- Deduplicated RAW batch
  WITH ranked AS (
    SELECT *, 
      ROW_NUMBER() OVER (
        PARTITION BY <unique_keys>
        ORDER BY "_load_ts" DESC
      ) AS rn
    FROM <raw_table>
    WHERE "_dbt_run_id" = '<run_id>'
  )
  SELECT * EXCLUDE (rn) FROM ranked WHERE rn = 1
) AS src
ON <merge_keys>
WHEN MATCHED AND src."_row_hash" != tgt."_record_hash" THEN UPDATE ...
WHEN NOT MATCHED THEN INSERT ...
```

---

## Metadata Columns Reference

### RAW Zone
```
_load_ts        -- TIMESTAMP_NTZ  -- Load timestamp
_source_file    -- VARCHAR(1000)  -- File path
_dbt_run_id     -- VARCHAR(200)   -- Run identifier
_row_hash       -- VARCHAR(64)    -- MD5 hash for change detection
```

### Refined Zone (Additional)
```
_insert_ts      -- TIMESTAMP_NTZ  -- First insertion
_update_ts      -- TIMESTAMP_NTZ  -- Last update
_record_hash    -- VARCHAR(64)    -- Current hash
_source_raw_table   -- VARCHAR(200)   -- Source reference
_is_current     -- BOOLEAN        -- Delete detection flag
_load_batch_id  -- VARCHAR(200)   -- Batch identifier
```

---

## AI Agent Guidelines (Critical DO/DON'T)

### DO ✓
- Use transactions for multi-step operations
- Use parameterized queries (prevent SQL injection)
- Filter on indexed columns (file_path, etag_checksum, run_id)
- Use bulk operations (executemany)
- Validate schema before loading

### DON'T ✗
- Query in loops (N+1 anti-pattern)
- Bypass schema validation
- Skip error classification
- Ignore idempotency checks
- Hard-code database/schema names

---

## Schema Evolution Rules

### Allowed (Automatic)
- Add new columns (when allow_schema_evolution = TRUE)

### Allowed (Manual)
- Add new tables
- Add new mappings

### NOT ALLOWED (Fail Fast)
- Change column types → CREATE NEW TABLE
- Drop columns → N/A (additive only)
- Rename columns → TREAT AS BREAKING

---

## Common Monitoring Queries

### Slowest Loads
```sql
SELECT file_path, execution_duration_seconds, rows_read
FROM config.dbt_audit_log
WHERE status = 'SUCCESS' AND execution_start_ts >= DATEADD('day', -7, CURRENT_TIMESTAMP())
ORDER BY execution_duration_seconds DESC
LIMIT 10;
```

### Idempotency Hit Rate
```sql
SELECT idempotency_decision, COUNT(*), 
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct
FROM config.dbt_audit_log
WHERE execution_start_ts >= DATEADD('day', -7, CURRENT_TIMESTAMP())
GROUP BY idempotency_decision;
```

### Failed Loads by Error Type
```sql
SELECT error_type, COUNT(*) AS failures
FROM config.dbt_audit_log
WHERE status = 'FAILED' AND execution_start_ts >= DATEADD('day', -7, CURRENT_TIMESTAMP())
GROUP BY error_type
ORDER BY failures DESC;
```

---

## File Locations

| Document | Path |
|----------|------|
| Full Analysis (1,365 lines) | `.agents/DATABASE_CONTEXT.md` |
| Summary (300 lines) | `.agents/DATABASE_ANALYSIS_SUMMARY.md` |
| Quick Reference | `.agents/DATABASE_QUICK_REFERENCE.md` |

| Component | Path |
|-----------|------|
| Control Table DDL | `setup/06_create_control_table.sql` |
| Audit Log DDL | `setup/07_create_audit_log.sql` |
| Run Summary DDL | `setup/08_create_run_summary.sql` |
| Load to RAW | `macros/load_to_raw.sql` |
| Load to Refined | `macros/load_to_refined.sql` |
| Deduplication | `macros/deduplicate_raw.sql` |

---

## Quick Diagnostics

### Check Index Usage
```sql
SHOW INDEXES IN TABLE config.dbt_audit_log;
```

### Check Clustering
```sql
SELECT SYSTEM$CLUSTERING_INFORMATION('config.dbt_audit_log');
```

### Check Table Size
```sql
SELECT table_name, row_count, bytes
FROM INFORMATION_SCHEMA.TABLES
WHERE table_schema = 'CONFIG'
ORDER BY bytes DESC;
```

---

**For Detailed Information**: See DATABASE_CONTEXT.md (40KB, 1,365 lines)
