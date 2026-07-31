# Requirements Document

## Introduction

This document specifies the requirements for a DBT-based data ingestion system that dynamically loads files from Azure Data Lake Storage (ADLS) into Snowflake tables. The system implements ingestion as a side-effect macro/run-operation (not dbt-managed models) using a metadata-driven control table to manage file-to-table mappings with idempotent, auditable, and secure loading patterns. A future option exists to auto-generate static dbt models from the control table if per-table lineage and dbt tests are needed.

## Glossary

- **DBT (Data Build Tool)**: A transformation tool that enables data analysts and engineers to transform data in their warehouse using SQL and Jinja templating
- **ADLS (Azure Data Lake Storage)**: Microsoft Azure's scalable data lake solution for big data analytics
- **Snowflake**: A cloud-based data warehousing platform
- **Control Table**: A metadata table in Snowflake that stores comprehensive mappings between source files and target tables, including stage paths, schemas, load modes, file format options, and idempotency tracking
- **External Stage**: A Snowflake object that references data files stored in external cloud storage (ADLS)
- **Run Operation**: A DBT macro executed via `dbt run-operation` that performs side-effect operations outside the standard dbt DAG
- **RAW Zone**: The initial landing area in Snowflake where files are loaded as-is without transformation, using deterministic naming (e.g., raw.<schema>.raw_<target>)
- **Refined Zone**: The curated data area in Snowflake where data is transformed, merged, or appended based on business rules (e.g., refined.<schema>.refined_<target>)
- **Audit Log Table**: A custom table that tracks all load operations with detailed execution metadata, idempotency decisions, and error information
- **Idempotency**: The property that loading the same file version multiple times produces the same result as loading it once
- **ETag/Checksum**: A unique identifier for a specific version of a file, computed from metadata$filename, file size, and last_modified timestamp, used to detect changes and prevent duplicate loads
- **Service Principal**: An Azure Active Directory identity used for application authentication
- **Storage Integration**: A Snowflake object that securely connects to cloud storage without embedding credentials
- **VARIANT**: A Snowflake data type that stores semi-structured data (JSON, Avro, etc.) in a columnar format
- **Merge Semantics**: The rules defining how incremental loads handle inserts, updates, and deletes for existing records

## Requirements

### Requirement 1: Ingestion Architecture and Scope

**User Story:** As a data engineer, I want ingestion to be implemented as a dbt run-operation macro that operates outside the dbt DAG, so that I can load files dynamically without creating per-table dbt models, while retaining the option to generate static models later if needed.

#### Acceptance Criteria

1. WHEN the ingestion process executes THEN the system SHALL implement it as a dbt run-operation macro that loops over the control table and issues COPY and MERGE statements
2. WHEN the ingestion macro runs THEN the system SHALL NOT create per-table dbt models, lineage, or tests as part of the standard dbt DAG
3. WHEN downstream dbt models reference ingested tables THEN the system SHALL provide stable RAW table names that can be referenced via dbt ref or source functions
4. WHEN per-table lineage and tests are required THEN the system SHALL support a future codegen step to emit static dbt models per control table entry
5. WHEN the ingestion macro completes THEN the system SHALL return a summary of load operations without affecting dbt's model execution graph

### Requirement 2: Enhanced Control Table Schema

**User Story:** As a data engineer, I want a comprehensive control table with detailed configuration options, so that I can manage stage paths, schemas, file formats, idempotency, and orchestration dependencies without code changes.

#### Acceptance Criteria

1. WHEN the control table is created THEN the system SHALL include columns for mapping_id, source_file_pattern, target_table_name, stage_name, stage_path, raw_schema, refined_schema, database_name, file_format, load_mode, priority_order, and is_active
2. WHEN the control table is created THEN the system SHALL include columns for unique_key_columns (comma-delimited for multi-column keys), file_format_options (JSON for delimiter/quote/escape/null-handling), load_once flag, last_loaded_ts, etag_checksum, force_reload flag, allow_schema_evolution flag, and enable_delete_detection flag
3. WHEN the control table is created THEN the system SHALL include columns for collision_handling_strategy (LAST_WRITE_WINS or FIRST_WRITE_WINS) and dependency_tags and group_tags to support orchestration
4. WHEN the control table is created THEN the system SHALL enforce a CHECK constraint on load_mode to accept only FULL or INCREMENTAL values
5. WHEN the control table is created THEN the system SHALL enforce a CHECK constraint on file_format to accept only CSV, JSON, or PARQUET values
6. WHEN the control table is created THEN the system SHALL enforce a CHECK constraint on collision_handling_strategy to accept only LAST_WRITE_WINS or FIRST_WRITE_WINS values
7. WHEN the control table is created THEN the system SHALL include a composite unique constraint on (stage_name, stage_path, source_file_pattern, target_table_name, raw_schema, refined_schema) to prevent duplicate mappings while allowing multi-target fan-out
8. WHEN a mapping with INCREMENTAL load_mode is inserted THEN the system SHALL validate that unique_key_columns is not null or empty

