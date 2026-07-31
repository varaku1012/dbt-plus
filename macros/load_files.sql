-- ============================================================================
-- Macro: load_files (Main Run-Operation)
-- ============================================================================
--
-- Main orchestration macro that loads files from ADLS to Snowflake.
-- Implements metadata-driven ingestion with idempotency, error handling, and auditing.
--
-- This is a dbt run-operation macro invoked via: dbt run-operation load_files
--
-- Arguments (passed via --args):
--   - dry_run (boolean): Validation only, no loads (default: false)
--   - group (string): Filter by group_tags (optional)
--   - force_reload (boolean): Override idempotency (default: false)
--   - max_files (integer): Limit files per mapping (optional)
--   - warehouse (string): Warehouse to use (optional)
--   - statement_timeout (integer): Timeout in seconds (optional)
--
-- Requirements: 1.1, 1.2, 1.3, 1.4, 1.5
--
-- Properties: Multiple (see design document)
--
-- Usage:
--   dbt run-operation load_files
--   dbt run-operation load_files --args '{dry_run: true}'
--   dbt run-operation load_files --args '{group: "daily", max_files: 100}'
-- ============================================================================

{% macro load_files(dry_run=false, group=none, force_reload=false, max_files=none, warehouse=none, statement_timeout=none) %}

  {% if execute %}
    
    {# ========================================================================
       STEP 1: Generate Run ID
       ======================================================================== #}
    
    {% set timestamp = modules.datetime.datetime.now().strftime('%Y%m%d_%H%M%S') %}
    {% set env = target.name | default('dev') %}
    {% set run_id = 'load_files_' ~ env ~ '_' ~ timestamp %}
    
    {{ log("", info=true) }}
    {{ log("=" * 80, info=true) }}
    {{ log("DBT ADLS Snowflake Loader", info=true) }}
    {{ log("Run ID: " ~ run_id, info=true) }}
    {{ log("Environment: " ~ env, info=true) }}
    {{ log("Dry Run: " ~ dry_run, info=true) }}
    {% if group %}
      {{ log("Group Filter: " ~ group, info=true) }}
    {% endif %}
    {% if max_files %}
      {{ log("Max Files Per Mapping: " ~ max_files, info=true) }}
    {% endif %}
    {{ log("=" * 80, info=true) }}
    {{ log("", info=true) }}
    
    {# ========================================================================
       STEP 2: Pre-Flight Validation
       ======================================================================== #}
    
    {{ log("Pre-flight validation...", info=true) }}
    
    {# Set warehouse if specified #}
    {% if warehouse %}
      {% set use_warehouse_sql = "USE WAREHOUSE " ~ warehouse %}
      {% do run_query(use_warehouse_sql) %}
      {{ log("Using warehouse: " ~ warehouse, info=true) }}
    {% endif %}
    
    {# Set statement timeout if specified #}
    {% if statement_timeout %}
      {% set set_timeout_sql = "ALTER SESSION SET STATEMENT_TIMEOUT_IN_SECONDS = " ~ statement_timeout %}
      {% do run_query(set_timeout_sql) %}
      {{ log("Statement timeout set to: " ~ statement_timeout ~ " seconds", info=true) }}
    {% endif %}
    
    {# Validate control table schema #}
    {% set validation_result = validate_control_table() %}
    {% if validation_result.errors | length > 0 %}
      {{ log("Control table validation failed:", info=true) }}
      {% for error in validation_result.errors %}
        {{ log("  - " ~ error, info=true) }}
      {% endfor %}
      {{ exceptions.raise_compiler_error("Control table validation failed. See errors above.") }}
    {% endif %}
    {{ log("Control table validation: PASSED", info=true) }}
    
    {# If dry_run, exit after validation #}
    {% if dry_run %}
      {{ log("", info=true) }}
      {{ log("Dry run complete - validation passed. No loads performed.", info=true) }}
      {{ log("", info=true) }}
      {{ return({'status': 'dry_run_complete', 'run_id': run_id}) }}
    {% endif %}
    
    {# ========================================================================
       STEP 3: Query Control Table
       ======================================================================== #}
    
    {{ log("Querying control table for active mappings...", info=true) }}
    
    {% set control_query %}
      SELECT 
        mapping_id,
        stage_name,
        stage_path,
        source_file_pattern,
        database_name,
        raw_schema,
        refined_schema,
        target_table_name,
        file_format,
        file_format_options,
        load_mode,
        unique_key_columns,
        collision_handling_strategy,
        allow_schema_evolution,
        enable_delete_detection,
        load_once,
        last_loaded_ts,
        etag_checksum,
        force_reload AS mapping_force_reload,
        priority_order,
        group_tags
      FROM config.file_load_control
      WHERE is_active = TRUE
        {% if group %}
          AND (group_tags LIKE '%{{ group }}%' OR group_tags IS NULL)
        {% endif %}
      ORDER BY priority_order ASC, mapping_id ASC
    {% endset %}
    
    {% set mappings_result = run_query(control_query) %}
    {% set mappings = mappings_result.rows %}
    
    {% if mappings | length == 0 %}
      {{ log("No active mappings found in control table.", info=true) }}
      {{ log("", info=true) }}
      {{ return({'status': 'no_mappings', 'run_id': run_id}) }}
    {% endif %}
    
    {{ log("Found " ~ mappings | length ~ " active mapping(s)", info=true) }}
    {{ log("", info=true) }}
    
    {# ========================================================================
       STEP 4: Process Each Mapping
       ======================================================================== #}
    
    {% set run_start_ts = modules.datetime.datetime.now() %}
    {% set total_files_processed = 0 %}
    {% set total_files_skipped = 0 %}
    {% set total_files_failed = 0 %}
    
    {% for mapping in mappings %}
      
      {{ log("-" * 80, info=true) }}
      {{ log("Processing Mapping " ~ mapping.MAPPING_ID ~ ": " ~ mapping.TARGET_TABLE_NAME, info=true) }}
      {{ log("  Stage: " ~ mapping.STAGE_NAME, info=true) }}
      {{ log("  Pattern: " ~ mapping.SOURCE_FILE_PATTERN, info=true) }}
      {{ log("  Load Mode: " ~ mapping.LOAD_MODE, info=true) }}
      {{ log("-" * 80, info=true) }}
      
      {# Build stage path #}
      {% if mapping.STAGE_PATH %}
        {% set stage_location = '@' ~ mapping.STAGE_NAME ~ '/' ~ mapping.STAGE_PATH ~ '/' %}
        {% set file_pattern = mapping.STAGE_PATH ~ '/' ~ mapping.SOURCE_FILE_PATTERN %}
      {% else %}
        {% set stage_location = '@' ~ mapping.STAGE_NAME ~ '/' %}
        {% set file_pattern = mapping.SOURCE_FILE_PATTERN %}
      {% endif %}
      
      {# List files from stage #}
      {{ log("Listing files from stage...", info=true) }}
      
      {% set list_files_sql %}
        SELECT 
          metadata$filename AS file_name,
          metadata$file_size AS file_size,
          metadata$file_last_modified AS file_last_modified
        FROM @{{ mapping.STAGE_NAME }}
        WHERE metadata$filename LIKE '{{ file_pattern }}'
        {% if max_files %}
          LIMIT {{ max_files }}
        {% endif %}
      {% endset %}
      
      {% set files_result = run_query(list_files_sql) %}
      {% set files = files_result.rows %}
      
      {% if files | length == 0 %}
        {{ log("No files found matching pattern: " ~ mapping.SOURCE_FILE_PATTERN, info=true) }}
        
        {# Create SKIPPED audit entry for mapping with no files #}
        {% set audit_sql %}
          INSERT INTO config.dbt_audit_log (
            run_id,
            mapping_id,
            source_file_pattern,
            file_path,
            target_table_name,
            zone,
            load_mode,
            execution_start_ts,
            status,
            skip_reason,
            created_ts
          ) VALUES (
            '{{ run_id }}',
            {{ mapping.MAPPING_ID }},
            '{{ mapping.SOURCE_FILE_PATTERN }}',
            '{{ file_pattern }}',
            '{{ mapping.TARGET_TABLE_NAME }}',
            'RAW',
            '{{ mapping.LOAD_MODE }}',
            CURRENT_TIMESTAMP(),
            'SKIPPED',
            'FILE_NOT_FOUND',
            CURRENT_TIMESTAMP()
          )
        {% endset %}
        {% do run_query(audit_sql) %}
        
        {% set total_files_skipped = total_files_skipped + 1 %}
        {{ log("", info=true) }}
        {% continue %}
      {% endif %}
      
      {{ log("Found " ~ files | length ~ " file(s)", info=true) }}
      
      {# Process each file #}
      {% for file in files %}
        
        {% set file_path = file.FILE_NAME %}
        {{ log("", info=true) }}
        {{ log("  Processing file: " ~ file_path, info=true) }}
        
        {# Compute etag from file metadata #}
        {% set etag_string = file_path ~ '|' ~ file.FILE_SIZE ~ '|' ~ file.FILE_LAST_MODIFIED %}
        {% set etag_checksum = modules.hashlib.md5(etag_string.encode()).hexdigest() %}
        {{ log("    ETag: " ~ etag_checksum, info=true) }}
        
        {# Check idempotency #}
        {% set idempotency_decision = check_idempotency(
          file_path,
          etag_checksum,
          mapping.LOAD_ONCE,
          mapping.LAST_LOADED_TS,
          force_reload or mapping.MAPPING_FORCE_RELOAD
        ) %}
        
        {{ log("    Idempotency Decision: " ~ idempotency_decision, info=true) }}
        
        {# Handle SKIP decisions #}
        {% if idempotency_decision in ['SKIP_DUPLICATE', 'SKIP_LOAD_ONCE'] %}
          
          {% set skip_reason = 'ALREADY_LOADED' if idempotency_decision == 'SKIP_DUPLICATE' else 'LOAD_ONCE_COMPLETED' %}
          
          {# Create SKIPPED audit entry #}
          {% set audit_sql %}
            INSERT INTO config.dbt_audit_log (
              run_id,
              mapping_id,
              source_file_pattern,
              file_path,
              etag_checksum,
              target_table_name,
              zone,
              load_mode,
              execution_start_ts,
              status,
              skip_reason,
              idempotency_decision,
              created_ts
            ) VALUES (
              '{{ run_id }}',
              {{ mapping.MAPPING_ID }},
              '{{ mapping.SOURCE_FILE_PATTERN }}',
              '{{ file_path }}',
              '{{ etag_checksum }}',
              '{{ mapping.TARGET_TABLE_NAME }}',
              'RAW',
              '{{ mapping.LOAD_MODE }}',
              CURRENT_TIMESTAMP(),
              'SKIPPED',
              '{{ skip_reason }}',
              '{{ idempotency_decision }}',
              CURRENT_TIMESTAMP()
            )
          {% endset %}
          {% do run_query(audit_sql) %}
          
          {% set total_files_skipped = total_files_skipped + 1 %}
          {{ log("    Status: SKIPPED (" ~ skip_reason ~ ")", info=true) }}
          {% continue %}
        {% endif %}
        
        {# Create audit entry (IN_PROGRESS) #}
        {% set create_audit_sql %}
          INSERT INTO config.dbt_audit_log (
            run_id,
            mapping_id,
            source_file_pattern,
            file_path,
            etag_checksum,
            target_table_name,
            zone,
            load_mode,
            execution_start_ts,
            status,
            idempotency_decision,
            created_ts
          ) VALUES (
            '{{ run_id }}',
            {{ mapping.MAPPING_ID }},
            '{{ mapping.SOURCE_FILE_PATTERN }}',
            '{{ file_path }}',
            '{{ etag_checksum }}',
            '{{ mapping.TARGET_TABLE_NAME }}',
            'RAW',
            '{{ mapping.LOAD_MODE }}',
            CURRENT_TIMESTAMP(),
            'IN_PROGRESS',
            '{{ idempotency_decision }}',
            CURRENT_TIMESTAMP()
          )
        {% endset %}
        {% do run_query(create_audit_sql) %}
        
        {# Get audit_id for updates #}
        {% set get_audit_id_sql %}
          SELECT audit_id
          FROM config.dbt_audit_log
          WHERE run_id = '{{ run_id }}'
            AND file_path = '{{ file_path }}'
            AND etag_checksum = '{{ etag_checksum }}'
          ORDER BY created_ts DESC
          LIMIT 1
        {% endset %}
        {% set audit_id_result = run_query(get_audit_id_sql) %}
        {% set audit_id = audit_id_result.rows[0].AUDIT_ID %}
        
        {# Load operations (with error handling) #}
        {% set load_success = false %}
        {% set error_occurred = false %}
        {% set error_message = none %}
        
        {# Note: dbt/Jinja doesn't have native try/except #}
        {# In production, wrap this in Python error handling #}
        {# For now, we'll proceed with the load and handle errors via status checks #}
        
        {{ log("    Loading to RAW zone...", info=true) }}
        
        {# Convert mapping row to dictionary for macro calls #}
        {% set mapping_dict = {
          'database_name': mapping.DATABASE_NAME,
          'raw_schema': mapping.RAW_SCHEMA,
          'refined_schema': mapping.REFINED_SCHEMA,
          'target_table_name': mapping.TARGET_TABLE_NAME,
          'stage_name': mapping.STAGE_NAME,
          'stage_path': mapping.STAGE_PATH,
          'file_format': mapping.FILE_FORMAT,
          'file_format_options': mapping.FILE_FORMAT_OPTIONS,
          'allow_schema_evolution': mapping.ALLOW_SCHEMA_EVOLUTION,
          'load_mode': mapping.LOAD_MODE,
          'unique_key_columns': mapping.UNIQUE_KEY_COLUMNS,
          'collision_handling_strategy': mapping.COLLISION_HANDLING_STRATEGY,
          'enable_delete_detection': mapping.ENABLE_DELETE_DETECTION
        } %}
        
        {# Load to RAW #}
        {% set raw_result = load_to_raw(mapping_dict, file_path, run_id) %}
        
        {% if raw_result.success %}
          {{ log("    RAW load complete: " ~ raw_result.rows_loaded ~ " rows", info=true) }}
          
          {{ log("    Loading to Refined zone...", info=true) }}
          
          {# Load to Refined #}
          {% set refined_result = load_to_refined(mapping_dict, run_id) %}
          
          {% if refined_result.success %}
            {{ log("    Refined load complete: " ~ refined_result.rows_inserted ~ " inserted, " ~ refined_result.rows_updated ~ " updated, " ~ refined_result.rows_deleted ~ " deleted", info=true) }}
            
            {# Update audit entry (SUCCESS) #}
            {% set update_audit_sql %}
              UPDATE config.dbt_audit_log
              SET 
                status = 'SUCCESS',
                execution_end_ts = CURRENT_TIMESTAMP(),
                execution_duration_seconds = DATEDIFF(SECOND, execution_start_ts, CURRENT_TIMESTAMP()),
                rows_read = {{ raw_result.rows_loaded }},
                rows_inserted = {{ refined_result.rows_inserted }},
                rows_updated = {{ refined_result.rows_updated }},
                rows_deleted = {{ refined_result.rows_deleted }}
              WHERE audit_id = {{ audit_id }}
            {% endset %}
            {% do run_query(update_audit_sql) %}
            
            {% set total_files_processed = total_files_processed + 1 %}
            {{ log("    Status: SUCCESS", info=true) }}
            
          {% else %}
            {# Refined load failed #}
            {% set update_audit_sql %}
              UPDATE config.dbt_audit_log
              SET 
                status = 'FAILED',
                error_type = 'DATA',
                error_message = '{{ refined_result.error_message | replace("'", "''") }}',
                execution_end_ts = CURRENT_TIMESTAMP(),
                execution_duration_seconds = DATEDIFF(SECOND, execution_start_ts, CURRENT_TIMESTAMP())
              WHERE audit_id = {{ audit_id }}
            {% endset %}
            {% do run_query(update_audit_sql) %}
            
            {% set total_files_failed = total_files_failed + 1 %}
            {{ log("    Status: FAILED (Refined load)", info=true) }}
          {% endif %}
          
        {% else %}
          {# RAW load failed #}
          {% set update_audit_sql %}
            UPDATE config.dbt_audit_log
            SET 
              status = 'FAILED',
              error_type = 'DATA',
              error_message = '{{ raw_result.error_message | replace("'", "''") }}',
              execution_end_ts = CURRENT_TIMESTAMP(),
              execution_duration_seconds = DATEDIFF(SECOND, execution_start_ts, CURRENT_TIMESTAMP())
            WHERE audit_id = {{ audit_id }}
          {% endset %}
          {% do run_query(update_audit_sql) %}
          
          {% set total_files_failed = total_files_failed + 1 %}
          {{ log("    Status: FAILED (RAW load)", info=true) }}
        {% endif %}
        
      {% endfor %}  {# End file loop #}
      
      {{ log("", info=true) }}
      
    {% endfor %}  {# End mapping loop #}
    
    {# ========================================================================
       STEP 5: Generate Run Summary
       ======================================================================== #}
    
    {{ log("", info=true) }}
    {{ log("Generating run summary...", info=true) }}
    
    {% set summary = generate_run_summary(run_id) %}
    
    {{ log("", info=true) }}
    {{ log("Load files operation complete.", info=true) }}
    {{ log("", info=true) }}
    
    {{ return({
      'status': 'complete',
      'run_id': run_id,
      'summary': summary
    }) }}
    
  {% endif %}

{% endmacro %}
