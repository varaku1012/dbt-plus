# Design Document

## Overview

This design document outlines the architecture for a DBT-based data ingestion system that dynamically loads files from Azure Data Lake Storage (ADLS) into Snowflake. The system is implemented as a **dbt run-operation macro** (not dbt-managed models) that operates outside the standard dbt DAG, using a metadata-driven control table to orchestrate idempotent, auditable, and secure file loading.

The solution uses deterministic naming conventions for RAW and Refined zone tables, comprehensive audit logging with idempotency tracking via etag/checksum, and flexible configuration for file formats, load modes, and schema evolution. A future option exists to auto-generate static dbt models from the control table if per-table lineage and dbt tests are required.

## Architecture

### Architectural Stance

**Ingestion as Run-Operation**:
- Ingestion is implemented as a dbt macro invoked via `dbt run-operation load_files`
- The macro loops over the control table and issues COPY INTO and MERGE statements directly
- No per-table dbt models, lineage, or tests are created as part of the standard dbt DAG
- Downstream dbt models can reference stable RAW table names via dbt `ref()` or `source()`

**Optional Codegen for Lineage**:
- A future codegen step can emit static dbt models per control table entry
- This would restore per-table lineage, tests, and `--select` capabilities
- The codegen approach is documented but not implemented in the initial design

### High-Level Architecture

```
┌──────────────────────────────────────────────────────────┐
│                    Azure ADLS                            │
│  ┌────────────┐  ┌────────────┐  ┌────────────┐        │
│  │ CSV Files  │  │ JSON Files │  │Parquet Files│        │
│  └────────────┘  └────────────┘  └────────────┘        │
└──────────────────────┬───────────────────────────────────┘
                       │
                       │ External Stage (Storage Integration / SAS / SP)
                       ▼
┌──────────────────────────────────────────────────────────────────┐
│                    Snowflake Data Warehouse                      │
│                                                                  │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │              Control & Metadata Layer                      │ │
│  │  ┌──────────────────────┐  ┌──────────────────────────┐  │ │
│  │  │ file_load_control    │  │ dbt_audit_log            │  │ │
│  │  │ - stage/path/schema  │  │ - file_path/etag         │  │ │
│  │  │ - load_mode/format   │  │ - idempotency tracking   │  │ │
│  │  │ - unique_key/options │  │ - error classification   │  │ │
│  │  └──────────────────────┘  └──────────────────────────┘  │ │
│  │  ┌──────────────────────┐                                 │ │
│  │  │ dbt_run_summary      │                                 │ │
│  │  │ - run-level metrics  │                                 │ │
│  │  └──────────────────────┘                                 │ │
│  └────────────────────────────────────────────────────────────┘ │
│                              │                                   │
│                              │ dbt run-operation load_files      │
│                              ▼                                   │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │                    RAW Zone                                │ │
│  │  raw.<schema>.raw_<target>                                 │ │
│  │  - Data loaded as-is from files                            │ │
│  │  - Metadata: _load_ts, _source_file, _dbt_run_id, _row_hash│ │
│  │  - Idempotent: skip if (file_path, etag) already SUCCESS  │ │
│  └────────────────────┬───────────────────────────────────────┘ │
│                       │                                          │
│                       │ MERGE/INSERT (FULL or INCREMENTAL)       │
│                       ▼                                          │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │                  Refined Zone                              │ │
│  │  refined.<schema>.refined_<target>                         │ │
│  │  - FULL: truncate + insert                                 │ │
│  │  - INCREMENTAL: merge on unique_key_columns                │ │
│  │  - Metadata: _insert_ts, _update_ts, _record_hash,        │ │
│  │              _source_raw_table, _is_current                │ │
│  └────────────────────────────────────────────────────────────┘ │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
```

### Data Flow

1. **Pre-Run Validation** (optional dry-run mode):
   - Validate credentials and external stage connectivity
   - Validate control table schema and mappings
   - List files from stage without loading

2. **Control Table Query**:
   - Retrieve active mappings ordered by priority_order, then mapping_id
   - Filter by group_tags if specified in run-operation args

3. **File Discovery & Idempotency Check**:
   - For each mapping, list files matching source_file_pattern from stage
   - Compute etag/checksum from metadata$filename + size + last_modified
   - Check audit log for (file_path, etag_checksum) with status='SUCCESS'
   - Skip if already loaded (unless force_reload=true or load_once logic applies)

4. **RAW Zone Load**:
   - Execute COPY INTO raw.<schema>.raw_<target> with file format options
   - Add metadata columns (_load_ts, _source_file, _dbt_run_id, _row_hash)
   - Create one audit log entry per file (not per pattern) for lineage
   - Handle schema evolution based on allow_schema_evolution flag

5. **Refined Zone Load**:
   - FULL mode: TRUNCATE + INSERT from RAW
   - INCREMENTAL mode: MERGE on unique_key_columns with collision handling
   - Apply delete detection if enable_delete_detection=true
   - Update metadata (_insert_ts, _update_ts, _record_hash, _is_current)

6. **Post-Run Summary**:
   - Aggregate audit log entries for current run_id
   - Write summary to config.dbt_run_summary table
   - Output summary to dbt log

## Components and Interfaces

### 1. External Stage Configuration

**Purpose**: Securely connect Snowflake to ADLS