### Requirement 3: Idempotent Load Operations

**User Story:** As a data engineer, I want the system to check file versions before loading and skip files that have already been loaded, so that I can safely re-run the pipeline without duplicating data.

#### Acceptance Criteria

1. WHEN a file is identified for loading THEN the system SHALL compute a checksum by concatenating metadata$filename, file size, and last_modified timestamp from the LIST command on the external stage
2. WHEN the checksum is computed THEN the system SHALL hash the concatenated string using SHA256 or MD5 to create a stable etag_checksum value
3. WHEN the system evaluates a file for loading THEN the system SHALL check the audit log for an existing entry with matching file_path and etag_checksum where status equals SUCCESS
4. WHEN a file with matching file_path and etag_checksum exists in the audit log with SUCCESS status THEN the system SHALL skip the load unless force_reload is true
5. WHEN a mapping has load_once set to true and last_loaded_ts is not null THEN the system SHALL skip the load unless force_reload is true
6. WHEN a FULL load is executed THEN the system SHALL record the file_path and etag_checksum in the audit log to track which file version was loaded
7. WHEN an INCREMENTAL load is executed THEN the system SHALL apply merge semantics for inserts, updates, and deletes based on unique_key_columns and configuration flags
8. WHEN duplicate keys are encountered within the RAW zone batch during INCREMENTAL load THEN the system SHALL apply the collision_handling_strategy from the control table (LAST_WRITE_WINS keeps the last occurrence, FIRST_WRITE_WINS keeps the first occurrence)

### Requirement 4: Empty Control Table and Missing File Handling

**User Story:** As a data engineer, I want the system to handle empty control tables and missing files gracefully, so that the pipeline completes successfully even when no work is required.

#### Acceptance Criteria

1. WHEN the control table is empty THEN the system SHALL complete the run-operation successfully without performing any load operations
2. WHEN a file specified in a mapping does not exist in the external stage THEN the system SHALL log a warning to the audit log with skip_reason set to FILE_NOT_FOUND
3. WHEN a missing file is encountered THEN the system SHALL continue processing remaining mappings without failing the entire pipeline
4. WHEN a file load results in zero rows THEN the system SHALL create an audit log entry with rows_read set to 0 and status set to SUCCESS
5. WHEN all mappings result in skipped or zero-row loads THEN the system SHALL complete successfully and report the summary in the audit log

### Requirement 5: File Format Handling and Schema Evolution

**User Story:** As a data engineer, I want detailed control over file format parsing and a clear policy for schema evolution, so that I can handle various source formats and adapt to schema changes.

#### Acceptance Criteria

1. WHEN a CSV file is loaded THEN the system SHALL apply file_format_options for delimiter, quote character, escape character, and null value handling from the control table
2. WHEN a JSON file is loaded THEN the system SHALL land the data in a VARIANT column in the RAW zone
3. WHERE a JSON mapping specifies flattened output THEN the system SHALL create a view or staging model that flattens the VARIANT column into typed columns
4. WHEN a Parquet file is loaded THEN the system SHALL use Snowflake's native Parquet support with automatic schema inference
5. WHEN a file contains new columns not present in the target table and allow_schema_evolution is true THEN the system SHALL alter the table to add new columns
6. WHEN a file contains new columns not present in the target table and allow_schema_evolution is false THEN the system SHALL fail the load and log a schema drift error
7. WHEN a file contains columns with incompatible data types THEN the system SHALL fail the load and log an error with details about the schema mismatch
8. WHEN file_format_options is null THEN the system SHALL use default format settings based on the file_format value
9. WHEN the system defines a policy for schema evolution THEN the system SHALL document that column widening (e.g., VARCHAR(50) to VARCHAR(100)) is allowed automatically but column type changes require manual intervention
10. WHEN a file exceeds the maximum file size threshold (default 5GB) THEN the system SHALL use Snowflake's COPY command with pattern matching to load the file in a single operation, relying on Snowflake's internal parallelization
11. WHEN multiple files match a source_file_pattern THEN the system SHALL load all matching files in a single COPY operation and record the pattern and file count in the audit log

