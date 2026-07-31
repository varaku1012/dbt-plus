# dbt-plus: ADLS-to-Snowflake Metadata-Driven Ingestion Framework

## Architectural Overview

**dbt-plus** is a sophisticated metadata-driven ETL framework that orchestrates file ingestion from Azure Data Lake Storage (ADLS) to Snowflake through a three-tier data architecture (External Stage → RAW Zone → Refined Zone). Unlike traditional dbt models (which are declarative), this framework uses **`dbt run-operation` macros** (imperative execution) to provide fine-grained control over data movement, idempotency, error handling, and observability.

**Core Innovation**: Configuration-driven (not code-driven) file loading. A single control table drives all ingestion behavior, enabling data engineers to add new mappings without modifying SQL or dbt models.

---

## File System Structure

```
dbt-plus/
├── macros/                          # 21 SQL macro files (orchestration layer)
│   ├── load_files.sql               # PRIMARY ORCHESTRATION (463 lines)
│   │   └── Main dbt run-operation entry point
│   │       - Generates run_id and timestamps
│   │       - Validates control table
│   │       - Iterates over mappings and files
│   │       - Coordinates RAW and Refined zone loads
│   │
│   ├── load_to_raw.sql              # RAW ZONE LOADER (300 lines)
│   │   └── Handles file → RAW zone data movement
│   │       - Schema inference or VARIANT for JSON
│   │       - COPY INTO with metadata columns
│   │       - Deterministic table naming (raw_<table_name>)
│   │
│   ├── load_to_refined.sql          # REFINED ZONE LOADER (357 lines)
│   │   └── Handles RAW → Refined zone transformation
│   │       - FULL mode: TRUNCATE + INSERT
│   │       - INCREMENTAL mode: MERGE with deduplication
│   │       - Delete detection for soft deletes
│   │
│   ├── deduplicate_raw.sql          # COLLISION HANDLING
│   │   └── ROW_NUMBER() PARTITION BY unique keys
│   │       - LAST_WRITE_WINS vs FIRST_WRITE_WINS
│   │       - Returns CTE with deduplicated batch
│   │
│   ├── check_idempotency.sql        # IDEMPOTENCY GATING
│   │   └── Four-level decision logic
│   │       - FORCE_RELOAD > SKIP_LOAD_ONCE > SKIP_DUPLICATE > NEW_LOAD
│   │       - ETag-based duplicate detection
│   │
│   ├── generate_run_summary.sql     # RUN OBSERVABILITY (166 lines)
│   │   └── Aggregates audit log metrics
│   │       - Counts SUCCESS/FAILED/SKIPPED
│   │       - Row-level statistics
│   │       - Writes to dbt_run_summary
│   │
│   ├── validate_control_table.sql   # PRE-FLIGHT VALIDATION
│   │   └── 4 validation checks
│   │       - Required column presence
│   │       - Enum value validity
│   │       - INCREMENTAL unique_key_columns
│   │       - Composite uniqueness constraint
│   │
│   ├── handle_schema_evolution.sql  # SCHEMA DRIFT HANDLING
│   │   └── Column addition or failure
│   │       - Additive-only schema changes allowed
│   │       - Type mismatches always raise error
│   │       - Respects allow_schema_evolution flag
│   │
│   ├── get_file_format.sql          # FILE FORMAT BUILDER
│   │   └── Named or inline FILE_FORMAT
│   │       - Default: config.ff_csv, config.ff_json, config.ff_parquet
│   │       - Inline: custom options from control table
│   │
│   ├── build_merge_condition.sql    # MERGE LOGIC
│   │   └── Dynamic ON clause builder
│   │       - Parses unique_key_columns
│   │       - Quoted identifiers for reserved words
│   │
│   ├── compute_etag.sql             # FILE CHECKSUMMING
│   │   └── MD5 hash from metadata
│   │       - file_path + file_size + file_last_modified
│   │
│   ├── add_audit_entry.sql          # AUDIT CREATION
│   │   └── Insert audit log record
│   │
│   ├── update_audit_entry.sql       # AUDIT UPDATE
│   │   └── Status, metrics, errors
│   │
│   ├── classify_error.sql           # ERROR CATEGORIZATION
│   │   └── CONFIG | VALIDATION | RUNTIME | DATA
│   │
│   ├── handle_mapping_error.sql     # ERROR RECOVERY
│   │   └── Fail-fast vs continue strategy
│   │
│   ├── check_audit_log_idempotency.sql # AUDIT-BASED DEDUP
│   │   └── Query-based duplicate check
│   │
│   ├── redact_pii.sql               # SENSITIVE DATA MASKING
│   │   └── PII obfuscation in error messages
│   │
│   ├── retry_with_backoff.sql       # FAULT TOLERANCE
│   │   └── Exponential backoff logic
│   │
│   ├── validate_dry_run.sql         # DRY-RUN VALIDATION
│   │   └── Schema and permissions check
│   │
│   └── get_active_mappings.sql      # MAPPING QUERY
│       └── Filtered control table read
│
├── setup/                           # 8 SQL infrastructure scripts
│   ├── 01_create_storage_integration.sql    # ADLS credential setup
│   ├── 02_create_stage_sas_token.sql        # SAS token auth
│   ├── 03_create_stage_service_principal.sql # Service principal auth
│   ├── 04_create_file_formats.sql           # Named file formats (CSV/JSON/Parquet)
│   ├── 05_configure_grants.sql              # Role-based access control
│   ├── 06_create_control_table.sql          # Metadata control table (300 lines)
│   ├── 07_create_audit_log.sql              # Audit log schema (200+ lines)
│   └── 08_create_run_summary.sql            # Run summary table
│
├── models/                          # dbt model definitions
│   ├── raw/                         # RAW zone models (data as-is from files)
│   ├── refined/                     # Refined zone models (clean, transformed)
│   └── sources.yml                  # Source definitions + tests
│
├── tests/property_tests/            # 13 property-based test suites (Python)
│   ├── test_idempotency_properties.py
│   ├── test_incremental_merge_semantics_properties.py
│   ├── test_full_load_replacement_properties.py
│   ├── test_refined_zone_metadata_properties.py
│   ├── test_control_table_properties.py
│   ├── test_etag_properties.py
│   ├── test_file_format_properties.py
│   ├── test_error_classification_properties.py
│   ├── test_dry_run_validation_properties.py
│   ├── test_raw_zone_properties.py
│   ├── test_schema_evolution_properties.py
│   ├── test_retry_with_backoff_properties.py
│   └── test_multi_column_unique_key_parsing_properties.py
│
├── dbt_project.yml                  # dbt project configuration
│   ├── Model paths: models/raw, models/refined
│   ├── Macro paths: macros/
│   ├── dbt_utils dependency (v1.1.1)
│   └── Seed configuration for initial_control_table
│
└── seeds/                           # Initial control table data
    └── initial_control_table.csv
```