**Preferred Approach**: Snowflake Storage Integration
```sql
-- Create storage integration (one-time setup by ACCOUNTADMIN)
CREATE STORAGE INTEGRATION adls_integration
  TYPE = EXTERNAL_STAGE
  STORAGE_PROVIDER = AZURE
  ENABLED = TRUE
  AZURE_TENANT_ID = '<tenant_id>'
  STORAGE_ALLOWED_LOCATIONS = ('azure://<account>.blob.core.windows.net/<container>/');

-- Grant usage to dbt role
GRANT USAGE ON INTEGRATION adls_integration TO ROLE dbt_role;

-- Create external stage using storage integration
CREATE OR REPLACE STAGE config.adls_stage
  URL = 'azure://<account>.blob.core.windows.net/<container>/<path>'
  STORAGE_INTEGRATION = adls_integration;
```

**Alternative: SAS Token** (short-lived, path-scoped, with rotation):
```sql
CREATE OR REPLACE STAGE config.adls_stage
  URL = 'azure://<account>.blob.core.windows.net/<container>/<path>'
  CREDENTIALS = (AZURE_SAS_TOKEN = '<short_lived_token>');
```

**Alternative: Service Principal**:
```sql
CREATE OR REPLACE STAGE config.adls_stage
  URL = 'azure://<account>.blob.core.windows.net/<container>/<path>'
  CREDENTIALS = (
    AZURE_CLIENT_ID = '<client_id>'
    AZURE_CLIENT_SECRET = '<client_secret>'
    AZURE_TENANT_ID = '<tenant_id>'
  );
```

**Security Requirements**:
- Credentials stored in dbt Cloud environment variables or Snowflake secrets
- SAS tokens: max 24 hours, path-scoped, rotation with overlap
- Service principals: least-privilege permissions (read-only on container)
- No credentials embedded in SQL or dbt artifacts

### 2. Enhanced Control Table

**Purpose**: Comprehensive metadata-driven configuration for file-to-table mappings

**Schema**:
```sql
CREATE TABLE config.file_load_control (
  -- Identity
  mapping_id INTEGER AUTOINCREMENT PRIMARY KEY,
  
  -- Source configuration
  stage_name VARCHAR(200) NOT NULL,
  stage_path VARCHAR(500),  -- Optional subdirectory within stage
  source_file_pattern VARCHAR(500) NOT NULL,  -- e.g., 'sales_*.csv' or 'data/orders.parquet'
  
  -- Target configuration
  database_name VARCHAR(200) NOT NULL DEFAULT CURRENT_DATABASE(),
  raw_schema VARCHAR(200) NOT NULL,
  refined_schema VARCHAR(200) NOT NULL,
  target_table_name VARCHAR(200) NOT NULL,
  
  -- File format
  file_format VARCHAR(20) NOT NULL CHECK (file_format IN ('CSV', 'JSON', 'PARQUET')),
  file_format_options VARIANT,  -- JSON: {delimiter: '|', quote: '"', escape: '\\', null_if: ['NULL', '']}
  
  -- Load configuration
  load_mode VARCHAR(20) NOT NULL CHECK (load_mode IN ('FULL', 'INCREMENTAL')),
  unique_key_columns VARCHAR(500),  -- Comma-delimited for INCREMENTAL, e.g., 'customer_id,order_date'
  collision_handling_strategy VARCHAR(20) DEFAULT 'LAST_WRITE_WINS' CHECK (collision_handling_strategy IN ('LAST_WRITE_WINS', 'FIRST_WRITE_WINS')),
  
  -- Schema evolution
  allow_schema_evolution BOOLEAN DEFAULT TRUE,
  
  -- Incremental options
  enable_delete_detection BOOLEAN DEFAULT FALSE,
  
  -- Idempotency
  load_once BOOLEAN DEFAULT FALSE,
  last_loaded_ts TIMESTAMP_NTZ,
  etag_checksum VARCHAR(64),
  force_reload BOOLEAN DEFAULT FALSE,
  
  -- Orchestration
  is_active BOOLEAN DEFAULT TRUE,
  priority_order INTEGER DEFAULT 100,
  dependency_tags VARCHAR(500),  -- Optional: comma-delimited for custom orchestration
  group_tags VARCHAR(500),  -- Optional: for selective execution (e.g., 'daily', 'hourly')
  
  -- Audit
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
  updated_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
  
  -- Uniqueness constraint
  CONSTRAINT uq_mapping UNIQUE (stage_name, stage_path, source_file_pattern, target_table_name, raw_schema, refined_schema)
);
```

**Validation Rules**:
- INCREMENTAL mode requires non-null unique_key_columns
- load_mode and file_format enforced by CHECK constraints
- Composite unique constraint prevents duplicate mappings while allowing multi-target fan-out

### 3. Audit Log Table

**Purpose**: Track all load operations with idempotency tracking and error classification

