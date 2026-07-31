# dbt-plus Codebase Guide

## Getting Started

### Prerequisites

**Required Software:**
- **Python 3.8+** (for dbt and testing)
- **dbt-core 1.5+** with dbt-snowflake adapter
- **Snowflake Account** with appropriate permissions
- **Azure Data Lake Storage** (ADLS) account with data files
- **Git** for version control

**Required Permissions (Snowflake):**
- CREATE/DROP DATABASE, SCHEMA, TABLE
- USAGE on external stage (pre-configured with storage integration)
- USAGE on warehouse
- SELECT/INSERT/UPDATE on config schema tables

### Installation Steps

**1. Clone Repository**
```bash
git clone <repository-url>
cd dbt-plus
```

**2. Create Python Virtual Environment**
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

**3. Install Dependencies**
```bash
pip install dbt-core dbt-snowflake
pip install pytest hypothesis snowflake-connector-python  # For testing
dbt deps  # Install dbt packages (dbt_utils)
```

**4. Configure Environment Variables**
```bash
export SNOWFLAKE_ACCOUNT="<YOUR_ACCOUNT>"
export SNOWFLAKE_USER="<YOUR_USER>"
export SNOWFLAKE_PASSWORD="<YOUR_PASSWORD>"
export SNOWFLAKE_ROLE="<YOUR_ROLE>"
export SNOWFLAKE_WAREHOUSE="<YOUR_WAREHOUSE>"
export SNOWFLAKE_DATABASE="<YOUR_DATABASE>"
```

**5. Create profiles.yml (Local Development)**
```bash
# Location: ~/.dbt/profiles.yml or project root
cat > profiles.yml << 'EOF'
dbt_adls_snowflake_loader:
  target: dev
  outputs:
    dev:
      type: snowflake
      account: "{{ env_var('SNOWFLAKE_ACCOUNT') }}"
      user: "{{ env_var('SNOWFLAKE_USER') }}"
      password: "{{ env_var('SNOWFLAKE_PASSWORD') }}"
      role: "{{ env_var('SNOWFLAKE_ROLE') }}"
      warehouse: "{{ env_var('SNOWFLAKE_WAREHOUSE') }}"
      database: "{{ env_var('SNOWFLAKE_DATABASE') }}"
      schema: config
      threads: 4
EOF
```

**IMPORTANT:** Add `profiles.yml` to `.gitignore` (already configured)

**6. Validate Connection**
```bash
dbt debug
# Expected output: "All checks passed!"
```

**7. Set Up Snowflake Infrastructure**
```sql
-- Run setup scripts (adjust paths as needed)
-- Note: setup/ directory may need to be created separately

-- Create external stage with storage integration
CREATE STAGE IF NOT EXISTS config.adls_stage
  URL = 'azure://<ADLS_ACCOUNT>.blob.core.windows.net/<CONTAINER>/'
  STORAGE_INTEGRATION = <STORAGE_INTEGRATION_NAME>;

-- Create file format objects
CREATE FILE FORMAT IF NOT EXISTS config.ff_csv
  TYPE = 'CSV'
  FIELD_DELIMITER = ','
  SKIP_HEADER = 1
  FIELD_OPTIONALLY_ENCLOSED_BY = '"'
  NULL_IF = ('NULL', '');

CREATE FILE FORMAT IF NOT EXISTS config.ff_json
  TYPE = 'JSON'
  STRIP_OUTER_ARRAY = TRUE;

CREATE FILE FORMAT IF NOT EXISTS config.ff_parquet
  TYPE = 'PARQUET';

-- Create schemas
CREATE SCHEMA IF NOT EXISTS config;
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS refined;
```

