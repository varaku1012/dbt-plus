# Implementation Plan

- [x] 1. Set up DBT project structure and Snowflake infrastructure




  - [x] 1.1 Initialize DBT project


    - Create dbt_project.yml with project configuration
    - Create profiles.yml for Snowflake connection
    - Set up directory structure (macros/, models/, seeds/)
    - _Requirements: 1.1_
  
  - [x] 1.2 Create Snowflake external stage with storage integration


    - Write SQL to create storage integration (preferred method)
    - Document alternative SAS token and service principal setup
    - Create external stage referencing ADLS container
    - Test stage connectivity with LIST command
    - _Requirements: 1.1, 1.2, 7.1, 7.2, 7.3_
  
  - [x] 1.3 Create centralized FILE_FORMAT objects


    - Create ff_csv with default CSV settings
    - Create ff_json for VARIANT landing
    - Create ff_parquet for native Parquet support
    - _Requirements: 14.1_
  
  - [x] 1.4 Configure Snowflake grants for dbt role


    - Grant USAGE on database, schemas, and stage
    - Grant CREATE TABLE on RAW and Refined schemas
    - Grant DML permissions (SELECT, INSERT, UPDATE, DELETE, TRUNCATE)
    - Grant access to control and audit tables
    - _Requirements: 7.5_

- [x] 2. Create enhanced control table


  - [x] 2.1 Write control table DDL


    - Create config.file_load_control with all required columns
    - Include stage_name, stage_path, source_file_pattern, target_table_name
    - Include database_name, raw_schema, refined_schema
    - Include file_format, file_format_options (VARIANT), load_mode
    - Include unique_key_columns, collision_handling_strategy
    - Include allow_schema_evolution, enable_delete_detection flags
    - Include load_once, last_loaded_ts, etag_checksum, force_reload
    - Include is_active, priority_order, dependency_tags, group_tags
    - _Requirements: 2.1, 2.2, 2.3_
  
  - [x] 2.2 Add CHECK constraints to control table

    - Add CHECK constraint on load_mode (FULL, INCREMENTAL)
    - Add CHECK constraint on file_format (CSV, JSON, PARQUET)
    - Add CHECK constraint on collision_handling_strategy (LAST_WRITE_WINS, FIRST_WRITE_WINS)
    - _Requirements: 2.4, 2.5, 2.6_
  
  - [x] 2.3 Add composite unique constraint to control table

    - Create unique constraint on (stage_name, stage_path, source_file_pattern, target_table_name, raw_schema, refined_schema)
    - _Requirements: 2.7_
  
  - [x] 2.4 Write property test for composite uniqueness


    - **Property 4: Control table composite uniqueness**
    - **Validates: Requirements 2.7**
  
  - [x] 2.5 Write custom test for INCREMENTAL unique key validation


    - **Property 5: INCREMENTAL mode unique key requirement**
    - **Validates: Requirements 2.8**

- [x] 3. Create audit log and run summary tables


  - [x] 3.1 Write audit log table DDL


    - Create config.dbt_audit_log with all required columns
    - Include run_id, mapping_id, file_path, etag_checksum
    - Include target_table_name, zone, load_mode
    - Include execution timing fields (start_ts, end_ts, duration_seconds)
    - Include data metrics (rows_read, rows_inserted, rows_updated, rows_deleted)
    - Include status, skip_reason, idempotency_decision
    - Include error_code, error_type, error_message
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_
  
  - [x] 3.2 Implement partial unique constraint for audit log


    - Document that Snowflake doesn't support partial unique constraints directly
    - Implement application-level logic to prevent duplicate SUCCESS entries for (file_path, etag_checksum)
    - _Requirements: 6.6_
  
  - [x] 3.3 Write run summary table DDL


    - Create config.dbt_run_summary with run-level aggregation columns
    - Include run_id, run_start_ts, run_end_ts, execution_duration_seconds
    - Include total_mappings, success_count, failed_count, skipped_count
    - Include total_rows_read, total_rows_inserted, total_rows_updated, total_rows_deleted
    - Add unique constraint on run_id
    - _Requirements: 13.6, 13.7_
  
  - [x] 3.4 Write property test for audit log field completeness


    - **Property 18: Audit log field completeness**
    - **Validates: Requirements 6.1, 6.2**