**Schema**:
```sql
CREATE TABLE config.dbt_audit_log (
  -- Identity
  audit_id INTEGER AUTOINCREMENT PRIMARY KEY,
  
  -- Run context
  run_id VARCHAR(200) NOT NULL,  -- Format: <pipeline>_<env>_<timestamp>
  mapping_id INTEGER,
  
  -- File identification
  file_path VARCHAR(1000) NOT NULL,
  etag_checksum VARCHAR(64) NOT NULL,
  
  -- Target
  target_table_name VARCHAR(200),
  zone VARCHAR(20),  -- RAW, REFINED
  
  -- Load configuration
  load_mode VARCHAR(20),
  
  -- Execution timing
  execution_start_ts TIMESTAMP_NTZ,
  execution_end_ts TIMESTAMP_NTZ,
  execution_duration_seconds NUMBER(10,2),
  
  -- Data metrics
  rows_read INTEGER,
  rows_inserted INTEGER,
  rows_updated INTEGER,
  rows_deleted INTEGER,
  
  -- Status
  status VARCHAR(20) NOT NULL,  -- SUCCESS, FAILED, SKIPPED
  skip_reason VARCHAR(200),  -- FILE_NOT_FOUND, ALREADY_LOADED, LOAD_ONCE_COMPLETED
  idempotency_decision VARCHAR(50),  -- SKIP_DUPLICATE, SKIP_LOAD_ONCE, FORCE_RELOAD, NEW_LOAD
  
  -- Error details
  error_code VARCHAR(50),
  error_type VARCHAR(50),  -- CONFIG, VALIDATION, RUNTIME, DATA
  error_message VARCHAR(5000),  -- PII-redacted
  
  -- Audit
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
  
  -- Partial unique constraint for idempotency
  CONSTRAINT uq_success_load UNIQUE (file_path, etag_checksum) WHERE status = 'SUCCESS'
);

-- Note: Snowflake doesn't support partial unique constraints directly
-- Implement via trigger or application logic to prevent duplicate SUCCESS entries
```

**Audit Entry Per File**:
- When a pattern matches multiple files, create one audit entry per file
- This enables file-level lineage and idempotency tracking
- The source_file_pattern is stored in the mapping, individual file_path in audit log

### 4. Run Summary Table

**Purpose**: Aggregate run-level metrics for observability

**Schema**:
```sql
CREATE TABLE config.dbt_run_summary (
  summary_id INTEGER AUTOINCREMENT PRIMARY KEY,
  run_id VARCHAR(200) NOT NULL UNIQUE,
  run_start_ts TIMESTAMP_NTZ NOT NULL,
  run_end_ts TIMESTAMP_NTZ,
  execution_duration_seconds NUMBER(10,2),
  
  total_mappings INTEGER,
  success_count INTEGER,
  failed_count INTEGER,
  skipped_count INTEGER,
  
  total_rows_read INTEGER,
  total_rows_inserted INTEGER,
  total_rows_updated INTEGER,
  total_rows_deleted INTEGER,
  
  created_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);
```

### 5. Centralized File Format Objects

**Purpose**: Define reusable FILE_FORMAT objects with defaults

**Implementation**:
```sql
-- CSV default
CREATE OR REPLACE FILE FORMAT config.ff_csv
  TYPE = 'CSV'
  FIELD_DELIMITER = ','
  SKIP_HEADER = 1
  FIELD_OPTIONALLY_ENCLOSED_BY = '"'
  ESCAPE = '\\'
  NULL_IF = ('NULL', '');

-- JSON default (VARIANT landing)
CREATE OR REPLACE FILE FORMAT config.ff_json
  TYPE = 'JSON'
  STRIP_OUTER_ARRAY = TRUE;

-- Parquet default
CREATE OR REPLACE FILE FORMAT config.ff_parquet
  TYPE = 'PARQUET';
```

**Per-Mapping Overrides**:
- If file_format_options is not null, create a temporary FILE_FORMAT with overrides
- Example: `{delimiter: '|', quote: "'", null_if: ['NA', 'N/A']}`
- For JSON, specify whether to land as VARIANT or create flattened view

### 6. DBT Project Structure

```
dbt_project/
├── dbt_project.yml
├── profiles.yml
├── macros/
│   ├── load_files.sql                    # Main run-operation macro
│   ├── compute_etag.sql                  # Compute file checksum
│   ├── check_idempotency.sql             # Check if file already loaded
│   ├── load_to_raw.sql                   # COPY INTO RAW zone
│   ├── load_to_refined.sql               # MERGE/INSERT to Refined zone
│   ├── handle_schema_evolution.sql       # ALTER TABLE for new columns
│   ├── deduplicate_raw.sql               # Handle collision strategy
│   ├── add_audit_entry.sql               # Insert/update audit log
│   ├── generate_run_summary.sql          # Aggregate and write summary
│   └── validate_control_table.sql        # Pre-run validation
├── models/
│   └── sources.yml                       # Define RAW tables as sources for downstream models
└── seeds/
    └── sample_control_table.csv          # Example control table data
```

### 7. DBT Macros

#### Macro: load_files (Main Run-Operation)

**Purpose**: Orchestrate the entire ingestion process

**Invocation**:
```bash
# Load all active mappings
dbt run-operation load_files

# Dry-run mode (validation only)
dbt run-operation load_files --args '{dry_run: true}'

# Load specific group
dbt run-operation load_files --args '{group: "daily"}'

# Force reload (ignore idempotency)
dbt run-operation load_files --args '{force_reload: true}'
```

**Logic**:
1. Generate run_id (e.g., `pipeline_prod_20250121_143022`)
2. If dry_run: validate credentials, control table, stage connectivity
3. Query control table for active mappings (filtered by group if specified)
4. Order by priority_order ASC, mapping_id ASC
5. For each mapping:
   a. List files from stage matching source_file_pattern
   b. For each file:
      - Compute etag/checksum
      - Check idempotency (skip if already SUCCESS unless force_reload)
      - Load to RAW zone
      - Load to Refined zone
      - Write audit entry
   c. Handle errors per mapping (wrap in try/except)