**8. Create Control and Audit Tables**
```sql
-- Control table
CREATE TABLE IF NOT EXISTS config.file_load_control (
  mapping_id NUMBER AUTOINCREMENT PRIMARY KEY,
  stage_name VARCHAR(200) NOT NULL,
  stage_path VARCHAR(500),
  source_file_pattern VARCHAR(500) NOT NULL,
  database_name VARCHAR(200) NOT NULL,
  raw_schema VARCHAR(200) NOT NULL,
  refined_schema VARCHAR(200) NOT NULL,
  target_table_name VARCHAR(200) NOT NULL,
  file_format VARCHAR(20) NOT NULL,
  file_format_options VARIANT,
  load_mode VARCHAR(20) NOT NULL,
  unique_key_columns VARCHAR(500),
  collision_handling_strategy VARCHAR(20) DEFAULT 'LAST_WRITE_WINS',
  allow_schema_evolution BOOLEAN DEFAULT TRUE,
  enable_delete_detection BOOLEAN DEFAULT FALSE,
  load_once BOOLEAN DEFAULT FALSE,
  last_loaded_ts TIMESTAMP_NTZ,
  etag_checksum VARCHAR(64),
  force_reload BOOLEAN DEFAULT FALSE,
  is_active BOOLEAN DEFAULT TRUE,
  priority_order NUMBER DEFAULT 100,
  dependency_tags VARCHAR(500),
  group_tags VARCHAR(500),
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
  updated_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Audit log table
CREATE TABLE IF NOT EXISTS config.dbt_audit_log (
  audit_id NUMBER AUTOINCREMENT PRIMARY KEY,
  run_id VARCHAR(200) NOT NULL,
  mapping_id NUMBER,
  source_file_pattern VARCHAR(500),
  file_path VARCHAR(1000),
  etag_checksum VARCHAR(64),
  target_table_name VARCHAR(200),
  zone VARCHAR(10),
  load_mode VARCHAR(20),
  execution_start_ts TIMESTAMP_NTZ,
  execution_end_ts TIMESTAMP_NTZ,
  execution_duration_seconds NUMBER,
  status VARCHAR(20),
  error_type VARCHAR(50),
  error_message VARCHAR(5000),
  skip_reason VARCHAR(100),
  idempotency_decision VARCHAR(50),
  rows_read NUMBER,
  rows_inserted NUMBER,
  rows_updated NUMBER,
  rows_deleted NUMBER,
  file_size_bytes NUMBER,
  file_last_modified TIMESTAMP_NTZ,
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

-- Run summary table
CREATE TABLE IF NOT EXISTS config.dbt_run_summary (
  summary_id NUMBER AUTOINCREMENT PRIMARY KEY,
  run_id VARCHAR(200) NOT NULL,
  run_start_ts TIMESTAMP_NTZ,
  run_end_ts TIMESTAMP_NTZ,
  execution_duration_seconds NUMBER,
  total_mappings NUMBER,
  success_count NUMBER,
  failed_count NUMBER,
  skipped_count NUMBER,
  total_rows_read NUMBER,
  total_rows_inserted NUMBER,
  total_rows_updated NUMBER,
  total_rows_deleted NUMBER,
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);
```

**9. Load Initial Control Table Data**
```bash
dbt seed --select initial_control_table
```

**10. Test Setup**
```bash
# Dry run to validate configuration
dbt run-operation load_files --args '{dry_run: true}'

# Expected output: "Control table validation: PASSED"
```

## Directory Structure

```
dbt-plus/
├── .claude/                          # AI agent steering context (this directory)
│   └── steering/                     # Comprehensive documentation
│       ├── ARCHITECTURE.md           # System design and patterns
│       ├── AI_CONTEXT.md             # Bootstrap guide for AI agents
│       ├── CODEBASE_GUIDE.md         # This file
│       ├── DOMAIN_CONTEXT.md         # Business rules catalog
│       ├── DATABASE_CONTEXT.md       # Schema and query patterns
│       ├── TESTING_GUIDE.md          # Testing strategy
│       └── QUALITY_REPORT.md         # Security and quality findings
│
├── macros/                           # dbt macros (SQL with Jinja)
│   ├── load_files.sql                # Main orchestrator (Layer 1)
│   ├── load_to_raw.sql               # RAW zone loading (Layer 2)
│   ├── load_to_refined.sql           # Refined zone loading (Layer 2)
│   ├── check_idempotency.sql         # Idempotency logic (Layer 3)
│   ├── deduplicate_raw.sql           # Collision handling (Layer 3)
│   ├── build_merge_condition.sql     # MERGE clause builder (Layer 3)
│   ├── get_file_format.sql           # FILE_FORMAT resolver (Layer 3)
│   ├── handle_schema_evolution.sql   # Schema evolution (Layer 3)
│   ├── validate_control_table.sql    # Pre-flight validation (Layer 3)
│   └── generate_run_summary.sql      # Run summary aggregation (Layer 3)
│
├── models/                           # dbt models (optional, not used for ingestion)
│   ├── raw/                          # RAW zone models
│   └── refined/                      # Refined zone models
│
├── seeds/                            # CSV seed data
│   └── initial_control_table.csv     # Control table sample mappings
│
├── tests/                            # Testing suite
│   └── property_tests/               # Hypothesis-based property tests
│       ├── test_idempotency_properties.py
│       ├── test_refined_zone_properties.py
│       ├── test_full_load_replacement_properties.py
│       ├── test_incremental_merge_semantics_properties.py
│       └── test_multi_column_unique_key_parsing_properties.py
│
├── dbt_project.yml                   # dbt project configuration
├── profiles.yml                      # Snowflake connection (git-ignored)
├── packages.yml                      # dbt package dependencies
├── .gitignore                        # Git ignore patterns
└── README.md                         # Project README
```

