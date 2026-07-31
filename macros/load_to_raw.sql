-- ============================================================================
-- Macro: load_to_raw
-- ============================================================================
-- 
-- Loads data from external stage files into RAW zone tables.
-- Creates RAW table if not exists, handles schema evolution, and executes
-- COPY INTO with metadata columns.
--
-- RAW Zone Table Naming:
-- Pattern: <database>.raw.<raw_schema>.raw_<target_table_name>
-- Example: analytics.raw.sales.raw_orders
--
-- Metadata Columns Added:
-- - _load_ts: Timestamp when data was loaded
-- - _source_file: Path to source file
-- - _dbt_run_id: Run identifier for traceability
-- - _row_hash: MD5 hash of row data for change detection
--
-- Parameters:
--   - mapping: Dictionary containing control table mapping configuration
--     - database_name: Target database
--     - raw_schema: RAW zone schema
--     - target_table_name: Base table name (without raw_ prefix)
--     - stage_name: External stage name
--     - stage_path: Optional subdirectory within stage
--     - file_format: File format type (CSV, JSON, PARQUET)
--     - file_format_options: JSON with format-specific options
--     - allow_schema_evolution: Whether to auto-add new columns
--   - file_path: Path to file within stage
--   - run_id: Run identifier for this execution
--
-- Returns:
--   - Dictionary with:
--     - rows_loaded: Number of rows loaded
--     - success: Boolean indicating success
--     - error_message: Error message if failed
--
-- Requirements: 4.1, 4.2, 9.3, 11.1
--
-- Property: Property 16 - RAW zone metadata population
-- Property: Property 27 - Deterministic table naming
--
-- Usage:
--   {% set result = load_to_raw(
--       mapping=mapping_dict,
--       file_path='data/sales_2024.csv',
--       run_id='pipeline_prod_20250121_143022'
--   ) %}
-- ============================================================================

