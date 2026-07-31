# dbt-plus Macro Dependency Graph

## Complete Call Hierarchy

### Tier 1: Entry Point
```
load_files (ENTRY POINT - dbt run-operation load_files)
│ ├─ 463 lines
│ ├─ Primary orchestration macro
│ └─ Invoked via: dbt run-operation load_files [--args '...']
```

### Tier 2: Pre-Execution Validation
```
load_files
├─ validate_control_table()          [134 lines]
│  ├─ Checks: Required columns, enum values, INCREMENTAL unique_key_columns, composite uniqueness
│  ├─ Returns: List of error strings
│  └─ Called at: Line 76 in load_files
│
└─ validate_dry_run() (optional)     [121 lines]
   ├─ Checks: Dry-run specific validation
   └─ Called at: Line 87-92 if dry_run=true
```

### Tier 3: File-Level Processing Loop
```
load_files (lines 152-440: for mapping in mappings → for file in files)
│
├─ check_idempotency()               [80 lines]
│  ├─ Input: file_path, etag_checksum, load_once, last_loaded_ts, force_reload
│  ├─ Decision Logic (4 levels):
│  │  1. force_reload=true → FORCE_RELOAD
│  │  2. load_once=true AND last_loaded_ts NOT NULL → SKIP_LOAD_ONCE
│  │  3. (file_path, etag_checksum, SUCCESS) in audit_log → SKIP_DUPLICATE
│  │  4. else → NEW_LOAD
│  ├─ Returns: Decision string
│  └─ Query: config.dbt_audit_log on (file_path, etag_checksum, status)
│
├─ [IF SKIP: add_audit_entry() with skip_reason]
│  └─ 166 lines - INSERT SKIPPED entry to audit log
│
└─ [IF NEW_LOAD: Execute RAW + Refined loading]
   │
   ├─ load_to_raw()                  [300 lines] ← CRITICAL PATH
   │  ├─ Input: mapping_dict, file_path, run_id
   │  │
   │  ├─ Schema Handling:
   │  │  ├─ JSON: Create VARIANT column table
   │  │  ├─ CSV/Parquet: Infer schema from file
   │  │  └─ Calls: get_file_format()
   │  │
   │  ├─ Schema Evolution (if allow_schema_evolution=true):
   │  │  └─ Calls: handle_schema_evolution()
   │  │     ├─ INFER_SCHEMA() to detect new columns
   │  │     ├─ ALTER TABLE ADD COLUMN for new columns
   │  │     ├─ Block breaking changes (type mismatches)
   │  │     └─ Calls: get_file_format()
   │  │
   │  ├─ Data Loading:
   │  │  └─ COPY INTO @stage FILE_FORMAT=... ON_ERROR=ABORT
   │  │
   │  ├─ Metadata Columns Added:
   │  │  ├─ _load_ts (CURRENT_TIMESTAMP)
   │  │  ├─ _source_file (file_path)
   │  │  ├─ _dbt_run_id (run_id)
   │  │  └─ _row_hash (MD5 hash of row)
   │  │
   │  └─ Returns: {rows_loaded, success, error_message}
   │     └─ Called at: Line 369 in load_files
   │
   └─ [IF raw_result.success=true: Execute Refined loading]
      │
      └─ load_to_refined()            [357 lines] ← CRITICAL PATH
         ├─ Input: mapping_dict, run_id
         │
         ├─ Branch: FULL Mode (lines 127-201)
         │  ├─ TRUNCATE refined_table
         │  └─ INSERT FROM raw_table WHERE _dbt_run_id = run_id
         │     └─ Metadata: _insert_ts, _update_ts=NULL, _record_hash, _is_current=TRUE
         │
         └─ Branch: INCREMENTAL Mode (lines 203-347)
            ├─ Deduplicate RAW batch:
            │  └─ Calls: deduplicate_raw()  [100 lines]
            │     ├─ Input: raw_table, unique_key_columns, strategy, run_id
            │     ├─ ROW_NUMBER() OVER (PARTITION BY unique_key_columns ORDER BY _load_ts DESC/ASC)
            │     ├─ Strategy:
            │     │  ├─ LAST_WRITE_WINS: ORDER BY _load_ts DESC
            │     │  └─ FIRST_WRITE_WINS: ORDER BY _load_ts ASC
            │     └─ Returns: CTE with deduplicated rows (rn=1 only)
            │
            ├─ Build MERGE condition:
            │  └─ Calls: build_merge_condition()  [60 lines]
            │     ├─ Input: unique_key_columns, src_alias, tgt_alias
            │     ├─ Parse comma-delimited keys
            │     ├─ Quote identifiers for reserved words
            │     └─ Returns: ON clause string (e.g., "tgt.id = src.id AND tgt.dt = src.dt")
            │
            ├─ Execute MERGE:
            │  ├─ MERGE INTO refined AS tgt USING (dedup CTE) AS src ON merge_condition
            │  ├─ WHEN MATCHED AND src._row_hash != tgt._record_hash:
            │  │  └─ UPDATE tgt.* = src.*, _update_ts = CURRENT_TIMESTAMP()
            │  └─ WHEN NOT MATCHED:
            │     └─ INSERT (all columns, _insert_ts, _record_hash, _is_current=TRUE, _load_batch_id)
            │
            ├─ Optional Delete Detection (if enable_delete_detection=true):
            │  ├─ UPDATE refined SET _is_current=FALSE
            │  └─ WHERE _is_current=TRUE AND NOT EXISTS in dedup CTE
            │
            └─ Returns: {rows_inserted, rows_updated, rows_deleted, success, error_message}
               └─ Called at: Line 377 in load_files
```