## Key Concepts

### 1. Control Table (Metadata-Driven Configuration)

**Purpose:** Centralized configuration for all data ingestion mappings

**Key Columns:**
| Column | Description | Example |
|--------|-------------|---------|
| `stage_name` | Snowflake external stage | `config.adls_stage` |
| `stage_path` | Subdirectory within stage | `sales/` |
| `source_file_pattern` | File pattern to match | `orders_*.csv` |
| `target_table_name` | Base table name | `orders` |
| `load_mode` | FULL or INCREMENTAL | `INCREMENTAL` |
| `unique_key_columns` | For INCREMENTAL dedup | `customer_id,order_date` |
| `collision_handling_strategy` | LAST_WRITE_WINS or FIRST_WRITE_WINS | `LAST_WRITE_WINS` |
| `allow_schema_evolution` | Auto-add new columns? | `TRUE` |
| `enable_delete_detection` | Mark missing records? | `FALSE` |
| `load_once` | Load only once? | `FALSE` |
| `force_reload` | Override idempotency? | `FALSE` |
| `is_active` | Process this mapping? | `TRUE` |
| `priority_order` | Processing order (ASC) | `10` |

**Composite Uniqueness Constraint:**
- (stage_name, stage_path, source_file_pattern, target_table_name, raw_schema, refined_schema) must be unique among active mappings

### 2. Audit Log (Comprehensive Tracking)

**Purpose:** Track every load operation with detailed metrics

**Key Columns:**
| Column | Description | Values |
|--------|-------------|--------|
| `run_id` | Unique run identifier | `load_files_prod_20250121_143022` |
| `status` | Load outcome | IN_PROGRESS, SUCCESS, FAILED, SKIPPED |
| `error_type` | Error classification | CONFIG, VALIDATION, RUNTIME, DATA |
| `error_message` | Failure details | Specific error text |
| `skip_reason` | Why skipped | ALREADY_LOADED, LOAD_ONCE_COMPLETED, FILE_NOT_FOUND |
| `idempotency_decision` | Idempotency result | FORCE_RELOAD, SKIP_LOAD_ONCE, SKIP_DUPLICATE, NEW_LOAD |
| `rows_read` | RAW zone rows | From COPY INTO |
| `rows_inserted` | Refined inserts | From MERGE |
| `rows_updated` | Refined updates | From MERGE |
| `rows_deleted` | Soft deletes | From delete detection |

**Query Examples:**
```sql
-- Failed loads in last run
SELECT file_path, error_type, error_message
FROM config.dbt_audit_log
WHERE run_id = '<RUN_ID>' AND status = 'FAILED';

-- Idempotency statistics
SELECT idempotency_decision, COUNT(*)
FROM config.dbt_audit_log
WHERE run_id = '<RUN_ID>'
GROUP BY idempotency_decision;
```

### 3. Zones (Two-Stage Architecture)

#### RAW Zone
- **Purpose:** Landing area for raw file data
- **Table Naming:** `<database>.raw.<raw_schema>.raw_<target_table_name>`
- **Example:** `analytics.raw.sales.raw_orders`
- **Schema:** Inferred from files + metadata columns
- **Metadata Columns:**
  - `_load_ts`: When data was loaded
  - `_source_file`: File path
  - `_dbt_run_id`: Run identifier
  - `_row_hash`: MD5 hash for change detection