### Requirement 6: Comprehensive Audit Logging

**User Story:** As a data engineer, I want detailed audit logs with idempotency tracking and error information, so that I can monitor pipeline execution, troubleshoot issues, and prevent duplicate loads.

#### Acceptance Criteria

1. WHEN a load operation begins THEN the system SHALL create an audit log entry with run_id (pipeline/environment identifier), mapping_id, file_path, etag_checksum, load_mode, and start_ts
2. WHEN a load operation completes THEN the system SHALL update the audit log entry with end_ts, rows_read, rows_inserted, rows_updated, rows_deleted, and status (SUCCESS, FAILED, or SKIPPED)
3. WHEN a load is skipped due to idempotency THEN the system SHALL record skip_reason as ALREADY_LOADED and idempotency_decision as SKIP_DUPLICATE
4. WHEN a load is skipped due to load_once flag THEN the system SHALL record skip_reason as LOAD_ONCE_COMPLETED and idempotency_decision as SKIP_LOAD_ONCE
5. WHEN a load fails THEN the system SHALL record error_code, error_type (CONFIG, VALIDATION, RUNTIME, DATA), and error_message in the audit log
6. WHEN the audit log table is created THEN the system SHALL include a partial unique constraint on (file_path, etag_checksum) WHERE status = 'SUCCESS' to prevent duplicate successful load records while allowing multiple SKIPPED or FAILED entries
7. WHEN error_message contains PII THEN the system SHALL redact sensitive information before storing in the audit log
8. WHEN the audit log reaches the retention period THEN the system SHALL archive or delete old records according to the defined retention policy

### Requirement 7: Security and Authentication

**User Story:** As a data engineer, I want secure authentication to ADLS using best practices, so that credentials are protected and access is limited to authorized resources.

#### Acceptance Criteria

1. WHERE Snowflake storage integration is available THEN the system SHALL prefer storage integration over SAS tokens or service principals
2. WHERE SAS tokens are used THEN the system SHALL mandate short-lived tokens (maximum 24 hours), path-scoped permissions, and rotation with overlap to prevent downtime
3. WHERE service principals are used THEN the system SHALL authenticate using Azure AD credentials with least-privilege permissions
4. WHEN credentials are configured THEN the system SHALL store them in dbt Cloud environment variables or Snowflake secrets with role-based access control
5. WHEN the dbt role accesses Snowflake THEN the system SHALL grant USAGE on database and schemas, READ on external stages, CREATE TABLE in RAW and Refined schemas, and INSERT, UPDATE, MERGE privileges on target tables
6. WHEN credentials are embedded in SQL THEN the system SHALL NOT expose them in logs, error messages, or dbt artifacts
7. WHEN SAS tokens or service principal credentials are rotated THEN the system SHALL provide a documented rotation procedure with zero-downtime transition

### Requirement 8: Operational Controls and Validation

**User Story:** As a data engineer, I want pre-run validation, warehouse sizing controls, and retry policies, so that I can ensure the pipeline is configured correctly and runs efficiently.

#### Acceptance Criteria

1. WHEN the ingestion macro is invoked with dry-run mode THEN the system SHALL validate credentials, test external stage connectivity, validate control table schema, and list files without performing loads
2. WHEN the ingestion macro runs THEN the system SHALL enforce warehouse sizing and concurrency limits appropriate for the quarterly data volume
3. WHEN a transient error occurs (network timeout, warehouse provisioning delay) THEN the system SHALL retry the operation with exponential backoff up to a maximum of 3 attempts
4. WHEN a permanent error occurs (validation error, data type mismatch) THEN the system SHALL NOT retry and SHALL log the error immediately
5. WHEN a SQL statement executes THEN the system SHALL enforce a statement timeout to prevent runaway queries
6. WHEN the control table contains invalid configurations THEN the system SHALL validate all mappings before starting loads and report all validation errors together

### Requirement 9: Standardized Metadata and Lineage

**User Story:** As a data engineer, I want standardized metadata columns and lineage tracking, so that I can trace data from source files through RAW to Refined zones.

#### Acceptance Criteria