{% macro load_to_raw(mapping, file_path, run_id) %}

  {# Validate required parameters #}
  {% if not mapping %}
    {{ exceptions.raise_compiler_error("load_to_raw: mapping is required") }}
  {% endif %}
  {% if not file_path %}
    {{ exceptions.raise_compiler_error("load_to_raw: file_path is required") }}
  {% endif %}
  {% if not run_id %}
    {{ exceptions.raise_compiler_error("load_to_raw: run_id is required") }}
  {% endif %}

  {# Build deterministic RAW table name #}
  {% set database = mapping.database_name | default(target.database) %}
  {% set raw_schema = mapping.raw_schema %}
  {% set target_table = mapping.target_table_name %}
  {% set raw_table_name = database ~ '.raw.' ~ raw_schema ~ '.raw_' ~ target_table %}

  {# Get file format and determine if it's named or inline #}
  {% set file_format_clause = get_file_format(mapping.file_format, mapping.file_format_options) %}
  {% set is_named_format = not file_format_clause.strip().startswith('(') %}
  
  {# Build FILE_FORMAT parameters for different contexts #}
  {% if is_named_format %}
    {# Named format: config.ff_csv #}
    {% set file_format_for_template = "FILE_FORMAT => '" ~ file_format_clause ~ "'" %}
    {% set file_format_for_copy = "FILE_FORMAT = '" ~ file_format_clause ~ "'" %}
  {% else %}
    {# Inline format: (TYPE='CSV', ...) #}
    {% set file_format_for_template = "FILE_FORMAT => " ~ file_format_clause %}
    {% set file_format_for_copy = "FILE_FORMAT = " ~ file_format_clause %}
  {% endif %}

  {# Build stage path components #}
  {% set stage_name = mapping.stage_name %}
  {% if mapping.stage_path %}
    {% set file_pattern = mapping.stage_path ~ '/' ~ file_path %}
    {% set full_stage_path = '@' ~ stage_name ~ '/' ~ mapping.stage_path ~ '/' ~ file_path %}
  {% else %}
    {% set file_pattern = file_path %}
    {% set full_stage_path = '@' ~ stage_name ~ '/' ~ file_path %}
  {% endif %}

  {% set result = {'rows_loaded': 0, 'success': false, 'error_message': none} %}

  {% if execute %}
    
    {# Ensure RAW schema exists #}
    {% set check_schema_sql %}
      SELECT COUNT(*) as schema_exists
      FROM {{ database }}.INFORMATION_SCHEMA.SCHEMATA
      WHERE SCHEMA_NAME = '{{ raw_schema | upper }}'
    {% endset %}
    
    {% set schema_check = run_query(check_schema_sql) %}
    {% set schema_exists = schema_check.rows[0]['SCHEMA_EXISTS'] > 0 if schema_check.rows else false %}
    
    {% if not schema_exists %}
      {{ log("WARNING: RAW schema 'raw." ~ raw_schema ~ "' does not exist. Please create it before running load operations.", info=true) }}
      {{ exceptions.raise_compiler_error("RAW schema 'raw." ~ raw_schema ~ "' does not exist. Create with: CREATE SCHEMA IF NOT EXISTS raw." ~ raw_schema) }}
    {% endif %}

    {# Check if table exists first to determine if we need schema inference #}
    {% set check_table_sql %}
      SELECT COUNT(*) as table_exists
      FROM {{ database }}.INFORMATION_SCHEMA.TABLES
      WHERE TABLE_SCHEMA = '{{ raw_schema | upper }}'
        AND TABLE_NAME = 'RAW_{{ target_table | upper }}'
    {% endset %}

    {% set table_check = run_query(check_table_sql) %}
    {% set table_exists = table_check.rows[0]['TABLE_EXISTS'] > 0 if table_check.rows else false %}

    {% if not table_exists %}
      {# Table doesn't exist, create it with inferred schema from file #}
      {# For CSV/Parquet, we can infer schema. For JSON, we use VARIANT #}
      
      {% if mapping.file_format == 'JSON' %}
        {# JSON: Create table with VARIANT column #}
        {% set create_json_table_sql %}
          CREATE TABLE IF NOT EXISTS {{ raw_table_name }} (
            json_data VARIANT,
            _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
            _source_file VARCHAR(1000),
            _dbt_run_id VARCHAR(200),
            _row_hash VARCHAR(64)
          )
        {% endset %}
        {% do run_query(create_json_table_sql) %}
        {{ log("Created RAW table " ~ raw_table_name ~ " with VARIANT column for JSON", info=true) }}
      
      {% else %}
        {# CSV/Parquet: Create table with schema inference #}
        {# Use CREATE TABLE USING TEMPLATE to infer schema #}
        {% set infer_schema_sql %}
          CREATE TABLE IF NOT EXISTS {{ raw_table_name }}
          USING TEMPLATE (
            SELECT *
            FROM {{ full_stage_path }}
            {{ file_format_for_template }}
          )
        {% endset %}
        
        {# Try to create with schema inference #}
        {% set create_result = run_query(infer_schema_sql) %}
        
        {# Add metadata columns #}
        {% set add_metadata_sql %}
          ALTER TABLE {{ raw_table_name }}
          ADD COLUMN IF NOT EXISTS "_load_ts" TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
          ADD COLUMN IF NOT EXISTS "_source_file" VARCHAR(1000),
          ADD COLUMN IF NOT EXISTS "_dbt_run_id" VARCHAR(200),
          ADD COLUMN IF NOT EXISTS "_row_hash" VARCHAR(64)
        {% endset %}
        {% do run_query(add_metadata_sql) %}
        
        {{ log("Created RAW table " ~ raw_table_name ~ " with inferred schema", info=true) }}
      {% endif %}
    {% endif %}

    {# Handle schema evolution if enabled #}
    {% if mapping.allow_schema_evolution %}
      {% set evolution_result = handle_schema_evolution(
        raw_table_name,
        stage_name,
        file_pattern,
        mapping.file_format,
        mapping.file_format_options,
        mapping.allow_schema_evolution
      ) %}
      
      {% if evolution_result.columns_added > 0 %}
        {{ log("Schema evolution: Added " ~ evolution_result.columns_added ~ " new columns to " ~ raw_table_name, info=true) }}
      {% endif %}
    {% endif %}

    {# Execute COPY INTO with metadata #}
    {% if mapping.file_format == 'JSON' %}
      {# JSON: Load into VARIANT column #}
      {% set copy_sql %}
        COPY INTO {{ raw_table_name }} (
          json_data,
          _load_ts,
          _source_file,
          _dbt_run_id,
          _row_hash
        )
        FROM (
          SELECT 
            $1 AS json_data,
            CURRENT_TIMESTAMP() AS _load_ts,
            '{{ file_path }}' AS _source_file,
            '{{ run_id }}' AS _dbt_run_id,
            MD5(TO_VARCHAR($1)) AS _row_hash
          FROM {{ full_stage_path }}
        )
        {{ file_format_for_copy }}
        ON_ERROR = ABORT_STATEMENT
      {% endset %}
    
    {% else %}
      {# CSV/Parquet: Load with all columns #}
      {# Get column list from table (excluding metadata columns) #}
      {% set get_columns_sql %}
        SELECT COLUMN_NAME
        FROM {{ database }}.INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = '{{ raw_schema | upper }}'
          AND TABLE_NAME = 'RAW_{{ target_table | upper }}'
          AND COLUMN_NAME NOT LIKE '\\_%%' ESCAPE '\\'
        ORDER BY ORDINAL_POSITION
      {% endset %}
      
      {% set columns_result = run_query(get_columns_sql) %}
      {% set data_columns = [] %}
      {% for row in columns_result.rows %}
        {% do data_columns.append(row['COLUMN_NAME']) %}
      {% endfor %}

      {# Build COPY INTO with explicit column mapping #}
      {% set copy_sql %}
        COPY INTO {{ raw_table_name }} (
          {% for col in data_columns %}
            "{{ col }}",
          {% endfor %}
          "_load_ts",
          "_source_file",
          "_dbt_run_id",
          "_row_hash"
        )
        FROM (
          SELECT 
            {% for i in range(data_columns | length) %}
              ${{ i + 1 }} AS "{{ data_columns[i] }}",
            {% endfor %}
            CURRENT_TIMESTAMP() AS "_load_ts",
            '{{ file_path }}' AS "_source_file",
            '{{ run_id }}' AS "_dbt_run_id",
            MD5(TO_JSON(OBJECT_CONSTRUCT(
              {% for i in range(data_columns | length) %}
                '{{ data_columns[i] }}', ${{ i + 1 }}{{ ',' if not loop.last else '' }}
              {% endfor %}
            ))) AS "_row_hash"
          FROM {{ full_stage_path }}
        )
        {{ file_format_for_copy }}
        ON_ERROR = ABORT_STATEMENT
      {% endset %}
    {% endif %}

    {# Execute COPY INTO and capture row count #}
    {% do run_query(copy_sql) %}
    
    {# Get row count from last COPY operation #}
    {# Use exact match on file_name to avoid mixing rows when patterns overlap #}
    {% set get_row_count_sql %}
      SELECT 
        rows_loaded,
        rows_parsed,
        file_name,
        status
      FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()))
      WHERE file_name = '{{ full_stage_path }}'
         OR file_name LIKE '%/{{ file_path }}'
      LIMIT 1
    {% endset %}
    
    {% set row_count_result = run_query(get_row_count_sql) %}
    
    {% if row_count_result.rows | length > 0 %}
      {% set rows_loaded = row_count_result.rows[0]['ROWS_LOADED'] %}
      {% set status = row_count_result.rows[0]['STATUS'] %}
      
      {% if status == 'LOADED' %}
        {% do result.update({'rows_loaded': rows_loaded, 'success': true}) %}
        {{ log("Loaded " ~ rows_loaded ~ " rows from " ~ file_path ~ " to " ~ raw_table_name, info=true) }}
      {% else %}
        {% do result.update({'success': false, 'error_message': 'COPY status: ' ~ status}) %}
      {% endif %}
    {% else %}
      {# No result from RESULT_SCAN, assume success with 0 rows #}
      {% do result.update({'rows_loaded': 0, 'success': true}) %}
      {{ log("Loaded 0 rows from " ~ file_path ~ " to " ~ raw_table_name, info=true) }}
    {% endif %}

  {% endif %}

  {{ return(result) }}

{% endmacro %}