#### Refined Zone
- **Purpose:** Business-ready data with deduplication
- **Table Naming:** `<database>.refined.<refined_schema>.refined_<target_table_name>`
- **Example:** `analytics.refined.sales.refined_orders`
- **Schema:** Cloned from RAW + additional metadata
- **Additional Metadata Columns:**
  - `_insert_ts`: When record first inserted
  - `_update_ts`: When record last updated
  - `_record_hash`: Hash of current record state
  - `_source_raw_table`: Source RAW table
  - `_is_current`: Boolean for delete detection
  - `_load_batch_id`: Run identifier for this batch

### 4. Load Modes

#### FULL (Complete Replacement)
**When to Use:**
- Snapshot data (complete state at point in time)
- Small tables where full replacement is efficient
- No unique key available for incremental logic

**Behavior:**
1. TRUNCATE Refined table
2. INSERT all records from current RAW batch
3. Set `_insert_ts = CURRENT_TIMESTAMP()`
4. No deduplication (assumes RAW batch is complete dataset)

**Example:** Daily reference data (country codes, product catalog)

#### INCREMENTAL (Merge/Upsert)
**When to Use:**
- Large tables with change-only data
- Unique key available for deduplication
- Need to track record history

**Behavior:**
1. Deduplicate RAW batch using collision_handling_strategy
2. MERGE into Refined on unique_key_columns
3. WHEN MATCHED AND hash differs: UPDATE with `_update_ts`
4. WHEN NOT MATCHED: INSERT with `_insert_ts`
5. If enable_delete_detection: Mark missing records as not current

**Example:** Transactional data (orders, events, clickstream)

### 5. Idempotency (Prevent Duplicate Loads)

**ETag Formula:**
```python
etag_string = file_path + '|' + file_size + '|' + file_last_modified
etag_checksum = MD5(etag_string)
```

**Decision Cascade:**
```
1. IF force_reload == TRUE → FORCE_RELOAD (always load)
2. ELSE IF load_once == TRUE AND last_loaded_ts IS NOT NULL → SKIP_LOAD_ONCE
3. ELSE IF audit_log has SUCCESS for (file_path, etag_checksum) → SKIP_DUPLICATE
4. ELSE → NEW_LOAD
```

**Practical Implications:**
- Same file (by content) never loaded twice unless force_reload
- File modification detected by ETag change → loads as NEW_LOAD
- Failed loads can be retried (only SUCCESS blocks duplicate)

## Common Operations

### Add a New Mapping

**1. Edit seeds/initial_control_table.csv**
```csv
stage_name,stage_path,source_file_pattern,...
config.adls_stage,new_data/,*.parquet,analytics,new_schema,new_schema,new_table,PARQUET,,INCREMENTAL,id,LAST_WRITE_WINS,TRUE,FALSE,FALSE,,,FALSE,TRUE,50,,daily,2025-01-21 10:00:00,2025-01-21 10:00:00
```

**2. Reload Seed**
```bash
dbt seed --select initial_control_table
```

**3. Validate**
```bash
dbt run-operation load_files --args '{dry_run: true}'
```

**4. Execute**
```bash
dbt run-operation load_files --args '{group: "daily"}'
```

### Update Existing Mapping

**Option 1: Update Control Table Directly (Recommended)**
```sql
UPDATE config.file_load_control
SET allow_schema_evolution = TRUE,
    enable_delete_detection = TRUE,
    updated_ts = CURRENT_TIMESTAMP()
WHERE mapping_id = 5;
```

**Option 2: Edit Seed and Reload (Overwrites All)**
```bash
# Edit seeds/initial_control_table.csv
dbt seed --select initial_control_table --full-refresh
```

### Deactivate a Mapping

```sql
UPDATE config.file_load_control
SET is_active = FALSE,
    updated_ts = CURRENT_TIMESTAMP()
WHERE mapping_id = 5;
```

### Monitor Load Progress

**Real-Time Monitoring:**
```sql
-- In-progress loads
SELECT
  run_id, file_path, target_table_name, status,
  execution_start_ts,
  DATEDIFF(SECOND, execution_start_ts, CURRENT_TIMESTAMP()) AS elapsed_seconds
FROM config.dbt_audit_log
WHERE status = 'IN_PROGRESS'
ORDER BY execution_start_ts DESC;
```