1. WHEN a RAW zone table is created THEN the system SHALL include metadata columns _load_ts, _source_file, _dbt_run_id, and _row_hash
2. WHEN a Refined zone table is created THEN the system SHALL include metadata columns _insert_ts, _update_ts, _record_hash, _source_system, _is_current, _source_raw_table, and _load_batch_id
3. WHEN data is inserted into a RAW zone table THEN the system SHALL automatically populate _load_ts with CURRENT_TIMESTAMP(), _source_file with the file path, and _dbt_run_id with the run identifier
4. WHEN data is inserted into a Refined zone table THEN the system SHALL automatically populate _insert_ts with CURRENT_TIMESTAMP() and _source_raw_table with the RAW table name
5. WHEN data is updated in a Refined zone table during INCREMENTAL load THEN the system SHALL update _update_ts with CURRENT_TIMESTAMP() and recalculate _record_hash
6. WHEN downstream dbt models reference RAW tables THEN the system SHALL use stable, deterministic table names (e.g., raw.<schema>.raw_<target>) that can be referenced via dbt ref or source
7. WHEN metadata field naming conventions are defined THEN the system SHALL use consistent prefixes (underscore for system fields) and data types across all tables

### Requirement 10: Testing and Validation Strategy

**User Story:** As a data engineer, I want achievable tests that validate control table schema, load logic, and error handling, so that I can ensure the system behaves correctly.

#### Acceptance Criteria

1. WHEN schema tests are defined THEN the system SHALL include tests for control table column presence, data types, and CHECK constraints
2. WHEN schema tests are defined THEN the system SHALL include tests for audit log table column presence, data types, and unique constraints
3. WHEN custom tests are defined THEN the system SHALL validate that load_mode values are only FULL or INCREMENTAL
4. WHEN custom tests are defined THEN the system SHALL validate that mappings with INCREMENTAL mode have non-null unique_key_columns
5. WHEN integration tests are defined THEN the system SHALL simulate idempotent reload scenarios where the same file is loaded twice and verify only one load occurs
6. WHEN integration tests are defined THEN the system SHALL simulate missing file scenarios and verify the pipeline continues with appropriate warnings
7. WHEN integration tests are defined THEN the system SHALL test CSV, JSON, and Parquet format loading with format-specific options
8. WHEN property-based tests are considered THEN the system SHALL document that they require a test harness with mocks for external stage and file generation

### Requirement 11: RAW Zone Deterministic Naming

**User Story:** As a data engineer, I want RAW zone tables to follow deterministic naming conventions, so that downstream models can reliably reference them.

#### Acceptance Criteria

1. WHEN a RAW zone table is created THEN the system SHALL name it using the pattern raw.<raw_schema>.raw_<target_table_name>
2. WHEN a Refined zone table is created THEN the system SHALL name it using the pattern refined.<refined_schema>.refined_<target_table_name>
3. WHEN schemas are referenced THEN the system SHALL use pre-created schemas with stable grants
4. WHEN table names are derived THEN the system SHALL sanitize target_table_name to ensure valid Snowflake identifiers
5. WHEN multiple mappings target the same table name THEN the system SHALL raise an error during validation to prevent conflicts

### Requirement 12: Incremental Load Merge Semantics

**User Story:** As a data engineer, I want clear merge semantics for incremental loads, so that I understand how inserts, updates, and deletes are handled.

#### Acceptance Criteria

1. WHEN an INCREMENTAL load executes THEN the system SHALL use the unique_key_columns from the control table to match records between RAW and Refined zones
2. WHEN a record exists in RAW but not in Refined THEN the system SHALL insert the record into Refined with _insert_ts set to CURRENT_TIMESTAMP() and _is_current set to TRUE
3. WHEN a record exists in both RAW and Refined with different _record_hash values THEN the system SHALL update the Refined record, set _update_ts to CURRENT_TIMESTAMP(), and recalculate _record_hash
4. WHEN a record exists in both RAW and Refined with identical _record_hash values THEN the system SHALL skip the record without modification
5. WHEN duplicate keys exist within the RAW zone data THEN the system SHALL deduplicate using the collision_handling_strategy: LAST_WRITE_WINS keeps the row with the maximum _load_ts, FIRST_WRITE_WINS keeps the row with the minimum _load_ts
6. WHEN enable_delete_detection is true for a mapping THEN the system SHALL perform a left join from Refined to RAW and mark records in Refined that are not present in the current RAW batch as _is_current = FALSE
7. WHEN enable_delete_detection is false for a mapping THEN the system SHALL NOT modify _is_current for records absent from RAW
8. WHEN unique_key_columns contains multiple columns THEN the system SHALL parse the comma-delimited list and use all columns in the MERGE ON condition with AND logic

