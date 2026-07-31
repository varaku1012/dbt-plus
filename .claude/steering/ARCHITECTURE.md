# dbt-plus Architecture Documentation

## System Overview

**dbt-plus** is a metadata-driven ADLS-to-Snowflake data ingestion framework that implements idempotent, auditable file loading outside the standard dbt DAG. The system uses dbt run-operation macros to orchestrate data movement through a two-zone architecture (RAW → Refined) with comprehensive audit logging.

**Project Scale:**
- ~6,400 lines of code
- 18 SQL macros organized in 3 architectural layers
- 11 Python test files with 56+ property-based tests
- Supports CSV, JSON, and Parquet file formats
- Metadata-driven configuration via control table

## Data Flow Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    ADLS (Azure Data Lake Storage)               │
│                         External Stage                          │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             │ COPY INTO (with metadata)
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                         RAW Zone                                │
│  - Schema inference from files                                  │
│  - Metadata columns: _load_ts, _source_file, _dbt_run_id,      │
│    _row_hash                                                    │
│  - Table naming: raw.<schema>.raw_<table_name>                 │
│  - Handles schema evolution (additive only)                     │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             │ MERGE or TRUNCATE+INSERT
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                       Refined Zone                              │
│  - Business-ready data with deduplication                       │
│  - Metadata columns: _insert_ts, _update_ts, _record_hash,     │
│    _source_raw_table, _is_current, _load_batch_id              │
│  - Table naming: refined.<schema>.refined_<table_name>         │
│  - FULL mode: Complete replacement                             │
│  - INCREMENTAL mode: MERGE with change detection               │
└─────────────────────────────────────────────────────────────────┘

                    Orchestrated by:
┌─────────────────────────────────────────────────────────────────┐
│                  Control & Audit System                         │
│  - config.file_load_control (30+ columns)                      │
│  - config.dbt_audit_log (25+ columns)                          │
│  - config.dbt_run_summary (13 columns)                         │
└─────────────────────────────────────────────────────────────────┘
```

## Macro Architecture (3-Layer Design)

### Layer 1: Orchestration (Entry Point)
**Macro:** `load_files.sql`
- **Purpose:** Main run-operation entry point
- **Responsibilities:**
  - Generate run_id with timestamp
  - Pre-flight validation (control table schema)
  - Query active mappings from control table
  - Process each mapping + file combination
  - Error handling and status tracking
  - Generate run summary
- **Invocation:** `dbt run-operation load_files --args '{dry_run: true}'`
- **Arguments:** dry_run, group, force_reload, max_files, warehouse, statement_timeout

### Layer 2: Zone Loading (Core Logic)
**Macros:** `load_to_raw.sql`, `load_to_refined.sql`

#### load_to_raw
- **Purpose:** Load files from ADLS stage to RAW zone
- **Key Operations:**
  - Ensure RAW schema exists
  - Create table with schema inference (CSV/Parquet) or VARIANT (JSON)
  - Add metadata columns (_load_ts, _source_file, _dbt_run_id, _row_hash)
  - Handle schema evolution (additive only)
  - Execute COPY INTO with metadata population
  - Return rows_loaded count
- **Requirements:** 4.1, 4.2, 9.3, 11.1
- **Properties:** P16 (RAW metadata), P27 (deterministic naming)

#### load_to_refined
- **Purpose:** Load data from RAW to Refined zone
- **Key Operations:**
  - Create Refined table (clone RAW structure)
  - Add Refined metadata columns
  - FULL mode: TRUNCATE + INSERT
  - INCREMENTAL mode: MERGE with deduplication
  - Delete detection (optional)
  - Return rows_inserted, rows_updated, rows_deleted
- **Requirements:** 10.2, 10.3, 12.1-12.7, 11.2
- **Properties:** P13 (FULL load), P14 (INCREMENTAL merge), P12 (delete detection)

### Layer 3: Utilities (Supporting Functions)

| Macro | Purpose | Key Logic |
|-------|---------|-----------|
| `check_idempotency.sql` | Determine if file should be loaded | 4-level decision: force_reload → load_once → audit log → NEW_LOAD |
| `deduplicate_raw.sql` | Handle duplicate keys in RAW batch | ROW_NUMBER() with LAST_WRITE_WINS or FIRST_WRITE_WINS |
| `build_merge_condition.sql` | Generate MERGE ON clause | Parse comma-delimited unique_key_columns, build AND condition |
| `get_file_format.sql` | Return FILE_FORMAT for COPY | Named format or inline definition with options |
| `handle_schema_evolution.sql` | Detect and apply schema changes | INFER_SCHEMA + ALTER TABLE ADD COLUMN (additive only) |
| `validate_control_table.sql` | Pre-flight validation | Check required columns, enum values, INCREMENTAL constraints |
| `generate_run_summary.sql` | Aggregate run statistics | Query audit log, write to dbt_run_summary table |

## Design Patterns (Strengths)

### Pattern 1: Metadata-Driven Configuration (9/10)
- **Implementation:** Control table (config.file_load_control) drives all load behavior
- **Benefits:**
  - No code changes for new data sources
  - Centralized configuration management
  - Supports 30+ configuration parameters per mapping
- **Example:**
```sql
SELECT
  stage_name, stage_path, source_file_pattern,
  load_mode, unique_key_columns, collision_handling_strategy