**Run Summary:**
```sql
SELECT * FROM config.dbt_run_summary
ORDER BY run_start_ts DESC
LIMIT 10;
```

### Troubleshoot Failed Loads

**1. Identify Failures**
```sql
SELECT
  file_path, target_table_name,
  error_type, error_message,
  execution_start_ts
FROM config.dbt_audit_log
WHERE status = 'FAILED'
  AND run_id = '<RUN_ID>'
ORDER BY execution_start_ts;
```

**2. Common Error Types and Fixes**

| Error Type | Common Causes | Fix |
|------------|---------------|-----|
| CONFIG | Missing unique_key_columns for INCREMENTAL | Update control table |
| VALIDATION | Schema mismatch, missing schema | Create schema or enable allow_schema_evolution |
| RUNTIME | Connection timeout, warehouse suspended | Check Snowflake status, increase timeout |
| DATA | Malformed file, constraint violation | Fix source data or adjust file_format_options |

**3. Retry Failed Load**
```bash
# Fix issue first, then:
dbt run-operation load_files --args '{force_reload: true}'
```

### Handle Schema Changes

**Scenario: New column added to source file**

**If allow_schema_evolution = TRUE:**
- Automatic: Next load adds column to RAW and Refined tables
- No action needed

**If allow_schema_evolution = FALSE:**
```sql
-- Error: "Schema drift detected and allow_schema_evolution is FALSE"

-- Option 1: Enable schema evolution
UPDATE config.file_load_control
SET allow_schema_evolution = TRUE
WHERE mapping_id = 5;

-- Option 2: Manually add column
ALTER TABLE analytics.raw.sales.raw_orders
ADD COLUMN new_column VARCHAR(100);

ALTER TABLE analytics.refined.sales.refined_orders
ADD COLUMN new_column VARCHAR(100);
```

**Scenario: Column type changed (BREAKING)**
```sql
-- Always fails regardless of allow_schema_evolution flag
-- Solution: Create new mapping with different target_table_name

INSERT INTO config.file_load_control (...)
VALUES (..., 'orders_v2', ...);
```

## Testing Guidelines

### Run Property Tests

**All Tests:**
```bash
pytest tests/property_tests/ -v
```

**Specific Test File:**
```bash
pytest tests/property_tests/test_idempotency_properties.py -v
```

**Single Test Function:**
```bash
pytest tests/property_tests/test_idempotency_properties.py::test_property_1_force_reload_overrides_all -v
```

### Run dbt Tests (if defined)

```bash
dbt test
```

### Add New Property Test

**1. Create test file in tests/property_tests/**
```python
import pytest
from hypothesis import given, settings, strategies as st

@given(st.integers())
@settings(max_examples=100, deadline=None)
def test_new_property(snowflake_connection, value):
    # Test logic here
    assert value >= 0
```

**2. Run test**
```bash
pytest tests/property_tests/test_new_property.py -v
```

## For AI Agents

### DO:
- ✅ **Validate before execution:** Always run dry_run first
- ✅ **Use descriptive run_ids:** Include environment and timestamp
- ✅ **Monitor audit logs:** Check for FAILED status after runs
- ✅ **Test schema changes:** Use allow_schema_evolution = TRUE in dev
- ✅ **Document new mappings:** Add comments to control table updates

### DON'T:
- ❌ **Commit profiles.yml:** Credentials must stay local
- ❌ **Hardcode table names:** Use deterministic naming from control table
- ❌ **Skip dry_run:** Always validate before production runs
- ❌ **Delete audit entries:** Preserve historical records
- ❌ **Mix load modes:** FULL and INCREMENTAL have different semantics

## Cross-References
- **Architecture:** [ARCHITECTURE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/ARCHITECTURE.md)
- **AI Bootstrap:** [AI_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/AI_CONTEXT.md)
- **Business Rules:** [DOMAIN_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/DOMAIN_CONTEXT.md)
- **Database Schemas:** [DATABASE_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/DATABASE_CONTEXT.md)
- **Testing Guide:** [TESTING_GUIDE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/TESTING_GUIDE.md)
- **Quality Report:** [QUALITY_REPORT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/QUALITY_REPORT.md)
