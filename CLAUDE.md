# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a **dbt-based metadata-driven data ingestion system** that dynamically loads files from Azure Data Lake Storage (ADLS) into Snowflake. Unlike typical dbt projects, ingestion runs as a **run-operation macro** (not dbt-managed models) outside the standard dbt DAG.

Key architectural decisions:
- Control table (`config.file_load_control`) drives all file-to-table mappings
- Audit log (`config.dbt_audit_log`) tracks all load operations with idempotency
- Two-zone pattern: RAW zone (as-is landing) → Refined zone (transformed/merged)
- Idempotency via ETag checksums computed from file metadata

## Common Commands

```bash
# Validate Snowflake connection
dbt debug

# Load control table seed data
dbt seed --select initial_control_table

# Run the main ingestion operation
dbt run-operation load_files

# Dry-run mode (validation only, no loads)
dbt run-operation load_files --args '{dry_run: true}'

# Load specific group of mappings
dbt run-operation load_files --args '{group: "daily"}'

# Force reload (ignore idempotency)
dbt run-operation load_files --args '{force_reload: true}'

# Run tests
dbt test
```

## Architecture

### Core Macros (in `macros/`)

| Macro | Purpose |
|-------|---------|
| `load_files.sql` | Main orchestration - loops control table, coordinates loading |
| `load_to_raw.sql` | COPY INTO RAW zone tables from external stage |
| `load_to_refined.sql` | MERGE/INSERT from RAW to Refined zone |
| `check_idempotency.sql` | Determines if file should be loaded based on ETag |
| `compute_etag.sql` | Generates ETag from filename, size, last_modified |
| `validate_control_table.sql` | Pre-flight validation of control table schema |
| `handle_mapping_error.sql` | Error classification and handling |
| `generate_run_summary.sql` | Post-run summary generation |

### Processing Flow

1. `load_files` generates run_id, validates control table
2. Queries active mappings ordered by `priority_order ASC, mapping_id ASC`
3. For each mapping: lists files from stage, computes ETag, checks idempotency
4. Loads to RAW via COPY INTO, then merges to Refined
5. Updates audit log entries throughout
6. Generates run summary to `config.dbt_run_summary`

### Setup Scripts (in `setup/`)

Run in order to initialize Snowflake infrastructure:
1. `01_create_storage_integration.sql` - ADLS storage integration
2. `02_create_stage_sas_token.sql` / `03_create_stage_service_principal.sql` - External stage
3. `04_create_file_formats.sql` - CSV, JSON, Parquet formats
4. `05_configure_grants.sql` - Role and permission grants
5. `06_create_control_table.sql` - `config.file_load_control`
6. `07_create_audit_log.sql` - `config.dbt_audit_log`
7. `08_create_run_summary.sql` - `config.dbt_run_summary`

## Coding Conventions

- SQL: uppercase keywords, snake_case identifiers, 2-space indents
- Tables: RAW zone uses `raw_<table>`, Refined uses `refined_<table>`
- Metadata columns: RAW (`_load_ts`, `_source_file`, `_dbt_run_id`), Refined (`_insert_ts`, `_update_ts`, `_record_hash`, `_is_current`)
- Macros: explicit `adapter.get_relation` checks, clear doc blocks

## Control Table Key Columns

- `load_mode`: FULL (truncate-load) or INCREMENTAL (merge)
- `unique_key_columns`: Comma-delimited keys for INCREMENTAL merge
- `collision_handling_strategy`: LAST_WRITE_WINS or FIRST_WRITE_WINS for duplicates
- `file_format_options`: JSON for custom delimiter/quote/escape/null handling
- `allow_schema_evolution`: Auto-add new columns if true
- `enable_delete_detection`: Mark missing records as `_is_current = FALSE`
- `load_once`: Skip if already loaded (historical data)
- `group_tags`: Filter mappings for selective execution

## Environment Variables

Required for Snowflake connection (set in shell or dbt Cloud):
- `SNOWFLAKE_ACCOUNT`
- `SNOWFLAKE_USER`
- `SNOWFLAKE_PASSWORD`
- `SNOWFLAKE_ROLE` (default: DBT_ROLE)
- `SNOWFLAKE_WAREHOUSE` (default: DBT_WH)
- `SNOWFLAKE_DATABASE` (default: ANALYTICS)

## Specifications

Detailed requirements, design, and task breakdown in `.kiro/specs/dbt-adls-snowflake-loader/`:
- `requirements.md` - Full requirement specifications
- `design.md` - Technical design document
- `tasks.md` - Implementation task checklist
