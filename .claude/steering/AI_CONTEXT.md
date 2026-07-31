# AI Context: dbt-plus Project Bootstrap

## Project Summary

**dbt-plus** is a metadata-driven data ingestion framework that loads files from Azure Data Lake Storage (ADLS) into Snowflake using dbt run-operations. Think of it as a "configuration-over-code" file loader with strong guarantees around idempotency, auditability, and data quality.

**What It Does:**
- Reads CSV, JSON, and Parquet files from ADLS external stage
- Loads data through two zones: RAW (landing) → Refined (business-ready)
- Prevents duplicate loads using file metadata (ETag-based idempotency)
- Tracks every load operation in comprehensive audit logs
- Handles schema evolution (additive changes only)
- Supports FULL (replace) and INCREMENTAL (merge) load modes

**How It Works:**
1. Configuration lives in `config.file_load_control` table (30+ columns per mapping)
2. Run `dbt run-operation load_files` to process active mappings
3. For each file: check idempotency → load to RAW → merge to Refined → audit
4. Results stored in `config.dbt_audit_log` and `config.dbt_run_summary`

**Key Metrics:**
- ~6,400 lines of code
- 18 SQL macros in 3 architectural layers
- 56+ property-based tests with hypothesis framework
- Supports 12 sample mappings across diverse data sources

## Quick Start: Key Files to Understand First

### 1. Control Table Configuration (Start Here)
**File:** `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/seeds/initial_control_table.csv`
- **Purpose:** Defines all data ingestion mappings
- **Key Columns:**
  - `stage_name`, `stage_path`, `source_file_pattern` → Where to find files
  - `load_mode` → FULL or INCREMENTAL
  - `unique_key_columns` → For INCREMENTAL deduplication
  - `allow_schema_evolution` → Auto-add new columns?
  - `enable_delete_detection` → Mark missing records as not current?

**Example Mapping:**
```csv
stage_name: config.adls_stage
stage_path: sales/
source_file_pattern: orders_*.csv
load_mode: INCREMENTAL
unique_key_columns: customer_id,order_date
collision_handling_strategy: LAST_WRITE_WINS
allow_schema_evolution: TRUE
```

### 2. Main Orchestrator (Core Logic)
**File:** `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/load_files.sql`
- **Purpose:** Entry point for all load operations
- **Key Sections:**
  - Lines 36-53: Generate run_id and log configuration
  - Lines 76-84: Validate control table schema
  - Lines 100-140: Query active mappings
  - Lines 152-440: Process each mapping/file combination
  - Lines 449: Generate run summary

**How to Read:**
1. Start with STEP comments (lines 32-443)
2. Follow the for-loop structure (mappings → files)
3. Note the idempotency check (line 241-293)
4. Understand success/failure audit updates (lines 295-434)

### 3. Idempotency Logic (Critical)
**File:** `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/check_idempotency.sql`
- **Purpose:** 4-level decision tree to prevent duplicate loads
- **Decision Flow:**
```
1. force_reload == TRUE? → FORCE_RELOAD (load anyway)
2. load_once == TRUE AND last_loaded_ts NOT NULL? → SKIP_LOAD_ONCE
3. audit_log has SUCCESS for (file_path, etag_checksum)? → SKIP_DUPLICATE
4. Otherwise → NEW_LOAD
```
- **Key Insight:** ETag = MD5(file_path + file_size + file_last_modified)
- **Why It Matters:** Core guarantee that same file version never loaded twice

### 4. Zone Loading Macros (Data Movement)
**Files:**
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/load_to_raw.sql`
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/load_to_refined.sql`

**load_to_raw Key Operations:**
- Schema inference from files (INFER_SCHEMA for CSV/Parquet, VARIANT for JSON)
- Add metadata columns: `_load_ts`, `_source_file`, `_dbt_run_id`, `_row_hash`
- COPY INTO with ON_ERROR = ABORT_STATEMENT
- Return rows_loaded count

**load_to_refined Key Operations:**
- FULL mode: TRUNCATE + INSERT all records
- INCREMENTAL mode: MERGE with deduplication + change detection
- Delete detection: UPDATE _is_current = FALSE for missing records
- Add metadata: `_insert_ts`, `_update_ts`, `_record_hash`, `_is_current`

### 5. Property Tests (How to Verify Behavior)
**File:** `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/tests/property_tests/test_idempotency_properties.py`
- **Purpose:** Hypothesis-based tests for correctness properties
- **Key Test:**
  - `test_property_1_idempotent_file_loading_existing_success`: Same file should skip
  - `test_property_1_force_reload_overrides_all`: force_reload bypasses idempotency
- **Run:** `pytest tests/property_tests/test_idempotency_properties.py -v`

## Common Tasks and How to Do Them

### Task 1: Add a New Data Source Mapping
**Steps:**
1. Add row to `seeds/initial_control_table.csv` with:
   - Unique combination of (stage_name, stage_path, source_file_pattern, target_table_name)
   - Appropriate load_mode (FULL or INCREMENTAL)
   - If INCREMENTAL: specify unique_key_columns
   - Set is_active = TRUE, priority_order = <number>