### Tier 4: Audit & Observability
```
load_files (during and after processing)
│
├─ add_audit_entry()                 [166 lines]
│  ├─ INSERT INTO config.dbt_audit_log
│  ├─ Status: IN_PROGRESS initially
│  └─ Called at: Line 296-325 (per file)
│
├─ update_audit_entry()              [157 lines]
│  ├─ UPDATE config.dbt_audit_log SET status, metrics, errors
│  ├─ Called at: Lines 383-430 (after RAW/Refined results)
│  └─ Populates: rows_read, rows_inserted, rows_updated, rows_deleted
│
├─ classify_error()                  [95 lines]
│  ├─ Input: error_message, error_code
│  ├─ Classification: CONFIG | VALIDATION | RUNTIME | DATA
│  └─ Called when: error occurs (not in main flow, conditional)
│
└─ redact_pii()                      [78 lines]
   ├─ Input: error_message
   ├─ Output: PII-redacted message
   └─ Used in: update_audit_entry() for error_message
```

### Tier 5: Run Summary & Cleanup
```
load_files (lines 442-449: after all mappings processed)
│
└─ generate_run_summary()            [166 lines]
   ├─ Input: run_id
   │
   ├─ Query audit log:
   │  └─ SELECT COUNT(*), SUM(rows_*) FROM config.dbt_audit_log WHERE run_id = ?
   │
   ├─ Aggregate metrics:
   │  ├─ total_mappings
   │  ├─ total_files
   │  ├─ success_count, failed_count, skipped_count
   │  ├─ total_rows_read, inserted, updated, deleted
   │  └─ execution_duration_seconds
   │
   ├─ INSERT INTO config.dbt_run_summary
   │
   └─ Log summary to console
      └─ Returns: Dictionary with summary metrics
```

---

## Utility Macros (Not in Main Flow)

```
get_file_format()                   [138 lines]
├─ Input: file_format (CSV|JSON|PARQUET), file_format_options (VARIANT)
├─ Logic:
│  ├─ If options is NULL → return default named format
│  │  ├─ CSV → 'config.ff_csv'
│  │  ├─ JSON → 'config.ff_json'
│  │  └─ PARQUET → 'config.ff_parquet'
│  └─ Else → build inline FILE_FORMAT with custom options
│     ├─ CSV: delimiter, skip_header, quote, escape, null_if
│     ├─ JSON: strip_outer_array, strip_null_values
│     └─ PARQUET: (minimal options)
├─ Called by: load_to_raw(), handle_schema_evolution()
└─ Returns: File format string (named or inline)

compute_etag()                      [59 lines]
├─ Input: file_path, file_size, file_last_modified
├─ Logic: MD5(file_path || '|' || file_size || '|' || file_last_modified)
├─ Used in: load_files (line 237) for ETag computation
└─ Returns: Hex-encoded MD5 hash

handle_schema_evolution()           [179 lines]
├─ Called by: load_to_raw()
├─ Detects: New columns vs. breaking changes
├─ Actions:
│  ├─ IF allow_schema_evolution=true AND new columns:
│  │  └─ ALTER TABLE ADD COLUMN for each new column
│  ├─ ELSE IF new columns (and not allowed):
│  │  └─ RAISE ERROR
│  └─ ALWAYS block type changes (breaking):
│     └─ RAISE ERROR on type mismatch
├─ Calls: get_file_format()
└─ Returns: {columns_added, new_columns[]}

build_merge_condition()             [60 lines]
├─ Input: unique_key_columns (comma-delimited), src_alias, tgt_alias
├─ Logic: Parse columns, quote identifiers, build ON clause
├─ Called by: load_to_refined() for INCREMENTAL MERGE
└─ Returns: ON clause string

check_audit_log_idempotency()       [79 lines]
├─ Variant of check_idempotency() with audit log queries
├─ Alternative implementation (not used in main flow)
└─ Could be used for backup idempotency checking

retry_with_backoff()                [97 lines]
├─ Exponential backoff retry logic
├─ Input: attempt_num, max_attempts, base_wait_seconds
├─ Logic: wait_seconds = base_wait_seconds * 2^(attempt_num - 1)
└─ Status: Implemented but not integrated into main flow

validate_dry_run()                  [121 lines]
├─ Input: run configuration
├─ Checks: Schema permissions, table existence, format validity
├─ Called by: load_files (if dry_run=true)
└─ Returns: Validation result

get_active_mappings()               [89 lines]
├─ Query control table for active mappings
├─ Filter by group_tags if specified
├─ Returns: Filtered result set
└─ Alternative: Could be separate from load_files
```