---

## Macro Dependency Graph

### Call Hierarchy (Top-Down)

```
load_files (PRIMARY ORCHESTRATION)
├── validate_control_table()        [Pre-flight validation]
├── check_idempotency()             [Per-file idempotency gating]
├── load_to_raw()                   [ADLS → RAW zone]
│   ├── get_file_format()
│   ├── handle_schema_evolution()
│   │   └── get_file_format()
│   └── [COPY INTO execution]
│
├── load_to_refined()               [RAW → Refined zone]
│   ├── deduplicate_raw()           [For INCREMENTAL mode]
│   │   └── [ROW_NUMBER() windowing]
│   ├── build_merge_condition()
│   └── [MERGE execution]
│
└── generate_run_summary()          [Aggregation & observability]
    └── [INSERT into dbt_run_summary]

[Parallel Audit Operations]
├── add_audit_entry()               [Create IN_PROGRESS record]
├── update_audit_entry()            [Update SUCCESS/FAILED]
├── classify_error()                [Error categorization]
└── redact_pii()                    [Sanitize error messages]

[Supporting Macros]
├── compute_etag()                  [MD5 checksumming]
├── get_file_format()               [Format resolution]
├── validate_dry_run()              [Dry-run mode]
└── retry_with_backoff()            [Retry logic]
```

### Dependency Matrix

| Macro | Calls | Called By | Criticality |
|-------|-------|-----------|-------------|
| load_files | validate_control_table, check_idempotency, load_to_raw, load_to_refined, generate_run_summary | ENTRY POINT | CRITICAL |
| load_to_raw | get_file_format, handle_schema_evolution | load_files | CRITICAL |
| load_to_refined | deduplicate_raw, build_merge_condition | load_files | CRITICAL |
| deduplicate_raw | (none - CTE builder) | load_to_refined | HIGH |
| check_idempotency | (none - logic macro) | load_files | HIGH |
| generate_run_summary | (none - aggregation) | load_files | HIGH |
| get_file_format | (none - builder) | load_to_raw, handle_schema_evolution | MEDIUM |
| validate_control_table | (none - validator) | load_files | MEDIUM |
| handle_schema_evolution | get_file_format | load_to_raw | MEDIUM |
| build_merge_condition | (none - builder) | load_to_refined | MEDIUM |

---

## Data Flow Architecture

### Three-Zone Ingestion Pipeline

```
┌─────────────────────────────────────────────────────────────────┐
│                     AZURE DATA LAKE STORAGE (ADLS)              │
│  (External files: CSV, JSON, Parquet with path patterns)        │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         │ Stage Reference: @config.adls_stage
                         │ (Snowflake External Stage)
                         ↓
┌─────────────────────────────────────────────────────────────────┐
│               STAGE LISTING & FILE MATCHING                      │
│  - Query stage metadata with file pattern                        │
│  - Compute ETag from (filename, size, last_modified)            │
│  - Check idempotency: (file_path, etag) already SUCCESS?        │
│  - Decision: FORCE_RELOAD | SKIP_LOAD_ONCE | SKIP_DUPLICATE    │
└────────────────────────┬────────────────────────────────────────┘
                         │
                         ↓
        ┌────────────────────────────────────┐
        │   RAW ZONE (Staging/Landing)       │
        │   database.raw.<schema>.raw_*      │
        │                                    │
        │  [Schema Inference]                │
        │  ├─ CSV/Parquet: Inferred from file
        │  └─ JSON: Single VARIANT column    │
        │                                    │
        │  [Metadata Columns Added]          │
        │  ├─ _load_ts (TIMESTAMP)           │
        │  ├─ _source_file (VARCHAR)         │
        │  ├─ _dbt_run_id (VARCHAR)          │
        │  └─ _row_hash (MD5 hash)           │
        │                                    │
        │  [Data Movement]                   │
        │  └─ COPY INTO with ON_ERROR=ABORT  │
        └────────────────────┬───────────────┘
                             │
                             ├─ File with NO matches → SKIPPED
                             │
                             ├─ Idempotency check → SKIP_DUPLICATE
                             │
                             └─ Normal flow → Load
                                     ↓
        ┌────────────────────────────────────┐
        │  REFINED ZONE (Dimensional/Facts)  │
        │  database.refined.<schema>.refined_*
        │                                    │
        │  [Load Mode: FULL vs INCREMENTAL]  │
        │                                    │
        │  FULL Mode:                        │
        │  ├─ TRUNCATE refined_table         │
        │  └─ INSERT from RAW batch          │
        │                                    │
        │  INCREMENTAL Mode:                 │
        │  ├─ Deduplicate RAW batch          │
        │  │  (LAST_WRITE_WINS |             │
        │  │   FIRST_WRITE_WINS)             │
        │  ├─ MERGE ON unique_key_columns    │
        │  ├─ WHEN MATCHED: UPDATE           │
        │  ├─ WHEN NOT MATCHED: INSERT       │
        │  └─ Optional delete detection      │
        │                                    │
        │  [Refined Metadata Columns]        │
        │  ├─ _insert_ts (when new)          │
        │  ├─ _update_ts (when changed)      │
        │  ├─ _record_hash (for CDC)         │
        │  ├─ _source_raw_table (lineage)    │
        │  ├─ _is_current (soft delete flag) │
        │  └─ _load_batch_id (run tracing)   │
        └────────────────────┬───────────────┘
                             │
                             ↓
        ┌────────────────────────────────────┐
        │   AUDIT & OBSERVABILITY            │
        │                                    │
        │  Per-File Audit Entry:             │
        │  ├─ run_id (execution group)       │
        │  ├─ file_path (file resolved)      │
        │  ├─ etag_checksum (dedup key)      │
        │  ├─ status (SUCCESS/FAILED/SKIP)   │
        │  ├─ rows_read, inserted, updated   │
        │  ├─ execution_duration_seconds     │
        │  └─ error_type, error_message      │
        │                                    │
        │  Run-Level Summary:                │
        │  ├─ total_mappings                 │
        │  ├─ total_files                    │
        │  ├─ success_count                  │
        │  ├─ failed_count                   │
        │  └─ skipped_count                  │
        └────────────────────────────────────┘
```