FROM config.file_load_control
WHERE is_active = TRUE
ORDER BY priority_order ASC
```

### Pattern 2: ETag-Based Idempotency (9/10)
- **Implementation:** MD5 hash of (file_path + file_size + file_last_modified)
- **Benefits:**
  - Automatic file version detection
  - Prevents duplicate loads
  - Supports force_reload override
- **Decision Cascade:**
```
1. force_reload == TRUE → FORCE_RELOAD (load anyway)
2. load_once == TRUE AND last_loaded_ts IS NOT NULL → SKIP_LOAD_ONCE
3. audit_log has SUCCESS for (file_path, etag_checksum) → SKIP_DUPLICATE
4. Otherwise → NEW_LOAD
```

### Pattern 3: Two-Zone Architecture (9/10)
- **RAW Zone:** Landing area with minimal transformation
  - Preserves source fidelity
  - Handles schema evolution
  - Stores file metadata
- **Refined Zone:** Business-ready data
  - Deduplication applied
  - Change tracking enabled
  - Delete detection (optional)

### Pattern 4: Comprehensive Audit Logging (8/10)
- **Granularity:** Per-file, per-zone tracking
- **Status Values:** IN_PROGRESS, SUCCESS, FAILED, SKIPPED
- **Metadata Captured:**
  - Execution timings (start, end, duration)
  - Row counts (read, inserted, updated, deleted)
  - Error details (type, message)
  - Idempotency decision
  - Skip reasons (ALREADY_LOADED, LOAD_ONCE_COMPLETED, FILE_NOT_FOUND)

### Pattern 5: Deterministic Naming (8/10)
- **RAW Tables:** `<database>.raw.<raw_schema>.raw_<target_table_name>`
- **Refined Tables:** `<database>.refined.<refined_schema>.refined_<target_table_name>`
- **Benefits:**
  - Predictable table discovery
  - Namespace isolation
  - Cross-zone traceability

## Integration Points

### ADLS (Azure Data Lake Storage)
- **Connection:** Snowflake external stage with storage integration
- **Authentication:** Prefer storage integration over SAS tokens
- **File Discovery:** LIST @stage_name WHERE metadata$filename LIKE pattern
- **Metadata Captured:**
  - metadata$filename
  - metadata$file_size
  - metadata$file_last_modified
- **Security:** Rotate SAS tokens every 24 hours if used

### Snowflake
- **Connections:** Environment variable-based credentials
- **Key Features Used:**
  - COPY INTO with metadata columns
  - MERGE for INCREMENTAL loads
  - INFER_SCHEMA for schema detection
  - RESULT_SCAN for row count extraction
  - ROW_NUMBER() OVER for deduplication
- **Session Management:** Use warehouse and statement_timeout parameters
- **Current Resilience:** 5.0/10 (needs improvement)

### dbt
- **Execution Model:** Run-operations (not standard dbt models)
- **Why:** File loading doesn't fit dbt's DAG paradigm
- **Integration:**
  - dbt_project.yml for project configuration
  - profiles.yml for Snowflake connection (git-ignored)
  - Seeds for initial control table data
  - Sources for audit log references
- **Testing:** Custom property-based tests in tests/property_tests/

## Critical Paths and Dependencies

### Macro Dependency Graph
```
load_files (orchestrator)
  ├─→ validate_control_table
  ├─→ check_idempotency
  │     └─→ [queries audit log]
  ├─→ load_to_raw
  │     ├─→ get_file_format
  │     └─→ handle_schema_evolution
  │           └─→ get_file_format
  └─→ load_to_refined
        ├─→ deduplicate_raw
        └─→ build_merge_condition
  └─→ generate_run_summary