6. Generate and write run summary
7. Output summary to dbt log

#### Macro: compute_etag

**Purpose**: Compute stable checksum for file version detection

**Logic**:
```sql
{% macro compute_etag(stage_name, file_path) %}
  SELECT 
    MD5(
      metadata$filename || '|' || 
      metadata$file_size || '|' || 
      metadata$file_last_modified
    ) AS etag_checksum
  FROM @{{ stage_name }}
  WHERE metadata$filename = '{{ file_path }}'
  LIMIT 1
{% endmacro %}
```

**Returns**: 32-character MD5 hash

#### Macro: check_idempotency

**Purpose**: Determine if file should be loaded based on audit log

**Logic**:
```sql
{% macro check_idempotency(file_path, etag_checksum, load_once, last_loaded_ts, force_reload) %}
  {% if force_reload %}
    {{ return('FORCE_RELOAD') }}
  {% endif %}
  
  {% if load_once and last_loaded_ts is not none %}
    {{ return('SKIP_LOAD_ONCE') }}
  {% endif %}
  
  {% set query %}
    SELECT COUNT(*) AS cnt
    FROM config.dbt_audit_log
    WHERE file_path = '{{ file_path }}'
      AND etag_checksum = '{{ etag_checksum }}'
      AND status = 'SUCCESS'
  {% endset %}
  
  {% set result = run_query(query) %}
  {% if result.rows[0]['CNT'] > 0 %}
    {{ return('SKIP_DUPLICATE') }}
  {% else %}
    {{ return('NEW_LOAD') }}
  {% endif %}
{% endmacro %}
```

**Returns**: FORCE_RELOAD, SKIP_LOAD_ONCE, SKIP_DUPLICATE, or NEW_LOAD

#### Macro: load_to_raw

**Purpose**: Execute COPY INTO for RAW zone with metadata

**Logic**:
```sql
{% macro load_to_raw(mapping, file_path, etag_checksum, run_id) %}
  {% set raw_table = mapping.database_name ~ '.raw.' ~ mapping.raw_schema ~ '.raw_' ~ mapping.target_table_name %}
  {% set file_format = get_file_format(mapping.file_format, mapping.file_format_options) %}
  
  -- Create RAW table if not exists (with metadata columns)
  CREATE TABLE IF NOT EXISTS {{ raw_table }} (
    -- Schema inferred from file or predefined
    _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
    _source_file VARCHAR(1000),
    _dbt_run_id VARCHAR(200),
    _row_hash VARCHAR(64)
  );
  
  -- Handle schema evolution if needed
  {% if mapping.allow_schema_evolution %}
    {{ handle_schema_evolution(raw_table, file_path, file_format) }}
  {% endif %}
  
  -- COPY INTO with metadata
  COPY INTO {{ raw_table }}
  FROM (
    SELECT 
      $1, $2, ...,  -- File columns
      CURRENT_TIMESTAMP() AS _load_ts,
      '{{ file_path }}' AS _source_file,
      '{{ run_id }}' AS _dbt_run_id,
      MD5(TO_JSON(OBJECT_CONSTRUCT(*))) AS _row_hash
    FROM @{{ mapping.stage_name }}/{{ file_path }}
  )
  FILE_FORMAT = {{ file_format }}
  ON_ERROR = ABORT_STATEMENT;
{% endmacro %}
```

#### Macro: load_to_refined

**Purpose**: Execute MERGE or INSERT for Refined zone