---

## Configuration & Control Table

### Control Table: `config.file_load_control`

The **single source of truth** for ingestion configuration. Each row represents one mapping from ADLS file pattern → Snowflake target table.

**Key Columns**:
| Column | Type | Required | Purpose | Example |
|--------|------|----------|---------|---------|
| mapping_id | INTEGER (PK) | YES | Unique identifier | 1, 2, 3... |
| stage_name | VARCHAR(200) | YES | External stage ref | config.adls_stage |
| stage_path | VARCHAR(500) | NO | Subdirectory | sales/, events/ |
| source_file_pattern | VARCHAR(500) | YES | Glob pattern | orders_*.csv, *.json |
| database_name | VARCHAR(200) | YES | Target database | analytics |
| raw_schema | VARCHAR(200) | YES | RAW zone schema | sales, events |
| refined_schema | VARCHAR(200) | YES | Refined zone schema | sales, events |
| target_table_name | VARCHAR(200) | YES | Table name (unprefixed) | orders, customers |
| file_format | VARCHAR(20) | YES | Format type | CSV, JSON, PARQUET |
| file_format_options | VARIANT | NO | Format overrides | {"delimiter": "\|", "quote": "'"} |
| load_mode | VARCHAR(20) | YES | Load strategy | FULL or INCREMENTAL |
| unique_key_columns | VARCHAR(500) | CONDITIONAL | For INCREMENTAL | customer_id,order_date |
| collision_handling_strategy | VARCHAR(20) | NO | Dup resolution | LAST_WRITE_WINS (default) |
| allow_schema_evolution | BOOLEAN | NO | Add new columns | TRUE (default) |
| enable_delete_detection | BOOLEAN | NO | Soft deletes | FALSE (default) |
| load_once | BOOLEAN | NO | One-time load | FALSE (default) |
| force_reload | BOOLEAN | NO | Override idempotency | FALSE (default) |
| is_active | BOOLEAN | NO | Enable mapping | TRUE (default) |
| priority_order | INTEGER | NO | Execution sequence | 10, 20, 30... (lower first) |
| group_tags | VARCHAR(500) | NO | Selective execution | daily, hourly, weekly |
| dependency_tags | VARCHAR(500) | NO | Future: custom deps | (reserved) |

**Constraints**:
- CHECK: file_format IN ('CSV', 'JSON', 'PARQUET')
- CHECK: load_mode IN ('FULL', 'INCREMENTAL')
- CHECK: collision_handling_strategy IN ('LAST_WRITE_WINS', 'FIRST_WRITE_WINS')
- UNIQUE (stage_name, stage_path, source_file_pattern, target_table_name, raw_schema, refined_schema)

**Indexes**:
- `idx_active_priority`: (is_active, priority_order, mapping_id) → efficient in load_files WHERE clause
- `idx_group_tags`: (group_tags) → efficient filtering by group

---

## Audit Log Architecture

### Table: `config.dbt_audit_log`

Captures **one entry per file load attempt** with comprehensive execution metadata, error tracking, and idempotency state.

**Key Columns**:
| Column | Type | Purpose | Idempotency Role |
|--------|------|---------|------------------|
| audit_id | INTEGER (PK) | Row identifier | - |
| run_id | VARCHAR(200) | Execution group ID | Groups all files in one run |
| file_path | VARCHAR(1000) | Actual file loaded | Part of idempotency key |
| etag_checksum | VARCHAR(64) | MD5 of metadata | Part of idempotency key |
| status | VARCHAR(20) | SUCCESS/FAILED/SKIPPED | Idempotency gate |
| execution_start_ts | TIMESTAMP | Load start time | Audit trail |
| execution_end_ts | TIMESTAMP | Load end time | Performance tracking |
| execution_duration_seconds | NUMBER(10,2) | Load duration | SLA monitoring |
| rows_read | INTEGER | Rows from source | Data volume tracking |
| rows_inserted | INTEGER | New rows in target | Refined zone metric |
| rows_updated | INTEGER | Modified rows | INCREMENTAL mode metric |
| rows_deleted | INTEGER | Soft-deleted rows | Delete detection metric |
| error_type | VARCHAR(20) | CONFIG/VALIDATION/RUNTIME/DATA | Error classification |
| error_message | VARCHAR(4000) | PII-redacted error text | Debugging |