2. Run `dbt seed --select initial_control_table` to update control table
3. Test: `dbt run-operation load_files --args '{dry_run: true}'`
4. Execute: `dbt run-operation load_files`

**Example:**
```csv
config.adls_stage,products/,inventory_*.csv,analytics,products,products,inventory,CSV,,INCREMENTAL,product_id,LAST_WRITE_WINS,TRUE,FALSE,FALSE,,,FALSE,TRUE,50,,daily,2025-01-21 10:00:00,2025-01-21 10:00:00
```

### Task 2: Troubleshoot a Failed Load
**Steps:**
1. Query audit log for the run_id:
   ```sql
   SELECT * FROM config.dbt_audit_log
   WHERE run_id = 'load_files_prod_20250121_143022'
   AND status = 'FAILED'
   ORDER BY execution_start_ts;
   ```
2. Check error details:
   - `error_type`: CONFIG, VALIDATION, RUNTIME, or DATA
   - `error_message`: Specific failure reason
   - `skip_reason`: If SKIPPED instead of FAILED
3. Common Fixes:
   - **Missing schema:** `CREATE SCHEMA IF NOT EXISTS raw.<schema_name>`
   - **Schema mismatch:** Set `allow_schema_evolution = TRUE` or fix source data
   - **File not found:** Verify stage_path and source_file_pattern
   - **INCREMENTAL without unique_key:** Add unique_key_columns to control table

### Task 3: Force Reload a Previously Loaded File
**Option 1: Mapping-Level (All Files)**
```sql
UPDATE config.file_load_control
SET force_reload = TRUE
WHERE mapping_id = 5;

-- Run load
dbt run-operation load_files

-- Reset flag
UPDATE config.file_load_control
SET force_reload = FALSE
WHERE mapping_id = 5;
```

**Option 2: Run-Level (Single Execution)**
```bash
dbt run-operation load_files --args '{force_reload: true}'
```

### Task 4: Handle Schema Evolution
**Scenario:** Source file adds new column `discount_amount`

**If allow_schema_evolution = TRUE:**
- System automatically adds column to RAW and Refined tables
- New loads include the column
- Existing records have NULL for new column

**If allow_schema_evolution = FALSE:**
- Load fails with error: "Schema drift detected and allow_schema_evolution is FALSE"
- Fix: Update control table or manually add column

**Breaking Changes (Always Fail):**
- Column type changes (e.g., VARCHAR → INTEGER)
- Column deletions
- Fix: Create new mapping with different target_table_name

### Task 5: Debug Idempotency Issues
**Symptom:** File not loading even though it should

**Diagnosis:**
```sql
-- Check audit log for this file
SELECT
  file_path, etag_checksum, status,
  idempotency_decision, execution_start_ts
FROM config.dbt_audit_log
WHERE file_path LIKE '%myfile.csv%'
ORDER BY created_ts DESC;

-- Check control table flags
SELECT
  mapping_id, load_once, last_loaded_ts, force_reload
FROM config.file_load_control
WHERE target_table_name = 'mytable';
```

**Common Causes:**
- `load_once = TRUE` and `last_loaded_ts` is set → File will always skip
- ETag matches existing SUCCESS entry → File already loaded (use force_reload)
- File modified but ETag not changed → Snowflake metadata not updated

## DO/DON'T Guidelines for AI Agents

### Critical DOs:
✅ **DO preserve idempotency guarantees**
- Never bypass check_idempotency logic
- Always compute ETag from file metadata
- Respect force_reload, load_once flags

✅ **DO maintain audit trail completeness**
- Create audit entry before load (status = IN_PROGRESS)
- Update with SUCCESS/FAILED after load
- Include error_type and error_message on failure
- Generate run_summary at end

✅ **DO follow deterministic naming**
- RAW: `<database>.raw.<raw_schema>.raw_<target_table_name>`
- Refined: `<database>.refined.<refined_schema>.refined_<target_table_name>`
- Never deviate from this pattern

✅ **DO validate before executing**
- Call validate_control_table before processing mappings
- Check that required schemas exist
- Verify INCREMENTAL mappings have unique_key_columns

✅ **DO respect load mode semantics**
- FULL: TRUNCATE + INSERT (complete replacement)
- INCREMENTAL: MERGE with deduplication (upsert pattern)
- Never mix behaviors

### Critical DON'Ts:
❌ **DON'T skip the two-zone architecture**
- Never load directly from ADLS to Refined
- RAW zone is mandatory for all file types
- Refined zone applies business logic

❌ **DON'T break schema evolution rules**
- Only additive changes allowed (ADD COLUMN)
- Never ALTER COLUMN type or DROP COLUMN
- Type changes require new mapping

❌ **DON'T modify macro signatures**
- Changing parameter order/names breaks control table
- Add optional parameters at end with defaults
- Deprecate gracefully with warnings