**Logic**:
```sql
{% macro load_to_refined(mapping, run_id) %}
  {% set raw_table = 'raw.' ~ mapping.raw_schema ~ '.raw_' ~ mapping.target_table_name %}
  {% set refined_table = 'refined.' ~ mapping.refined_schema ~ '.refined_' ~ mapping.target_table_name %}
  
  -- Create Refined table if not exists
  CREATE TABLE IF NOT EXISTS {{ refined_table }} LIKE {{ raw_table }};
  ALTER TABLE {{ refined_table }} ADD COLUMN IF NOT EXISTS _insert_ts TIMESTAMP_NTZ;
  ALTER TABLE {{ refined_table }} ADD COLUMN IF NOT EXISTS _update_ts TIMESTAMP_NTZ;
  ALTER TABLE {{ refined_table }} ADD COLUMN IF NOT EXISTS _record_hash VARCHAR(64);
  ALTER TABLE {{ refined_table }} ADD COLUMN IF NOT EXISTS _source_raw_table VARCHAR(200);
  ALTER TABLE {{ refined_table }} ADD COLUMN IF NOT EXISTS _is_current BOOLEAN DEFAULT TRUE;
  ALTER TABLE {{ refined_table }} ADD COLUMN IF NOT EXISTS _load_batch_id VARCHAR(200);
  
  {% if mapping.load_mode == 'FULL' %}
    -- FULL load: truncate and insert
    TRUNCATE TABLE {{ refined_table }};
    INSERT INTO {{ refined_table }}
    SELECT 
      *,
      CURRENT_TIMESTAMP() AS _insert_ts,
      NULL AS _update_ts,
      _row_hash AS _record_hash,
      '{{ raw_table }}' AS _source_raw_table,
      TRUE AS _is_current,
      '{{ run_id }}' AS _load_batch_id
    FROM {{ raw_table }}
    WHERE _dbt_run_id = '{{ run_id }}';
    
  {% elif mapping.load_mode == 'INCREMENTAL' %}
    -- Deduplicate RAW based on collision strategy
    {% set deduped_raw = deduplicate_raw(raw_table, mapping.unique_key_columns, mapping.collision_handling_strategy, run_id) %}
    
    -- INCREMENTAL load: merge
    MERGE INTO {{ refined_table }} AS tgt
    USING {{ deduped_raw }} AS src
    ON {{ build_merge_condition(mapping.unique_key_columns) }}
    WHEN MATCHED AND src._row_hash != tgt._record_hash THEN
      UPDATE SET
        *,
        _update_ts = CURRENT_TIMESTAMP(),
        _record_hash = src._row_hash,
        _load_batch_id = '{{ run_id }}'
    WHEN NOT MATCHED THEN
      INSERT (*, _insert_ts, _record_hash, _source_raw_table, _is_current, _load_batch_id)
      VALUES (src.*, CURRENT_TIMESTAMP(), src._row_hash, '{{ raw_table }}', TRUE, '{{ run_id }}');
    
    -- Delete detection (optional)
    {% if mapping.enable_delete_detection %}
      UPDATE {{ refined_table }}
      SET _is_current = FALSE, _update_ts = CURRENT_TIMESTAMP()
      WHERE _is_current = TRUE
        AND NOT EXISTS (
          SELECT 1 FROM {{ deduped_raw }} AS src
          WHERE {{ build_merge_condition(mapping.unique_key_columns) }}
        );
    {% endif %}
  {% endif %}
{% endmacro %}
```

#### Macro: deduplicate_raw

**Purpose**: Handle duplicate keys within RAW batch

**Logic**:
```sql
{% macro deduplicate_raw(raw_table, unique_key_columns, strategy, run_id) %}
  {% set keys = unique_key_columns.split(',') %}
  {% set rank_order = '_load_ts DESC' if strategy == 'LAST_WRITE_WINS' else '_load_ts ASC' %}
  
  WITH ranked AS (
    SELECT 
      *,
      ROW_NUMBER() OVER (
        PARTITION BY {{ keys | join(', ') }}
        ORDER BY {{ rank_order }}
      ) AS rn
    FROM {{ raw_table }}
    WHERE _dbt_run_id = '{{ run_id }}'
  )
  SELECT * EXCEPT (rn)
  FROM ranked
  WHERE rn = 1
{% endmacro %}
```

## Data Models

### Deterministic Naming Conventions

**RAW Zone**:
- Pattern: `<database>.raw.<raw_schema>.raw_<target_table_name>`
- Example: `analytics.raw.sales.raw_orders`
- Schemas pre-created with stable grants

**Refined Zone**:
- Pattern: `<database>.refined.<refined_schema>.refined_<target_table_name>`
- Example: `analytics.refined.sales.refined_orders`
- Schemas pre-created with stable grants

**Table Name Sanitization**:
- Convert target_table_name to valid Snowflake identifier
- Replace invalid characters with underscores
- Ensure uniqueness via control table constraint

### RAW Zone Table Structure

```sql
CREATE TABLE raw.<schema>.raw_<target> (
  -- Source columns (inferred or predefined)
  column1 VARCHAR,
  column2 NUMBER,
  ...
  
  -- Standard metadata
  _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
  _source_file VARCHAR(1000),
  _dbt_run_id VARCHAR(200),
  _row_hash VARCHAR(64)
);
```

### Refined Zone Table Structure