**Idempotency Logic**:
```
IF (file_path, etag_checksum) EXISTS with status='SUCCESS' in audit_log
THEN skip file (unless force_reload=true)
ELSE proceed with load
```

**Query for Idempotency Check** (in check_idempotency macro):
```sql
SELECT COUNT(*) AS success_count
FROM config.dbt_audit_log
WHERE file_path = ?
  AND etag_checksum = ?
  AND status = 'SUCCESS'
```

---

## Run Summary Table

### Table: `config.dbt_run_summary`

Aggregates audit log entries for observability and monitoring at the run level.

**Key Columns**:
| Column | Type | Purpose |
|--------|------|---------|
| summary_id | INTEGER (PK) | Row identifier |
| run_id | VARCHAR(200) | Run identifier (UNIQUE) |
| run_start_ts | TIMESTAMP | When run started |
| run_end_ts | TIMESTAMP | When run completed |
| execution_duration_seconds | NUMBER(10,2) | Total duration |
| total_mappings | INTEGER | Distinct mappings processed |
| total_files | INTEGER | Total file attempts |
| success_count | INTEGER | Files successfully loaded |
| failed_count | INTEGER | Files that failed |
| skipped_count | INTEGER | Files that were skipped |
| total_rows_read | INTEGER | Sum of rows_read from audit log |
| total_rows_inserted | INTEGER | Sum of rows_inserted |
| total_rows_updated | INTEGER | Sum of rows_updated |
| total_rows_deleted | INTEGER | Sum of rows_deleted |

---

## Critical Paths & Execution Flows

### Critical Path 1: FULL LOAD WITH NEW TABLE CREATION

**Business Purpose**: Ingest CSV sales orders file, create RAW and Refined tables from scratch

**Entry**: 
```bash
dbt run-operation load_files --args '{group: "daily"}'
```

**Execution Flow**:

1. **Validation Phase** (load_files, lines 56-84)
   - Validate control table schema
   - Check required columns and enum values
   - If dry_run=true, exit here

2. **Mapping Query** (load_files, lines 100-132)
   - Query control table for is_active=true and group_tags matching
   - Return 5 active mappings ordered by priority_order

3. **File Discovery** (load_files, lines 170-186)
   - For mapping_id=1 (orders CSV):
   - List files from @adls_stage/sales/ matching orders_*.csv pattern
   - Found: orders_20250121.csv (1.2GB, 50M rows)

4. **Idempotency Check** (load_files, lines 240-249)
   - Compute ETag: MD5(orders_20250121.csv|1258291200|2025-01-21 10:30:00)
   - Query audit log: SELECT COUNT(*) WHERE file_path='orders_20250121.csv' AND etag_checksum='abc123...' AND status='SUCCESS'
   - Result: 0 rows → Decision: NEW_LOAD (proceed)

5. **Audit Entry Creation** (load_files, lines 295-325)
   - INSERT audit record with status='IN_PROGRESS'
   - audit_id = 1001

6. **RAW Zone Load** (load_to_raw, lines 97-295)
   - Check if raw.sales.raw_orders table exists → NO
   - Create table from file schema inference:
     ```sql
     CREATE TABLE IF NOT EXISTS analytics.raw.sales.raw_orders
     USING TEMPLATE (
       SELECT * FROM @adls_stage/sales/orders_20250121.csv
       FILE_FORMAT = 'config.ff_csv'
     )
     ```
   - Add metadata columns: _load_ts, _source_file, _dbt_run_id, _row_hash
   - Execute COPY INTO with row counting:
     ```sql
     COPY INTO analytics.raw.sales.raw_orders (...)
     FROM @adls_stage/sales/orders_20250121.csv
     FILE_FORMAT = 'config.ff_csv'
     ON_ERROR = ABORT_STATEMENT
     ```
   - Result: 50M rows loaded, rows_loaded=50000000, success=true

7. **Refined Zone Load (FULL Mode)** (load_to_refined, lines 127-201)
   - Check if refined.sales.refined_orders table exists → NO
   - Create table by cloning RAW table structure
   - Add refined metadata columns: _insert_ts, _update_ts, _record_hash, etc.
   - Since load_mode='FULL':
     - TRUNCATE refined_orders (no-op, empty table)
     - INSERT all 50M rows from RAW:
       ```sql
       INSERT INTO analytics.refined.sales.refined_orders (...)
       SELECT * 
       FROM analytics.raw.sales.raw_orders
       WHERE _dbt_run_id = 'load_files_prod_20250121_143022'
       ```
   - rows_inserted=50000000

8. **Audit Update** (load_files, lines 382-395)
   - UPDATE audit record:
     - status='SUCCESS'
     - execution_duration_seconds=342
     - rows_read=50000000
     - rows_inserted=50000000

9. **Run Summary** (generate_run_summary, lines 34-149)
   - Aggregate audit log for run_id='load_files_prod_20250121_143022'
   - total_files=1, success_count=1, total_rows_inserted=50000000
   - INSERT into dbt_run_summary
   - Log summary to console

**Key Design Decision**: Using schema INFERENCE (not VARIANT) for CSV enables columnar access in Refined zone without JSON unparsing.

---

### Critical Path 2: INCREMENTAL LOAD WITH DEDUPLICATION

**Business Purpose**: Merge new clickstream events, handle duplicates with LAST_WRITE_WINS strategy

**Setup**:
- Control table row: mapping_id=2, load_mode='INCREMENTAL', unique_key_columns='event_id,timestamp'
- Refined table already exists with 500K events

**File**: clickstream_events_20250121.json (1000 events, 100 duplicates by event_id)

**Execution Flow**:

1-5. **[Same as above: Validation through ETag check]**