- [x] 4. Create seed data for control table




  - [x] 4.1 Create sample control table CSV seed


    - Define sample mappings for CSV, JSON, and Parquet files
    - Include examples of FULL and INCREMENTAL load modes
    - Include examples with different priority_order values
    - Include examples with file_format_options
    - _Requirements: 2.1, 2.2, 2.3_

- [x] 5. Implement core utility macros





  - [x] 5.1 Implement compute_etag macro


    - Write macro to query stage metadata (filename, size, last_modified)
    - Concatenate metadata fields with delimiter
    - Compute MD5 hash to create stable etag_checksum
    - _Requirements: 3.1, 3.2_
  
  - [x] 5.2 Write property test for etag stability


    - **Property 2: ETag computation stability**
    - **Validates: Requirements 3.1, 3.2**
  
  - [x] 5.3 Implement check_idempotency macro


    - Check if force_reload is true (return FORCE_RELOAD)
    - Check if load_once is true and last_loaded_ts is not null (return SKIP_LOAD_ONCE)
    - Query audit log for (file_path, etag_checksum) with status='SUCCESS'
    - Return SKIP_DUPLICATE if found, NEW_LOAD otherwise
    - _Requirements: 3.3, 3.4, 3.5_
  
  - [x] 5.4 Write property test for idempotent file loading


    - **Property 1: Idempotent file loading**
    - **Validates: Requirements 3.3, 3.4**
  
  - [x] 5.5 Implement get_file_format macro


    - Return default FILE_FORMAT based on file_format value
    - If file_format_options is not null, create temporary FILE_FORMAT with overrides
    - Parse JSON options for delimiter, quote, escape, null_if
    - _Requirements: 5.1, 5.7, 14.2, 14.3_
  
  - [x] 5.6 Write property test for file format options application


    - **Property 10: File format options application**
    - **Validates: Requirements 5.1, 5.7, 14.2, 14.3**
  
  - [x] 5.7 Implement add_audit_entry macro


    - Generate INSERT statement for config.dbt_audit_log
    - Accept all audit log fields as parameters
    - Handle NULL values appropriately
    - _Requirements: 6.1, 6.2_
  
  - [x] 5.8 Implement update_audit_entry macro


    - Generate UPDATE statement for config.dbt_audit_log
    - Update execution_end_ts, duration, row counts, status
    - Update error fields if applicable
    - _Requirements: 6.2, 6.5_

- [x] 6. Implement schema evolution and validation macros
  - [x] 6.1 Implement handle_schema_evolution macro
    - Query file structure from stage
    - Compare with existing table schema
    - If allow_schema_evolution is true, ALTER TABLE to add new columns
    - If allow_schema_evolution is false, raise schema drift error
    - _Requirements: 5.5, 5.6_
  
  - [x] 6.2 Write property test for schema evolution with allow flag
    - **Property 9: Schema evolution with allow flag**
    - **Validates: Requirements 5.5, 5.6**
  
  - [x] 6.3 Implement validate_control_table macro
    - Check all required columns exist
    - Validate CHECK constraints
    - Validate INCREMENTAL mappings have unique_key_columns
    - Validate composite unique constraint
    - Return list of validation errors
    - _Requirements: 8.6_
  
  - [x] 6.4 Implement classify_error macro
    - Parse error message to determine error type
    - Return CONFIG, VALIDATION, RUNTIME, or DATA
    - _Requirements: 16.1_