```sql
CREATE TABLE refined.<schema>.refined_<target> (
  -- Business columns (same as RAW or transformed)
  column1 VARCHAR,
  column2 NUMBER,
  ...
  
  -- Standard metadata
  _insert_ts TIMESTAMP_NTZ,
  _update_ts TIMESTAMP_NTZ,
  _record_hash VARCHAR(64),
  _source_system VARCHAR(200),
  _source_raw_table VARCHAR(200),
  _is_current BOOLEAN DEFAULT TRUE,
  _load_batch_id VARCHAR(200)
);
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system-essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

Given the run-operation architecture and idempotency requirements, the following properties have been identified. Note that property-based testing requires a test harness with mocks for external stage and file generation.

### Property 1: Idempotent file loading
*For any* file with a given (file_path, etag_checksum), if the audit log contains a SUCCESS entry for that combination, subsequent load attempts should skip the file unless force_reload is true
**Validates: Requirements 3.3, 3.4**

### Property 2: ETag computation stability
*For any* file in the external stage, computing the etag multiple times for the same file version (same metadata$filename, size, last_modified) should produce the same checksum
**Validates: Requirements 3.1, 3.2**

### Property 3: Priority-based processing order
*For any* set of active mappings with different priority_order values, the system should process them in ascending order of priority_order, with ties broken by mapping_id
**Validates: Requirements 15.1, 15.2**

### Property 4: Control table composite uniqueness
*For any* two mappings, if they have identical (stage_name, stage_path, source_file_pattern, target_table_name, raw_schema, refined_schema), the system should reject the second mapping as a duplicate
**Validates: Requirements 2.7**

### Property 5: INCREMENTAL mode unique key requirement
*For any* mapping with load_mode='INCREMENTAL', if unique_key_columns is null or empty, the system should raise a validation error before attempting to load
**Validates: Requirements 2.8, 10.1**

### Property 6: Empty control table handling
*For any* execution where the control table has zero active mappings, the system should complete successfully with no load operations and write a summary showing 0 total_mappings
**Validates: Requirements 4.1**

### Property 7: Missing file resilience
*For any* mapping where the source_file_pattern matches zero files in the external stage, the system should log a SKIPPED entry with skip_reason='FILE_NOT_FOUND' and continue processing remaining mappings
**Validates: Requirements 4.2, 4.3**

### Property 8: Zero-row load auditing
*For any* file that loads successfully but contains zero rows, the system should create an audit entry with status='SUCCESS', rows_read=0, and all other metrics set to 0
**Validates: Requirements 4.4**

### Property 9: Schema evolution with allow flag
*For any* file containing columns not present in the target RAW table, if allow_schema_evolution is true, the system should ALTER the table to add new columns; if false, the system should fail with a schema drift error
**Validates: Requirements 5.5, 5.6**

### Property 10: File format options application
*For any* mapping with non-null file_format_options, the system should apply those options (delimiter, quote, escape, null_if) when creating the FILE_FORMAT for the COPY command
**Validates: Requirements 5.1, 5.7, 14.2, 14.3**

### Property 11: Collision handling strategy
*For any* RAW batch containing duplicate values for unique_key_columns, if collision_handling_strategy is LAST_WRITE_WINS, the system should keep the row with maximum _load_ts; if FIRST_WRITE_WINS, keep the row with minimum _load_ts
**Validates: Requirements 3.8, 12.5**

### Property 12: Delete detection behavior
*For any* INCREMENTAL load where enable_delete_detection is true, records in Refined that are not present in the current RAW batch should have _is_current set to FALSE; if enable_delete_detection is false, _is_current should remain unchanged
**Validates: Requirements 12.6, 12.7**

### Property 13: FULL load replacement
*For any* mapping with load_mode='FULL', after loading, the Refined table should contain only records from the current RAW batch (all previous records removed)
**Validates: Requirements 10.2, 12.1**

### Property 14: INCREMENTAL merge semantics
*For any* INCREMENTAL load, records in RAW but not in Refined should be inserted with _insert_ts=CURRENT_TIMESTAMP(); records in both with different _record_hash should be updated with _update_ts=CURRENT_TIMESTAMP(); records with identical _record_hash should be skipped
**Validates: Requirements 12.2, 12.3, 12.4**

### Property 15: Multi-column unique key parsing
*For any* unique_key_columns value containing comma-delimited column names, the system should parse all columns and use them in the MERGE ON condition with AND logic
**Validates: Requirements 12.8**

### Property 16: RAW zone metadata population
*For any* record loaded into a RAW table, the system should automatically populate _load_ts with CURRENT_TIMESTAMP(), _source_file with the file path, _dbt_run_id with the run identifier, and _row_hash with a hash of the row data
**Validates: Requirements 9.3**

### Property 17: Refined zone metadata population
*For any* record inserted into a Refined table, the system should populate _insert_ts, _source_raw_table, _is_current=TRUE, and _load_batch_id; for updates, _update_ts should be refreshed
**Validates: Requirements 9.4, 9.5**

### Property 18: Audit log field completeness
*For any* load operation (SUCCESS, FAILED, or SKIPPED), the audit log entry should contain run_id, mapping_id, file_path, etag_checksum, load_mode, execution_start_ts, and status
**Validates: Requirements 6.1, 6.2**

### Property 19: Error classification
*For any* error that occurs during loading, the system should classify it as CONFIG, VALIDATION, RUNTIME, or DATA and store the error_type in the audit log
**Validates: Requirements 16.1**

### Property 20: CONFIG error fail-fast
*For any* CONFIG error (invalid credentials, missing stage), the system should halt execution immediately without processing any mappings
**Validates: Requirements 16.2**

### Property 21: VALIDATION error continuation
*For any* VALIDATION error (invalid mapping configuration), the system should log the error, mark the mapping as FAILED, and continue processing remaining mappings
**Validates: Requirements 16.3**

### Property 22: RUNTIME error retry
*For any* RUNTIME error (network timeout, warehouse provisioning), the system should retry up to 3 times with exponential backoff before marking as FAILED
**Validates: Requirements 8.3, 16.4**

### Property 23: DATA error continuation
*For any* DATA error (schema mismatch, type error), the system should log the error with details, mark as FAILED, and continue processing remaining mappings
**Validates: Requirements 16.5**

### Property 24: Run summary aggregation
*For any* completed run, the dbt_run_summary table should contain an entry with counts of SUCCESS, FAILED, and SKIPPED loads, plus aggregated row metrics (total_rows_read, total_rows_inserted, etc.)
**Validates: Requirements 13.1, 13.2, 13.3, 13.4**

### Property 25: Dry-run validation
*For any* execution with dry_run=true, the system should validate credentials, control table schema, and stage connectivity without performing any COPY or MERGE operations
**Validates: Requirements 8.1**

### Property 26: Group filtering
*For any* execution with group='<tag>', the system should process only mappings where group_tags contains the specified tag
**Validates: Requirements 15.4**

### Property 27: Deterministic table naming
*For any* mapping, the RAW table name should be `<database>.raw.<raw_schema>.raw_<target_table_name>` and the Refined table name should be `<database>.refined.<refined_schema>.refined_<target_table_name>`
**Validates: Requirements 11.1, 11.2**

### Property 28: One audit entry per file
*For any* source_file_pattern that matches N files, the system should create N audit log entries (one per file) rather than a single aggregate entry
**Validates: Requirements 5.11** (design decision for lineage)

## Error Handling

### Error Classification

**CONFIG Errors** (fail-fast):
- Invalid ADLS credentials
- Missing external stage
- Invalid control table schema
- Missing required Snowflake grants

**VALIDATION Errors** (skip mapping, continue):
- Empty source_file_pattern or target_table_name
- Invalid load_mode or file_format value
- INCREMENTAL mode without unique_key_columns
- Duplicate mapping (violates composite unique constraint)

**RUNTIME Errors** (retry with backoff):
- Network timeout connecting to ADLS
- Snowflake warehouse provisioning delay
- Transient stage listing failures
- Temporary permission issues

**DATA Errors** (log and continue):
- Schema mismatch (incompatible types)
- Malformed CSV/JSON/Parquet files
- Constraint violations during MERGE
- Data type conversion errors

### Error Handling Strategy

1. **Wrap each mapping in try/except**:
   - Catch all errors during processing
   - Classify error type
   - Log to audit table with error details
   - Continue to next mapping (except CONFIG errors)

2. **Retry logic for RUNTIME errors**:
   - Max 3 attempts
   - Exponential backoff: 5s, 10s, 20s
   - Only retry transient errors
   - Log each retry attempt

3. **PII redaction in error messages**:
   - Scan error_message for patterns (emails, SSNs, credit cards)
   - Replace with `[REDACTED]` before storing
   - Preserve enough context for debugging

4. **Statement timeout**:
   - Set STATEMENT_TIMEOUT_IN_SECONDS for all SQL
   - Prevent runaway queries
   - Treat timeout as RUNTIME error (retry)

## Testing Strategy

### Schema Tests (dbt test)

1. **Control Table Schema**:
   - Test all required columns exist
   - Test CHECK constraints on load_mode, file_format, collision_handling_strategy
   - Test composite unique constraint

2. **Audit Log Schema**:
   - Test all required columns exist
   - Test partial unique constraint on (file_path, etag_checksum) WHERE status='SUCCESS'

3. **Run Summary Schema**:
   - Test all required columns exist
   - Test unique constraint on run_id

### Custom dbt Tests

1. **Load Mode Validation**:
   - Test that all load_mode values are 'FULL' or 'INCREMENTAL'

2. **Unique Key Validation**:
   - Test that all INCREMENTAL mappings have non-null unique_key_columns

3. **File Format Validation**:
   - Test that all file_format values are 'CSV', 'JSON', or 'PARQUET'

### Integration Tests

1. **Idempotent Reload Test**:
   - Load a file twice with same etag
   - Verify second load is SKIPPED
   - Verify only one SUCCESS entry in audit log

2. **Missing File Test**:
   - Create mapping for non-existent file
   - Verify SKIPPED with skip_reason='FILE_NOT_FOUND'
   - Verify pipeline continues

3. **Format-Specific Load Test**:
   - Load CSV with custom delimiter
   - Load JSON as VARIANT
   - Load Parquet with schema inference
   - Verify data integrity

4. **FULL vs INCREMENTAL Test**:
   - Load initial data with FULL mode
   - Modify source and reload with INCREMENTAL mode
   - Verify only changed records updated

5. **Schema Evolution Test**:
   - Load file with columns A, B
   - Load file with columns A, B, C (allow_schema_evolution=true)
   - Verify column C added to RAW table

6. **Collision Handling Test**:
   - Load RAW batch with duplicate keys
   - Test LAST_WRITE_WINS keeps latest
   - Test FIRST_WRITE_WINS keeps earliest

7. **Delete Detection Test**:
   - Load initial data
   - Load batch missing some records (enable_delete_detection=true)
   - Verify missing records have _is_current=FALSE

### Property-Based Testing

Property-based tests require a test harness with:
- Mock external stage that can list files and return metadata
- Mock file generator for CSV, JSON, Parquet
- Ability to inject errors (missing files, schema mismatches)
- Audit log inspection utilities

Example test structure:
```python
# Feature: dbt-adls-snowflake-loader, Property 1: Idempotent file loading
@given(st.lists(st.builds(FileMetadata)))
@settings(max_examples=100)
def test_idempotent_loading(files):
    # Load files once
    run_load_files(files)
    
    # Load same files again (same etag)
    run_load_files(files)
    
    # Verify each file has exactly one SUCCESS entry
    for file in files:
        assert count_success_entries(file.path, file.etag) == 1