6. **RAW Zone Load (JSON)** (load_to_raw, lines 189-210)
   - Check raw.events.raw_clickstream exists → YES
   - Check if schema evolution needed:
     ```sql
     INFER_SCHEMA(
       LOCATION => '@adls_stage/events/clickstream_events_20250121.json',
       FILE_FORMAT => 'config.ff_json'
     )
     ```
   - No new columns detected
   - COPY INTO with VARIANT landing:
     ```sql
     COPY INTO analytics.raw.events.raw_clickstream (json_data, _load_ts, _source_file, _dbt_run_id, _row_hash)
     FROM (
       SELECT $1 AS json_data, CURRENT_TIMESTAMP(), '...', 'load_files_prod_...', MD5(TO_VARCHAR($1))
       FROM @adls_stage/events/clickstream_events_20250121.json
     )
     FILE_FORMAT = 'config.ff_json'
     ```
   - rows_loaded=1000

7. **Refined Zone Load (INCREMENTAL)** (load_to_refined, lines 203-347)

   **Step 7a: Deduplication** (deduplicate_raw, lines 70-88)
   ```sql
   WITH ranked AS (
     SELECT *,
       ROW_NUMBER() OVER (
         PARTITION BY "EVENT_ID", "TIMESTAMP"
         ORDER BY "_load_ts" DESC  -- LAST_WRITE_WINS
       ) AS rn
     FROM analytics.raw.events.raw_clickstream
     WHERE "_dbt_run_id" = 'load_files_prod_20250121_143022'
   )
   SELECT * EXCLUDE (rn)
   FROM ranked
   WHERE rn = 1
   ```
   - Input: 1000 rows (100 duplicates)
   - Output: 900 deduplicated rows

   **Step 7b: MERGE** (load_to_refined, lines 244-279)
   ```sql
   MERGE INTO analytics.refined.events.refined_clickstream AS tgt
   USING (dedup CTE) AS src
   ON tgt.EVENT_ID = src.EVENT_ID AND tgt.TIMESTAMP = src.TIMESTAMP
   WHEN MATCHED AND src._row_hash != tgt._record_hash THEN
     UPDATE SET tgt.* = src.*, tgt._update_ts = CURRENT_TIMESTAMP()
   WHEN NOT MATCHED THEN
     INSERT (...) VALUES (...)
   ```
   - Matched rows (existing keys): 400 (updated if hash differs)
   - Unmatched rows (new keys): 500 (inserted)
   - rows_updated=200, rows_inserted=500

   **Step 7c: Delete Detection (Optional)** (load_to_refined, lines 304-338)
   - If enable_delete_detection=true:
   ```sql
   UPDATE analytics.refined.events.refined_clickstream AS tgt
   SET _is_current = FALSE
   WHERE _is_current = TRUE
     AND NOT EXISTS (SELECT 1 FROM (dedup CTE) AS src WHERE ...)
   ```
   - rows_deleted=50 (events missing from this batch marked as historical)

8. **Audit Update**
   - status='SUCCESS'
   - rows_read=1000, rows_inserted=500, rows_updated=200, rows_deleted=50

---

### Critical Path 3: ERROR HANDLING & FAILURE RECOVERY

**Scenario**: RAW load fails due to file format mismatch (control table says CSV, file is actually pipe-delimited)

**Execution Flow**:

1-4. **[Same through idempotency check: NEW_LOAD decision]**

5. **Audit Entry Created** (status='IN_PROGRESS', audit_id=1234)

6. **RAW Zone Load Failure** (load_to_raw)
   - File format inference fails or COPY INTO errors
   - Result: success=false, error_message="Parse error: unmatched quote on line 5"

7. **Refined Zone Load Skipped** (load_files, lines 418-434)
   - Since raw_result.success=false, skip refined load

8. **Audit Update with Error** (load_files, lines 420-430)
   - UPDATE audit_id=1234:
     - status='FAILED'
     - error_type='DATA' (classification)
     - error_message='Parse error: unmatched quote on line 5'
     - execution_duration_seconds=5

9. **Continue Processing** (load_files)
   - Move to next mapping in loop (fail-fast per file, not per mapping)

10. **Run Summary** (generate_run_summary)
    - success_count=0, failed_count=1, skipped_count=0
    - Logs visible in run summary

**Recovery Options**:
- Option A: Fix file format and re-run (idempotency check will still reject duplicate if ETag unchanged)
- Option B: Set force_reload=true in control table to bypass idempotency
- Option C: Manually delete audit log entry for that (file_path, etag_checksum) to allow retry

---

## Architectural Patterns

### Pattern 1: Metadata-Driven Configuration

**Design Decision**: Single control table drives all ingestion, no code changes needed for new mappings.

**Rationale**:
- **Pro**: Data engineers can add mappings without dbt knowledge
- **Pro**: Dynamic behavior without recompilation
- **Pro**: Multi-target fan-out (same source → multiple tables)
- **Con**: Control table becomes critical DDL artifact
- **Con**: Complex validation logic in macro (not DB constraints)

**Trade-off**: Chose configuration flexibility over type safety (would need dynamic SQL to enforce in DB)

---

### Pattern 2: Idempotency via ETag + Audit Log

**Design Decision**: (file_path, etag_checksum, SUCCESS status) → skip file

**Rationale**:
- **Pro**: Efficient duplicate detection without payload comparison
- **Pro**: ETag captures file mutations (size/modified_time changes)
- **Pro**: Audit log is queryable, not a black box
- **Con**: ETag from metadata can miss content changes (rare)
- **Con**: Requires explicit UPDATE to audit log to reset (no auto-retry)

**Alternative Considered**: Payload hash (MD5 of entire file)
- **Trade-off**: Chose metadata hash (metadata$file_size + metadata$file_last_modified) because it's cheaper than payload hash and sufficient for change detection

---