- [x] 7. Implement RAW zone loading macros



  - [x] 7.1 Implement load_to_raw macro


    - Build RAW table name using deterministic pattern
    - Create RAW table if not exists with metadata columns
    - Call handle_schema_evolution if needed
    - Generate COPY INTO statement with file format
    - Add metadata columns (_load_ts, _source_file, _dbt_run_id, _row_hash)
    - Execute COPY INTO with ON_ERROR = ABORT_STATEMENT
    - Return row count loaded
    - _Requirements: 4.1, 4.2, 9.3, 11.1_
  
  - [x] 7.2 Write property test for RAW zone metadata population


    - **Property 16: RAW zone metadata population**
    - **Validates: Requirements 9.3**
  
  - [x] 7.3 Write property test for deterministic table naming

    - **Property 27: Deterministic table naming**
    - **Validates: Requirements 11.1, 11.2**

- [x] 8. Implement Refined zone loading macros




  - [x] 8.1 Implement deduplicate_raw macro


    - Parse unique_key_columns (comma-delimited)
    - Build ROW_NUMBER() window function with PARTITION BY unique keys
    - Order by _load_ts DESC for LAST_WRITE_WINS, ASC for FIRST_WRITE_WINS
    - Return CTE with deduplicated records (rn = 1)
    - _Requirements: 3.8, 12.5_
  
  - [x] 8.2 Write property test for collision handling strategy


    - **Property 11: Collision handling strategy**
    - **Validates: Requirements 3.8, 12.5**
  
  - [x] 8.3 Implement build_merge_condition macro


    - Parse unique_key_columns (comma-delimited)
    - Generate MERGE ON condition with AND logic for all columns
    - _Requirements: 12.8_
  

  - [ ] 8.4 Write property test for multi-column unique key parsing
    - **Property 15: Multi-column unique key parsing**
    - **Validates: Requirements 12.8**
  
  - [x] 8.5 Implement load_to_refined macro for FULL mode


    - Build Refined table name using deterministic pattern
    - Create Refined table if not exists with metadata columns
    - TRUNCATE Refined table
    - INSERT all records from RAW with metadata
    - Set _insert_ts, _source_raw_table, _is_current, _load_batch_id
    - Return row count inserted
    - _Requirements: 10.2, 12.1, 11.2_


  
  - [ ] 8.6 Write property test for FULL load replacement
    - **Property 13: FULL load replacement**
    - **Validates: Requirements 10.2, 12.1**
  
  - [x] 8.7 Implement load_to_refined macro for INCREMENTAL mode

    - Call deduplicate_raw to handle collisions
    - Build MERGE statement with unique key condition
    - WHEN MATCHED AND hash differs: UPDATE with _update_ts
    - WHEN NOT MATCHED: INSERT with _insert_ts
    - If enable_delete_detection, UPDATE _is_current=FALSE for missing records

    - Return rows inserted, updated, deleted
    - _Requirements: 10.3, 12.2, 12.3, 12.4, 12.6, 12.7_
  

  - [ ] 8.8 Write property test for INCREMENTAL merge semantics
    - **Property 14: INCREMENTAL merge semantics**
    - **Validates: Requirements 12.2, 12.3, 12.4**

  
  - [x] 8.9 Write property test for delete detection behavior


    - **Property 12: Delete detection behavior**
    - **Validates: Requirements 12.6, 12.7**
  
  - [ ] 8.10 Write property test for Refined zone metadata population
    - **Property 17: Refined zone metadata population**
    - **Validates: Requirements 9.4, 9.5**