```

### Testing Framework

- **dbt test**: Schema and custom tests
- **pytest**: Integration tests with Snowflake fixtures
- **Hypothesis** (Python): Property-based tests with mocks
- **SQLFluff**: SQL linting and style validation

## Security Implementation

### Preferred: Storage Integration

1. **Setup** (by ACCOUNTADMIN):
   ```sql
   CREATE STORAGE INTEGRATION adls_integration
     TYPE = EXTERNAL_STAGE
     STORAGE_PROVIDER = AZURE
     ENABLED = TRUE
     AZURE_TENANT_ID = '<tenant_id>'
     STORAGE_ALLOWED_LOCATIONS = ('azure://<account>.blob.core.windows.net/<container>/');
   
   GRANT USAGE ON INTEGRATION adls_integration TO ROLE dbt_role;
   ```

2. **Benefits**:
   - No credential rotation required
   - Snowflake manages authentication
   - Least-privilege access via Azure RBAC

### Alternative: SAS Token

1. **Requirements**:
   - Maximum 24-hour lifetime
   - Path-scoped to specific container/path
   - Read-only permissions
   - Rotation with overlap (generate new before old expires)

2. **Rotation Procedure**:
   - Generate new SAS token 1 hour before expiration
   - Update external stage with new token
   - Test connectivity
   - Old token expires automatically

3. **Storage**:
   - Store in dbt Cloud environment variables
   - Use Snowflake secrets if available
   - Never embed in SQL or dbt artifacts

### Alternative: Service Principal

1. **Setup**:
   - Create Azure AD service principal
   - Grant read-only access to ADLS container
   - Store client_id, client_secret, tenant_id in secrets

2. **Least-Privilege**:
   - Storage Blob Data Reader role (read-only)
   - Scoped to specific container
   - No write or delete permissions

### Snowflake Grants

```sql
-- Database and schema access
GRANT USAGE ON DATABASE <database> TO ROLE dbt_role;
GRANT USAGE ON SCHEMA raw.<schema> TO ROLE dbt_role;
GRANT USAGE ON SCHEMA refined.<schema> TO ROLE dbt_role;
GRANT USAGE ON SCHEMA config TO ROLE dbt_role;