### Pattern 3: Two-Phase Load (RAW → Refined)

**Design Decision**: Explicit RAW zone staging + Refined zone transformation

**Rationale**:
- **Pro**: Raw zone is immutable, audit trail of original data
- **Pro**: Refined zone decoupled from source format (JSON, CSV, Parquet all look same in Refined)
- **Pro**: Supports full/incremental independently for each zone
- **Con**: Double storage (two copies of data)
- **Con**: Doubled load time (serialize RAW, then Refined)
- **Con**: Complexity: schema evolution only in RAW, not Refined

**Alternative Considered**: Single-phase load (ADLS → Refined directly)
- **Trade-off**: Chose two-phase for audit trail and format normalization

---

### Pattern 4: Deduplication Strategy (LAST_WRITE_WINS vs FIRST_WRITE_WINS)

**Design Decision**: ROW_NUMBER() PARTITION BY unique keys, ORDER BY _load_ts DESC/ASC

**Rationale**:
- **Pro**: Deterministic (always picks same row for same input)
- **Pro**: Cheap (window function, not complex CASE logic)
- **Pro**: Configurable per mapping
- **Con**: Doesn't consider data values, only load order
- **Con**: Requires _load_ts column (metadata coupling)

**Alternative Considered**: MAX(col1, col2, ...) for last-update detection
- **Trade-off**: Chose _load_ts because it's file-agnostic (works for all file formats)

---

### Pattern 5: Schema Evolution (Additive-Only)

**Design Decision**: Allow new columns IF allow_schema_evolution=true, block type changes always

**Rationale**:
- **Pro**: Gradual schema migration without breaking loads
- **Pro**: Detects breaking changes early (fail-fast)
- **Pro**: Type changes prohibited (safety)
- **Con**: Can't handle column removals
- **Con**: Renamed columns become new columns (data loss implicit)

**Alternative Considered**: Strict (no evolution at all)
- **Trade-off**: Chose additive evolution for operational flexibility

---

### Pattern 6: Error Classification

**Design Decision**: CONFIG | VALIDATION | RUNTIME | DATA

**Categories**:
- **CONFIG**: Stage doesn't exist, permissions missing
- **VALIDATION**: Control table validation fails, schema mismatch
- **RUNTIME**: Timeout, out of memory, network error
- **DATA**: Parse error, constraint violation, type mismatch

**Purpose**: Enable targeted alerting (CONFIG errors → ops team, DATA errors → data team)

---

## Layering & Separation of Concerns

### Layer 1: Orchestration (load_files.sql)

**Responsibility**: 
- Coordinate overall flow (validation → mapping iteration → zone loading → summary)
- Manage run-level context (run_id, timestamps)
- Error handling per file
- Audit entry creation/updates

**Responsibilities NOT here**:
- Actual data movement (delegated to load_to_raw, load_to_refined)
- Error classification (delegated to classify_error)
- Deduplication logic (delegated to deduplicate_raw)

**Coupling**:
- Calls: validate_control_table, check_idempotency, load_to_raw, load_to_refined, generate_run_summary
- Loose coupling: Uses return dictionaries, not direct result inspection
- Tight coupling: Direct run_query() calls for control table and audit log (acceptable for orchestration)

---

### Layer 2: Zone Loaders (load_to_raw.sql, load_to_refined.sql)

**load_to_raw Responsibility**:
- Schema inference or VARIANT creation
- COPY INTO execution with metadata
- Row counting and status tracking

**load_to_refined Responsibility**:
- FULL mode: TRUNCATE + INSERT
- INCREMENTAL mode: MERGE with deduplication
- Delete detection (optional)

**Separation**:
- load_to_raw knows: file format, stage location, metadata columns
- load_to_raw doesn't know: load mode, unique keys, merge logic
- load_to_refined knows: load mode, uniqueness, deletion semantics
- load_to_refined doesn't know: file format, schema inference

**Coupling**:
- load_to_raw calls: get_file_format, handle_schema_evolution (helper utilities)
- load_to_refined calls: deduplicate_raw, build_merge_condition (helper utilities)
- Medium coupling: Both are zone-specific, not reusable elsewhere

---

### Layer 3: Utilities & Helpers

**get_file_format.sql**: 
- Responsibility: Return named or inline FILE_FORMAT
- Pure function: no side effects
- Reusable: called by load_to_raw AND handle_schema_evolution

**deduplicate_raw.sql**:
- Responsibility: Return CTE with deduplicated batch
- Pure function: no side effects
- Coupled to: unique_key_columns, collision_handling_strategy

**build_merge_condition.sql**:
- Responsibility: Generate ON clause for MERGE
- Pure function: string builder
- Decoupled from: data, schema

**validate_control_table.sql**:
- Responsibility: Validation checks
- Side effects: None (read-only queries)
- Called: Once at load_files start

**check_idempotency.sql**:
- Responsibility: Make SKIP vs LOAD decision
- Side effects: Queries audit log
- Logic: Four-level cascade (force_reload → load_once → duplicate check → new load)

---

## Test Coverage Architecture

### Property-Based Testing Strategy

The project uses **Hypothesis-style property-based testing** (Python) to verify invariants across a wide range of inputs.

**Test Files** (13 suites):

1. **test_idempotency_properties.py** (Property 1)
   - Invariant: If (file_path, etag) exists with SUCCESS, file is skipped unless force_reload
   - Tests: Multiple runs of same file, ETag changes, force_reload override

2. **test_incremental_merge_semantics_properties.py** (Property 14)
   - Invariant: INCREMENTAL mode correctly merges (inserts, updates, no deletes unless enabled)
   - Tests: New rows, matching rows with changes, matching rows without changes

3. **test_full_load_replacement_properties.py** (Property 13)
   - Invariant: FULL mode TRUNCATE + INSERT (no updates, no deletes)
   - Tests: Multiple full loads, data replacement, row counts exact