---

## Dependency Statistics

### Macro Count by Type
```
Orchestration:     1  (load_files)
Zone Loaders:      2  (load_to_raw, load_to_refined)
Core Logic:        3  (deduplicate_raw, check_idempotency, build_merge_condition)
Validators:        2  (validate_control_table, validate_dry_run)
Utilities:         4  (get_file_format, handle_schema_evolution, compute_etag, get_active_mappings)
Audit/Observability: 4  (add_audit_entry, update_audit_entry, classify_error, redact_pii)
Observability:     1  (generate_run_summary)
Helpers:           2  (retry_with_backoff, check_audit_log_idempotency)
─────────────────────────
TOTAL:            21 macros
```

### Call Frequency (during normal run)
```
load_files:              1x  (entry point)
validate_control_table:  1x  (pre-flight)
check_idempotency:       N x  (per file)
load_to_raw:             M x  (per file loaded)
load_to_refined:         M x  (per file loaded to refined)
deduplicate_raw:         M x  (per INCREMENTAL file)
build_merge_condition:   M x  (per INCREMENTAL file)
add_audit_entry:         K x  (per file attempt: loaded + skipped)
update_audit_entry:      K x  (per file result)
get_file_format:         M x  (per RAW load + per schema evolution)
handle_schema_evolution: X x  (per RAW load if allow_schema_evolution=true)
generate_run_summary:    1x  (after all files)
classify_error:          E x  (per error, optional)
redact_pii:              E x  (per error, optional)

where:  N = total files in all stages
        M = files actually loaded to RAW
        K = total file attempts (loaded + skipped)
        E = errors encountered
```

### Critical Path Dependencies

**Main Load Success Path** (5 macros):
1. validate_control_table → check_idempotency → load_to_raw → load_to_refined → generate_run_summary

**Deduplication Path** (INCREMENTAL only, 2 macros):
- load_to_refined → deduplicate_raw
- load_to_refined → build_merge_condition

**Schema Evolution Path** (if enabled, 2 macros):
- load_to_raw → handle_schema_evolution → get_file_format

**Audit Path** (parallel, 4 macros):
- add_audit_entry, update_audit_entry, classify_error, redact_pii

---

## Execution Timeline (Typical Run)

```
00:00  load_files START
├─ 00:02  validate_control_table() [success]
├─ 00:05  mapping iteration start
│  ├─ 00:10  mapping_1: file_discovery + check_idempotency × 10 files
│  │  ├─ 00:20  load_to_raw() [file 1-5: 3s each, file 6-10: skip]
│  │  │  └─ handle_schema_evolution() [optional, +1s]
│  │  │  └─ get_file_format() [+0.1s]
│  │  └─ 01:30  load_to_refined() [INCREMENTAL mode]
│  │     └─ deduplicate_raw() [+2s]
│  │     └─ build_merge_condition() [+0.1s]
│  │
│  ├─ 02:00  mapping_2: [repeat for each mapping...]
│  └─ [parallel audit entries: add_audit_entry, update_audit_entry]
│
└─ 05:00  generate_run_summary()
└─ 05:02  load_files END

TOTAL: ~5 minutes for 5 mappings × 10 files × 50K rows/file
```

---

## Data Flow Through Macros

```
Config DB                    Macro Layer                        Snowflake Data Warehouse
─────────────────────────────────────────────────────────────────────────────────────────

config.file_load_control ─→ validate_control_table()
                             ↓
                          load_files()  ← main orchestrator
                             ↓
                      FOR EACH mapping:
                             ↓
                      check_idempotency() ────→ config.dbt_audit_log [READ]
                             ↓
                        [DECISION: LOAD or SKIP]
                             ↓
                        load_to_raw()  ────────→ @adls_stage [READ]
                             │                   raw.schema.raw_* [WRITE]
                             ├─→ get_file_format()
                             └─→ handle_schema_evolution() → config. INFER_SCHEMA
                             ↓
                        load_to_refined()  ────→ raw.schema.raw_* [READ]
                             │                   refined.schema.refined_* [WRITE]
                             ├─→ deduplicate_raw()  ┐
                             ├─→ build_merge_condition()  ├─ MERGE logic
                             └─→ [MERGE or INSERT]  ┘
                             ↓
                        add_audit_entry()  ────→ config.dbt_audit_log [WRITE]
                        update_audit_entry()
                        classify_error()  [optional]
                        redact_pii()  [optional]
                             ↓
                      generate_run_summary() ───→ config.dbt_run_summary [WRITE]
                             ↓
                      RETURN summary dict

[Final State]
config.dbt_audit_log → one entry per file
config.dbt_run_summary → one entry per run
raw.schema.raw_* → original data + metadata
refined.schema.refined_* → transformed data + metadata
```