-- Stage access
GRANT READ ON STAGE config.adls_stage TO ROLE dbt_role;

-- Table creation and DML
GRANT CREATE TABLE ON SCHEMA raw.<schema> TO ROLE dbt_role;
GRANT CREATE TABLE ON SCHEMA refined.<schema> TO ROLE dbt_role;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA raw.<schema> TO ROLE dbt_role;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA refined.<schema> TO ROLE dbt_role;

-- Control and audit tables
GRANT SELECT, INSERT, UPDATE ON TABLE config.file_load_control TO ROLE dbt_role;
GRANT SELECT, INSERT, UPDATE ON TABLE config.dbt_audit_log TO ROLE dbt_role;
GRANT SELECT, INSERT, UPDATE ON TABLE config.dbt_run_summary TO ROLE dbt_role;

-- File format access
GRANT USAGE ON FILE FORMAT config.ff_csv TO ROLE dbt_role;
GRANT USAGE ON FILE FORMAT config.ff_json TO ROLE dbt_role;
GRANT USAGE ON FILE FORMAT config.ff_parquet TO ROLE dbt_role;
```

## Operational Considerations

### Warehouse Sizing

- **Initial Full Loads**: Use X-Large or larger warehouse for high throughput
- **Incremental Loads**: Use Small or Medium warehouse for efficiency
- **Auto-Suspend**: Set to 60 seconds to minimize costs
- **Auto-Resume**: Enable for on-demand execution

### Concurrency

- **Parallel Mappings**: Process mappings sequentially (no parallelization in initial design)
- **Future Enhancement**: Add parallel processing with configurable thread count
- **Warehouse Concurrency**: Ensure warehouse can handle concurrent COPY and MERGE operations

### Monitoring

1. **Metrics to Track**:
   - Load success rate (SUCCESS / total)
   - Average execution duration per mapping
   - Data volume processed (rows_read, rows_inserted)
   - Error frequency by error_type

2. **Dashboards**:
   - Query dbt_run_summary for run-level trends
   - Query dbt_audit_log for file-level details
   - Alert on failed_count > threshold

3. **Alerting**:
   - CONFIG errors: immediate alert (pipeline broken)
   - High failure rate (>20%): warning alert
   - Missing expected files: informational alert
   - Execution duration exceeding SLA: warning alert

### Maintenance

1. **Audit Log Retention**:
   - Implement retention policy (e.g., 90 days)
   - Archive old records to separate table or external storage
   - Scheduled task to delete/archive records older than retention period

2. **Control Table Updates**:
   - Provide stored procedures for common operations (add mapping, deactivate mapping)
   - Implement validation triggers to enforce constraints
   - Maintain change history (audit trail for control table modifications)

3. **Schema Evolution**:
   - Document policy for additive changes (allowed automatically if flag set)
   - Document policy for breaking changes (require manual intervention)
   - Provide migration scripts for control table schema updates

### Future Enhancements

1. **Codegen for Static Models**:
   - Generate one dbt model per control table entry
   - Restore per-table lineage and dbt tests
   - Enable `dbt run --select <model>` for selective execution

2. **Dependency Resolution**:
   - Implement dependency_tags parsing and ordering
   - Ensure dependent mappings run after their dependencies

3. **Parallel Execution**:
   - Add configurable thread count for parallel mapping processing
   - Use dbt's thread pool for concurrent execution

4. **Advanced Schema Evolution**:
   - Support column type widening (VARCHAR(50) -> VARCHAR(100))
   - Support column renaming with mapping configuration
   - Support column dropping with explicit configuration

5. **Data Quality Checks**:
   - Integrate dbt tests on RAW and Refined tables
   - Add data quality metrics to audit log
   - Fail loads that don't meet quality thresholds