- [ ] 9. Implement error handling and retry logic
  - [ ] 9.1 Implement retry_with_backoff macro
    - Wrap operation in try/except


    - Classify error type
    - If RUNTIME error, retry up to 3 times with exponential backoff (5s, 10s, 20s)
    - If CONFIG error, raise immediately
    - If VALIDATION or DATA error, log and return error


    - _Requirements: 8.3, 16.4_
  
  - [ ] 9.2 Write property test for RUNTIME error retry
    - **Property 22: RUNTIME error retry**
    - **Validates: Requirements 8.3, 16.4**
  
  - [ ] 9.3 Implement redact_pii macro
    - Scan error_message for PII patterns (email, SSN, credit card)
    - Replace with [REDACTED]
    - Return sanitized error message
    - _Requirements: 6.7_
  
  - [ ] 9.4 Implement handle_mapping_error macro
    - Classify error using classify_error macro


    - If CONFIG: raise and halt execution
    - If VALIDATION: log to audit, mark FAILED, continue
    - If RUNTIME: call retry_with_backoff

    - If DATA: log to audit with details, mark FAILED, continue
    - _Requirements: 16.2, 16.3, 16.4, 16.5_
  
  - [ ] 9.5 Write property tests for error classification
    - **Property 19: Error classification**
    - **Property 20: CONFIG error fail-fast**
    - **Property 21: VALIDATION error continuation**
    - **Property 23: DATA error continuation**
    - **Validates: Requirements 16.1, 16.2, 16.3, 16.5**


- [ ] 10. Implement main load_files run-operation macro
  - [ ] 10.1 Implement run_id generation
    - Generate run_id with format: <pipeline>_<env>_<timestamp>
    - Use invocation_id or timestamp for uniqueness
    - _Requirements: 6.1_
  
  - [ ] 10.2 Implement dry-run validation mode
    - If dry_run=true, validate credentials by testing stage LIST
    - Validate control table schema using validate_control_table macro
    - Validate all active mappings
    - Return validation results without performing loads
    - _Requirements: 8.1_
  

  - [ ] 10.3 Write property test for dry-run validation
    - **Property 25: Dry-run validation**
    - **Validates: Requirements 8.1**
  
  - [ ] 10.4 Implement control table query with ordering
    - Query active mappings from control table
    - Filter by group_tags if specified in args
    - Order by priority_order ASC, then mapping_id ASC
    - _Requirements: 15.1, 15.2, 15.4_


  
  - [ ] 10.5 Write property test for priority-based processing order
    - **Property 3: Priority-based processing order**
    - **Validates: Requirements 15.1, 15.2**
  
  - [ ] 10.6 Write property test for group filtering
    - **Property 26: Group filtering**
    - **Validates: Requirements 15.4**
  
  - [ ] 10.7 Implement file discovery and listing
    - For each mapping, LIST files from stage matching source_file_pattern
    - Handle wildcards and patterns
    - Return list of file paths with metadata
    - _Requirements: 4.2_
  
  - [ ] 10.8 Write property test for missing file resilience
    - **Property 7: Missing file resilience**
    - **Validates: Requirements 4.2, 4.3**
  
  - [ ] 10.9 Implement main load_files orchestration loop
    - Generate run_id
    - If dry_run, run validation and return
    - Query control table for active mappings
    - For each mapping:
      - List files from stage
      - For each file:
        - Compute etag
        - Check idempotency
        - If NEW_LOAD or FORCE_RELOAD:
          - Create audit entry (start)
          - Load to RAW (wrapped in error handling)
          - Load to Refined (wrapped in error handling)
          - Update audit entry (end)
        - If SKIP: create audit entry with skip_reason
    - Generate and write run summary
    - Output summary to dbt log
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_


  
  - [ ] 10.10 Write property test for empty control table handling
    - **Property 6: Empty control table handling**
    - **Validates: Requirements 4.1**
  
  - [ ] 10.11 Write property test for zero-row load auditing
    - **Property 8: Zero-row load auditing**
    - **Validates: Requirements 4.4**
  
  - [ ] 10.12 Write property test for one audit entry per file
    - **Property 28: One audit entry per file**
    - **Validates: Requirements 5.11** (design decision)