4. **test_refined_zone_metadata_properties.py** (Property 17)
   - Invariant: All refined rows have _insert_ts, _update_ts, _record_hash, _is_current
   - Tests: Metadata population, null checks, value ranges

5. **test_control_table_properties.py** (Property 2)
   - Invariant: Control table schema matches DDL, constraints enforced
   - Tests: Required columns, enum values, uniqueness

6. **test_etag_properties.py** (Property 3)
   - Invariant: ETag computed consistently from file metadata
   - Tests: Same file → same ETag, changed size → different ETag

7. **test_file_format_properties.py** (Property 10)
   - Invariant: File format options applied to COPY command
   - Tests: Custom delimiter, quote character, null_if values

8. **test_error_classification_properties.py** (Property 6)
   - Invariant: Errors classified as CONFIG/VALIDATION/RUNTIME/DATA
   - Tests: Each error type, error message captures root cause

9. **test_dry_run_validation_properties.py** (Property 8)
   - Invariant: Dry run validates but doesn't load
   - Tests: Dry run with errors, dry run with valid config

10. **test_raw_zone_properties.py** (Property 16)
    - Invariant: RAW zone tables have correct schema, metadata columns, row counts
    - Tests: Schema inference accuracy, metadata population

11. **test_schema_evolution_properties.py** (Property 9)
    - Invariant: New columns added if allow_schema_evolution=true, breaks detected always
    - Tests: Additive changes, type mismatches, flag behavior

12. **test_retry_with_backoff_properties.py** (Property 7)
    - Invariant: Retry with exponential backoff (2^attempt seconds)
    - Tests: Max retries, backoff progression, eventual success/failure

13. **test_multi_column_unique_key_parsing_properties.py** (Property 3.8)
    - Invariant: Unique key columns parsed correctly and handle reserved words
    - Tests: Multi-column keys, quoted identifiers, edge cases

---

## Strengths of Architecture

1. **Metadata-Driven Flexibility**
   - Add new mappings without code deployment
   - Dynamic behavior from control table
   - Multi-target fan-out from single source

2. **Clear Responsibility Separation**
   - Orchestration layer (load_files)
   - Zone loading layer (load_to_raw, load_to_refined)
   - Utility layer (helpers, validators)
   - Audit layer (observability)

3. **Robust Idempotency**
   - ETag-based duplicate detection
   - Queryable audit log (not black box)
   - Multiple levels of override (load_once, force_reload)

4. **Two-Zone Architecture**
   - Immutable RAW audit trail
   - Format-agnostic Refined zone
   - Clear separation of concerns

5. **Comprehensive Error Handling**
   - Error classification (CONFIG/VALIDATION/RUNTIME/DATA)
   - PII redaction in error messages
   - Per-file failure isolation (fail-fast on file, continue on mapping)

6. **Fine-Grained Control**
   - Load mode selection (FULL vs INCREMENTAL)
   - Deduplication strategy (LAST_WRITE_WINS vs FIRST_WRITE_WINS)
   - Delete detection option
   - Schema evolution flag

7. **Observability & Monitoring**
   - Audit log per file
   - Run summary per execution
   - Detailed metrics (rows, duration, status)

---

## Weaknesses & Technical Debt

1. **Configuration Complexity**
   - Control table has 20+ columns (overwhelming for new users)
   - INCREMENTAL mode requires careful unique_key_columns specification
   - Easy to create invalid mappings (complex validation logic in macros)

2. **Macro Code Complexity**
   - load_files.sql: 463 lines (hard to test, hard to maintain)
   - Jinja2 templating makes SQL generation hard to debug
   - No native try/catch in Jinja (error handling is manual)

3. **Schema Evolution Limitations**
   - Only additive changes allowed (no column removal)
   - Type changes always fail (even safe upcasts)
   - No schema versioning or backward compatibility