### Requirement 13: Post-Run Summary and Observability

**User Story:** As a data engineer, I want a post-run summary with success, failure, and skip counts, so that I can quickly assess pipeline execution.

#### Acceptance Criteria

1. WHEN the ingestion macro completes THEN the system SHALL query the audit log for the current run_id and generate a summary report
2. WHEN the summary report is generated THEN the system SHALL include counts of SUCCESS, FAILED, and SKIPPED loads
3. WHEN the summary report is generated THEN the system SHALL include total rows_read, rows_inserted, rows_updated, and rows_deleted across all loads
4. WHEN the summary report is generated THEN the system SHALL include execution duration for the entire run
5. WHEN the summary report is generated THEN the system SHALL output the summary to the dbt log and write it to a summary table named config.dbt_run_summary
6. WHEN the summary table is created THEN the system SHALL include columns for run_id, run_start_ts, run_end_ts, total_mappings, success_count, failed_count, skipped_count, total_rows_read, total_rows_inserted, total_rows_updated, total_rows_deleted, and execution_duration_seconds
7. WHEN the summary table is queried THEN the system SHALL support filtering by run_id and run_start_ts for historical analysis and dashboarding

### Requirement 14: Centralized File Format Objects

**User Story:** As a data engineer, I want centralized Snowflake FILE_FORMAT objects with per-mapping overrides, so that I can maintain consistent format definitions while allowing flexibility.

#### Acceptance Criteria

1. WHEN FILE_FORMAT objects are created THEN the system SHALL define default formats for CSV (with standard delimiter/quote/escape), JSON (TYPE=JSON), and PARQUET (TYPE=PARQUET)
2. WHEN a mapping specifies file_format_options THEN the system SHALL override the default FILE_FORMAT settings with the JSON-encoded options
3. WHEN a CSV mapping specifies custom delimiter THEN the system SHALL create or use a FILE_FORMAT with FIELD_DELIMITER set to the specified value
4. WHEN a JSON mapping specifies VARIANT landing THEN the system SHALL load data into a single VARIANT column
5. WHEN a JSON mapping specifies flattened output THEN the system SHALL create a view or staging model that extracts typed columns from the VARIANT data

### Requirement 15: Processing Order and Dependencies

**User Story:** As a data engineer, I want mappings to be processed in a deterministic order based on priority and dependencies, so that I can control execution sequence and avoid race conditions.

#### Acceptance Criteria

1. WHEN the ingestion macro retrieves mappings from the control table THEN the system SHALL order them by priority_order in ascending order (lower numbers processed first)
2. WHEN multiple mappings have the same priority_order THEN the system SHALL order them by mapping_id to ensure deterministic processing
3. WHEN a mapping has dependency_tags specified THEN the system SHALL document that dependency resolution is optional and requires custom orchestration logic
4. WHEN group_tags are specified THEN the system SHALL support filtering mappings by group for selective execution (e.g., dbt run-operation load_files --args '{group: "daily"}')
5. WHEN no priority_order is specified for a mapping THEN the system SHALL default to priority_order = 100

### Requirement 16: Error Classification and Handling

**User Story:** As a data engineer, I want errors classified by type with appropriate handling strategies, so that transient errors are retried and permanent errors are logged without blocking the pipeline.

#### Acceptance Criteria

1. WHEN an error occurs THEN the system SHALL classify it as CONFIG (configuration error), VALIDATION (invalid mapping), RUNTIME (network/warehouse error), or DATA (schema/type mismatch)
2. WHEN a CONFIG error occurs THEN the system SHALL fail fast and halt execution without processing any mappings
3. WHEN a VALIDATION error occurs THEN the system SHALL log the error, mark the mapping as FAILED in the audit log, and continue with remaining mappings
4. WHEN a RUNTIME error occurs THEN the system SHALL retry up to 3 times with exponential backoff before marking as FAILED
5. WHEN a DATA error occurs THEN the system SHALL log the error with row-level details if available, mark as FAILED, and continue processing
6. WHEN each mapping is processed THEN the system SHALL wrap the operation in error handling to prevent one failure from stopping the entire pipeline