❌ **DON'T hardcode connection details**
- Use environment variables: SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, etc.
- Use dbt profiles.yml (git-ignored)
- Never commit credentials to git

❌ **DON'T ignore error classification**
- CONFIG: Control table misconfiguration
- VALIDATION: Schema or data validation failure
- RUNTIME: Infrastructure or connection issues
- DATA: Source data quality problems
- Proper classification enables targeted remediation

## Critical Business Rules to Preserve

### 1. Idempotency Cascade (Priority Order)
```
1. force_reload (highest priority)
2. load_once flag
3. audit log check (SUCCESS entry)
4. NEW_LOAD (default)
```
**Why:** Ensures deterministic behavior across retry scenarios

### 2. ETag Computation Formula
```python
etag_string = file_path + '|' + file_size + '|' + file_last_modified
etag_checksum = MD5(etag_string)
```
**Why:** Detects file modifications without reading content

### 3. Collision Handling Strategies
- **LAST_WRITE_WINS:** Keep record with MAX(_load_ts) per unique key
- **FIRST_WRITE_WINS:** Keep record with MIN(_load_ts) per unique key
**Why:** Deterministic deduplication within same batch

### 4. Delete Detection Behavior
- Only applies when `enable_delete_detection = TRUE`
- Scope: Limited to current mapping's unique keys
- Action: UPDATE _is_current = FALSE (soft delete)
- Never physically deletes records
**Why:** Preserves audit trail for regulatory compliance

### 5. Schema Evolution Constraints
- **Allowed:** ADD COLUMN with any data type
- **Forbidden:** ALTER COLUMN type, DROP COLUMN, RENAME COLUMN
- **Detection:** INFER_SCHEMA compares file vs table
- **Enforcement:** Fail on breaking changes regardless of allow_schema_evolution flag
**Why:** Prevents data loss and downstream breakage

### 6. Audit Log Immutability
- Audit entries created with status = IN_PROGRESS
- Updated to SUCCESS/FAILED/SKIPPED once
- Never deleted (only for test cleanup)
**Why:** Complete historical record for debugging and compliance

### 7. Priority-Based Processing
- Mappings processed in `priority_order ASC, mapping_id ASC`
- Lower numbers = higher priority (priority_order = 10 before 20)
- Use for dependency ordering (e.g., reference data first)
**Why:** Ensures dependent loads happen in correct sequence

## Learning Path for New AI Agents

### Phase 1: Understanding the Flow (30 minutes)
1. Read this AI_CONTEXT.md completely
2. Trace load_files.sql execution flow (follow STEP comments)
3. Examine 3 sample mappings in initial_control_table.csv
4. Review check_idempotency.sql decision tree

### Phase 2: Component Deep Dive (2 hours)
1. Study load_to_raw.sql (schema inference, COPY INTO)
2. Study load_to_refined.sql (FULL vs INCREMENTAL modes)
3. Understand deduplicate_raw.sql (collision handling)
4. Read handle_schema_evolution.sql (INFER_SCHEMA usage)

### Phase 3: Validation and Testing (1 hour)
1. Run property tests: `pytest tests/property_tests/ -v`
2. Understand hypothesis strategies in test_idempotency_properties.py
3. Review validate_control_table.sql validation logic

### Phase 4: Hands-On Practice (Recommended)
1. Add a test mapping to control table
2. Run dry_run: `dbt run-operation load_files --args '{dry_run: true}'`
3. Query audit log to see results
4. Force reload a file and observe idempotency behavior

## Quick Reference: File Locations

**Core Macros:**
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/load_files.sql` - Main orchestrator
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/check_idempotency.sql` - Idempotency logic
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/load_to_raw.sql` - RAW zone loading
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/load_to_refined.sql` - Refined zone loading

**Utilities:**
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/deduplicate_raw.sql` - Collision handling
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/build_merge_condition.sql` - MERGE clause builder
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/get_file_format.sql` - FILE_FORMAT resolver
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/handle_schema_evolution.sql` - Schema evolution
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/validate_control_table.sql` - Pre-flight validation
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/macros/generate_run_summary.sql` - Run summary

**Configuration:**
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/seeds/initial_control_table.csv` - Control table data
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/dbt_project.yml` - dbt configuration

**Tests:**
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/tests/property_tests/test_idempotency_properties.py` - Idempotency tests
- `/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/tests/property_tests/test_refined_zone_properties.py` - Refined zone tests

## Cross-References
- **Architecture Details:** [ARCHITECTURE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/ARCHITECTURE.md)
- **Business Rules:** [DOMAIN_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/DOMAIN_CONTEXT.md)
- **Database Schemas:** [DATABASE_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/DATABASE_CONTEXT.md)
- **Developer Onboarding:** [CODEBASE_GUIDE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/CODEBASE_GUIDE.md)
- **Testing Guide:** [TESTING_GUIDE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/TESTING_GUIDE.md)
- **Security and Quality:** [QUALITY_REPORT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/QUALITY_REPORT.md)