- [ ] 11. Implement run summary generation
  - [ ] 11.1 Implement generate_run_summary macro
    - Query audit log for current run_id
    - Aggregate counts by status (SUCCESS, FAILED, SKIPPED)
    - Sum row metrics (rows_read, rows_inserted, rows_updated, rows_deleted)
    - Calculate execution duration
    - Insert into config.dbt_run_summary
    - _Requirements: 13.1, 13.2, 13.3, 13.4, 13.5_
  
  - [ ] 11.2 Write property test for run summary aggregation
    - **Property 24: Run summary aggregation**
    - **Validates: Requirements 13.1, 13.2, 13.3, 13.4**

- [ ] 12. Create integration tests
  - [ ] 12.1 Write idempotent reload integration test
    - Load a file twice with same etag
    - Verify second load is SKIPPED
    - Verify only one SUCCESS entry in audit log
    - _Requirements: 3.3, 3.4_
  
  - [ ] 12.2 Write missing file integration test
    - Create mapping for non-existent file
    - Verify SKIPPED with skip_reason='FILE_NOT_FOUND'
    - Verify pipeline continues with remaining mappings
    - _Requirements: 4.2, 4.3_
  
  - [ ] 12.3 Write format-specific load integration test
    - Load CSV with custom delimiter from file_format_options
    - Load JSON as VARIANT
    - Load Parquet with schema inference
    - Verify data integrity for all formats
    - _Requirements: 5.1, 5.2, 5.3, 5.7, 14.2, 14.3_
  
  - [ ] 12.4 Write FULL vs INCREMENTAL integration test
    - Load initial data with FULL mode
    - Modify source data
    - Reload with INCREMENTAL mode
    - Verify only changed records updated
    - _Requirements: 10.2, 10.3, 12.1, 12.2, 12.3, 12.4_
  
  - [ ] 12.5 Write schema evolution integration test
    - Load file with columns A, B
    - Load file with columns A, B, C (allow_schema_evolution=true)
    - Verify column C added to RAW table
    - Load file with columns A, B, D (allow_schema_evolution=false)
    - Verify schema drift error
    - _Requirements: 5.5, 5.6_
  
  - [ ] 12.6 Write collision handling integration test
    - Load RAW batch with duplicate keys
    - Test LAST_WRITE_WINS keeps row with max _load_ts
    - Test FIRST_WRITE_WINS keeps row with min _load_ts
    - _Requirements: 3.8, 12.5_
  
  - [ ] 12.7 Write delete detection integration test
    - Load initial data
    - Load batch missing some records (enable_delete_detection=true)
    - Verify missing records have _is_current=FALSE
    - Load batch missing records (enable_delete_detection=false)
    - Verify _is_current unchanged
    - _Requirements: 12.6, 12.7_

- [ ] 13. Create documentation
  - [ ] 13.1 Document control table schema and usage
    - Create markdown documentation for all control table columns
    - Provide examples of common mapping configurations
    - Document load_mode options and when to use each
    - Document collision_handling_strategy options
    - Document file_format_options JSON structure
    - _Requirements: 2.1, 2.2, 2.3_
  
  - [ ] 13.2 Document audit log schema and queries
    - Create markdown documentation for all audit log columns
    - Provide example queries for monitoring and troubleshooting
    - Document status values and skip_reason values
    - Document idempotency_decision values
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_
  
  - [ ] 13.3 Document run summary table and dashboarding
    - Create markdown documentation for run summary columns
    - Provide example queries for trend analysis
    - Document how to build monitoring dashboards
    - _Requirements: 13.6, 13.7_
  
  - [ ] 13.4 Create setup and configuration guide
    - Document storage integration setup (preferred)
    - Document SAS token setup with rotation procedure
    - Document service principal setup
    - Document Snowflake grants required
    - Document dbt project configuration
    - Provide troubleshooting guide
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5, 7.6, 7.7_
  
  - [ ] 13.5 Document run-operation invocation
    - Document dbt run-operation load_files command
    - Document dry_run mode
    - Document group filtering
    - Document force_reload option
    - Provide examples for common scenarios
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5_

- [ ] 14. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.