4. **Performance Trade-offs**
   - Two-phase loading adds I/O (RAW → Refined)
   - ETag computation on every run (can't be pre-computed)
   - No partitioning strategy for large files

5. **Idempotency Gaps**
   - ETag from metadata can miss content-only changes
   - No automatic retry on idempotency conflicts
   - Manual intervention needed to reset audit log

6. **Limited Dependency Management**
   - dependency_tags reserved but not implemented
   - No topological sort for multi-file mappings
   - No cascading failure handling

---

## Design Decisions & Trade-offs

### Decision: Macro-Based (not Model-Based) Orchestration

**Context**: dbt models are declarative; run-operations are imperative

**Chosen**: run-operation macros

**Rationale**:
- Imperative control needed for file-by-file iteration
- Dynamic mappings from control table
- Fine-grained error handling per file
- SQL transactions need manual control

**Trade-off**:
- Pro: Flexible, dynamic, fine-grained control
- Con: Not declarative (dbt models are expected to be idempotent, but macros require manual idempotency logic)

---

### Decision: ETag from Metadata (not Payload Hash)

**Context**: How to detect file changes for idempotency?

**Chosen**: MD5(file_path || file_size || file_last_modified)

**Alternative**: MD5 of entire file payload

**Rationale**:
- Metadata hash is O(1), payload hash is O(n)
- Sufficient for detecting mutations (size change is almost always present)
- Rare edge case: file reverted to identical content (acceptable risk)

**Trade-off**:
- Pro: Fast, cheap
- Con: Misses content-only changes (extremely rare in practice)

---

### Decision: Allow Schema Evolution (Additive-Only)

**Context**: Handling new columns in source files

**Chosen**: Allow new columns IF allow_schema_evolution=true, block breaking changes always

**Alternative A**: Never allow evolution (strict mode)
**Alternative B**: Allow type changes too (permissive)

**Rationale**:
- Additive evolution is safe (backward compatible)
- Type changes are usually mistakes (fail-fast)
- Allows operational flexibility without breaking safety

**Trade-off**:
- Pro: Gradual schema migration, safety
- Con: Can't handle removals, renames become new columns

---

### Decision: Deduplication in RAW Batch (not Refined State)

**Context**: Handling duplicate unique keys within a single file

**Chosen**: Deduplicate in RAW batch using ROW_NUMBER() window

**Alternative**: Store duplicates in RAW, handle in Refined MERGE

**Rationale**:
- Deduplication at raw level prevents downstream confusion
- Clear single source of truth in Refined (no multiple versions)
- Less complex MERGE logic (no need for version tracking)

**Trade-off**:
- Pro: Clean data in Refined, clear dedup semantics
- Con: Data loss (hidden by _load_ts order), no history of duplicates

---

### Decision: Separate Audit Log from Data

**Context**: Where to track load execution metadata?

**Chosen**: Separate config.dbt_audit_log table

**Alternative**: Audit columns in Refined zone (_loaded_by_run_id, etc.)

**Rationale**:
- Audit log is query-optimized (indexed on run_id, file_path, etag)
- Clear separation (audit ≠ business data)
- Supports idempotency checking without touching business data
- Historical tracking without polluting dimensional tables

**Trade-off**:
- Pro: Clean separation, indexed for queries, audit trail independent
- Con: Extra storage, extra table to maintain

---

## For AI Agents (Key Implementation Notes)

### When Adding New Features

1. **New file format (e.g., XML)**:
   - Add to get_file_format.sql (format builder)
   - Add to setup/04_create_file_formats.sql (named format creation)
   - Update control table file_format CHECK constraint
   - Update validation in validate_control_table.sql

2. **New load mode (e.g., UPSERT with explicit timestamp)**:
   - Extend load_to_refined.sql (new branch in load_mode IF/ELIF)
   - Add corresponding property test
   - Update control table load_mode CHECK constraint

3. **New idempotency strategy (e.g., payload hash-based)**:
   - Extend check_idempotency.sql with new decision option
   - Update compute_etag.sql if needed
   - Add corresponding property test
   - Consider backward compatibility with existing audit log entries

### When Debugging Issues

1. **"File was skipped unexpectedly"**:
   - Check check_idempotency.sql logic (4 levels of decision)
   - Query audit log for (file_path, etag_checksum) with status='SUCCESS'
   - Check force_reload and load_once flags in control table
   - Check if idempotency_decision column has SKIP_DUPLICATE or SKIP_LOAD_ONCE

2. **"MERGE updated 0 rows but expected 100"**:
   - Check unique_key_columns in control table (case-sensitive!)
   - Check deduplicate_raw.sql output (may have reduced rows)
   - Check _record_hash vs _row_hash matching (hash mismatch may prevent update)
   - Verify WHEN MATCHED condition (hash differs check)

3. **"Schema evolution failed with type mismatch"**:
   - Check handle_schema_evolution.sql breaking_changes detection
   - Query INFORMATION_SCHEMA.COLUMNS for current table types
   - Run INFER_SCHEMA on the file to see inferred types
   - Check file_format_options for custom parsing rules

### Key Architectural Assumptions

1. **File paths are immutable**: Once computed, file_path is stable (enables ETag-based dedup)
2. **Snowflake stages are configured**: External stage @adls_stage must exist pre-deployment
3. **Metadata columns are reserved**: _load_ts, _source_file, _dbt_run_id, _row_hash, etc. are system-managed
4. **Control table is source of truth**: Any discrepancies with actual tables resolved by validation

### Critical Files for Steering Context

| File | Lines | Criticality | Rationale |
|------|-------|-------------|-----------|
| load_files.sql | 463 | CRITICAL | Main orchestration, entry point, row-level iteration |
| load_to_raw.sql | 300 | CRITICAL | COPY INTO execution, schema inference, metadata |
| load_to_refined.sql | 357 | CRITICAL | MERGE/INSERT logic, deduplication coordination |
| dbt_project.yml | 60 | HIGH | Model paths, macro paths, variable defaults |
| setup/06_create_control_table.sql | 333 | HIGH | Control table DDL, constraints, indexes |
| setup/07_create_audit_log.sql | 200+ | HIGH | Audit log DDL, idempotency key definition |

### Important Glossary Terms (Use Consistently)

- **Mapping**: Configuration row in control table (source pattern → target table)
- **Run**: Single execution of load_files macro (one run_id)
- **Batch**: Set of files matching one mapping's pattern in one run
- **Raw Zone**: Staging layer (database.raw.schema.raw_*)
- **Refined Zone**: Transform/fact layer (database.refined.schema.refined_*)
- **ETag**: Checksum from file metadata (file_path + size + last_modified)
- **Idempotency**: (file_path, etag_checksum, SUCCESS) → skip on retry
- **Load Mode**: FULL (truncate + insert) or INCREMENTAL (merge)
- **Deduplication**: Remove duplicates within RAW batch using collision_handling_strategy

---

## Conclusion

**dbt-plus** is a well-architected, production-ready metadata-driven ETL framework that prioritizes:
- **Operational Flexibility**: Configuration-driven mappings, no code changes for new sources
- **Data Integrity**: Idempotency, audit trails, error classification, observability
- **Clear Architecture**: Separation of orchestration, zone loading, and utilities
- **Testability**: Property-based tests covering critical invariants

**Maturity Level**: 8/10
- Strengths: Flexible, observable, robust error handling
- Weaknesses: High configuration complexity, macro code size, limited dependency management

**Recommended next steps**:
1. Refactor load_files into smaller concerns (each phase as separate macro)
2. Implement dependency_tags for multi-file coordination
3. Add custom retry logic for transient failures
4. Consider schema versioning for non-additive evolution