```

### Critical Execution Path
1. **Pre-flight:** validate_control_table (MUST pass)
2. **Query:** Fetch active mappings ordered by priority_order
3. **Per Mapping:**
   - List files from stage
   - Per File:
     - Compute ETag
     - Check idempotency → SKIP or LOAD decision
     - If LOAD: RAW zone → Refined zone → Update audit log
4. **Post-flight:** generate_run_summary

### Critical Data Dependencies
- **Control Table:** MUST exist before any load operation
- **Audit Log:** MUST exist for idempotency checks
- **External Stage:** MUST be accessible before listing files
- **RAW/Refined Schemas:** Created on-demand with warning if missing

## Anti-Patterns and Technical Debt

### 1. Heavy Jinja Templating
- **Issue:** Complex logic embedded in SQL macros
- **Impact:** Difficult to unit test, debug, and maintain
- **Recommendation:** Consider Python-based orchestration for complex logic

### 2. No Orchestration/Logic Separation
- **Issue:** Business logic mixed with orchestration in load_files
- **Impact:** Hard to reuse individual operations
- **Recommendation:** Extract reusable functions for file processing

### 3. Missing Connection Resilience
- **Issues:**
  - No session keep-alive for long-running operations
  - No query timeout configuration
  - No automatic retry on transient failures
- **Current Score:** 5.0/10
- **Recommendation:** Implement exponential backoff retry logic

### 4. SQL Injection Risk
- **Issue:** String concatenation in file paths and table names
- **Severity:** 9/10 (CRITICAL)
- **Locations:**
  - file_path concatenation in COPY INTO
  - table_name concatenation in CREATE TABLE
- **Mitigation:** Add input validation for file patterns and table names

## Performance Considerations

### Query Patterns
- **No N+1 Queries:** Batch file processing per mapping
- **Efficient Deduplication:** Single window function pass
- **MERGE Optimization:** Hash-based change detection (_row_hash != _record_hash)

### Scaling Recommendations
1. **Add Clustering Key to Audit Log:**
   ```sql
   ALTER TABLE config.dbt_audit_log
   CLUSTER BY (run_id, created_ts);
   ```
2. **Partition Large RAW Tables:** Use _load_ts for automatic clustering
3. **Limit max_files:** Use --args '{max_files: 1000}' for large file sets
4. **Parallelize Mappings:** Process high-priority mappings in separate runs

## For AI Agents

### DO:
- ✅ **Preserve idempotency logic:** Never skip the 4-level decision cascade
- ✅ **Maintain audit logging:** Every load operation MUST create audit entries
- ✅ **Follow naming conventions:** Always use deterministic table naming
- ✅ **Validate inputs:** Check control table schema before processing
- ✅ **Use transactions:** Wrap multi-statement operations in transactions

### DON'T:
- ❌ **Break the two-zone architecture:** Never load directly to Refined
- ❌ **Skip schema validation:** Always call validate_control_table
- ❌ **Hardcode credentials:** Use environment variables or dbt profiles
- ❌ **Modify macro signatures:** Changing parameters breaks existing control table entries
- ❌ **Ignore error_type classification:** Use CONFIG, VALIDATION, RUNTIME, DATA

### Critical Rules to Preserve:
1. **Idempotency:** Same file (by ETag) never loaded twice (unless force_reload)
2. **Additive Schema Evolution:** Never drop columns or change types
3. **Audit Trail:** All load attempts recorded with status
4. **Deterministic Naming:** RAW/Refined table names must follow conventions
5. **Priority Ordering:** Process mappings by priority_order ASC

## Cross-References
- **Business Logic:** See [DOMAIN_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/DOMAIN_CONTEXT.md)
- **Database Schemas:** See [DATABASE_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/DATABASE_CONTEXT.md)
- **Testing Strategy:** See [TESTING_GUIDE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/TESTING_GUIDE.md)
- **Security Issues:** See [QUALITY_REPORT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/QUALITY_REPORT.md)
