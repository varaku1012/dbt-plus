-- ============================================================================
-- Macro: load_to_refined
-- ============================================================================
-- 
-- Loads data from RAW zone to Refined zone using either FULL or INCREMENTAL mode.
--
-- FULL Mode:
-- - TRUNCATE Refined table
-- - INSERT all records from current RAW batch
-- - Set metadata: _insert_ts, _source_raw_table, _is_current=TRUE, _load_batch_id
--
-- INCREMENTAL Mode:
-- - Deduplicate RAW batch based on collision_handling_strategy
-- - MERGE into Refined table on unique_key_columns
-- - WHEN MATCHED AND hash differs: UPDATE with _update_ts
-- - WHEN NOT MATCHED: INSERT with _insert_ts
-- - If enable_delete_detection: UPDATE _is_current=FALSE for missing records
--
-- Refined Zone Table Naming:
-- Pattern: <database>.refined.<refined_schema>.refined_<target_table_name>
-- Example: analytics.refined.sales.refined_orders
--
-- Metadata Columns:
-- - _insert_ts: Timestamp when record was first inserted
-- - _update_ts: Timestamp when record was last updated
-- - _record_hash: Hash of record data for change detection
-- - _source_raw_table: Name of source RAW table
-- - _is_current: Boolean indicating if record is current (for delete detection)
-- - _load_batch_id: Run identifier for this load batch
--
-- Parameters:
--   - mapping: Dictionary containing control table mapping configuration
--     - database_name: Target database
--     - raw_schema: RAW zone schema
--     - refined_schema: Refined zone schema
--     - target_table_name: Base table name (without refined_ prefix)
--     - load_mode: 'FULL' or 'INCREMENTAL'
--     - unique_key_columns: Comma-delimited for INCREMENTAL mode
--     - collision_handling_strategy: 'LAST_WRITE_WINS' or 'FIRST_WRITE_WINS'
--     - enable_delete_detection: Boolean for INCREMENTAL mode
--   - run_id: Run identifier for this execution
--
-- Returns:
--   - Dictionary with:
--     - rows_inserted: Number of rows inserted
--     - rows_updated: Number of rows updated
--     - rows_deleted: Number of rows marked as deleted
--     - success: Boolean indicating success
--     - error_message: Error message if failed
--
-- Requirements: 10.2, 10.3, 12.1, 12.2, 12.3, 12.4, 12.6, 12.7, 11.2
--
-- Property: Property 13 - FULL load replacement
-- Property: Property 14 - INCREMENTAL merge semantics
-- Property: Property 12 - Delete detection behavior
-- Property: Property 17 - Refined zone metadata population
--
-- Usage:
--   {% set result = load_to_refined(
--       mapping=mapping_dict,
--       run_id='pipeline_prod_20250121_143022'
--   ) %}
-- ============================================================================

{% macro load_to_refined(mapping, run_id) %}

  {# Validate required parameters #}
  {% if not mapping %}
    {{ exceptions.raise_compiler_error("load_to_refined: mapping is required") }}
  {% endif %}
  {% if not run_id %}
    {{ exceptions.raise_compiler_error("load_to_refined: run_id is required") }}
  {% endif %}

  {# Build deterministic table names #}
  {% set database = mapping.database_name | default(target.database) %}
  {% set raw_schema = mapping.raw_schema %}
  {% set refined_schema = mapping.refined_schema %}
  {% set target_table = mapping.target_table_name %}
  {% set raw_table_name = database ~ '.raw.' ~ raw_schema ~ '.raw_' ~ target_table %}
  {% set refined_table_name = database ~ '.refined.' ~ refined_schema ~ '.refined_' ~ target_table %}

  {% set result = {
    'rows_inserted': 0,
    'rows_updated': 0,
    'rows_deleted': 0,
    'success': false,
    'error_message': none
  } %}

  {% if execute %}
    
    {# Ensure Refined schema exists #}
    {% set check_schema_sql %}
      SELECT COUNT(*) as schema_exists
      FROM {{ database }}.INFORMATION_SCHEMA.SCHEMATA
      WHERE SCHEMA_NAME = '{{ refined_schema | upper }}'
    {% endset %}
    
    {% set schema_check = run_query(check_schema_sql) %}
    {% set schema_exists = schema_check.rows[0]['SCHEMA_EXISTS'] > 0 if schema_check.rows else false %}
    
    {% if not schema_exists %}
      {{ log("WARNING: Refined schema 'refined." ~ refined_schema ~ "' does not exist. Please create it before running load operations.", info=true) }}
      {{ exceptions.raise_compiler_error("Refined schema 'refined." ~ refined_schema ~ "' does not exist. Create with: CREATE SCHEMA IF NOT EXISTS refined." ~ refined_schema) }}
    {% endif %}
    
    {# Create Refined table if not exists (clone structure from RAW) #}
    {% set create_refined_sql %}
      CREATE TABLE IF NOT EXISTS {{ refined_table_name }} LIKE {{ raw_table_name }}
    {% endset %}
    {% do run_query(create_refined_sql) %}

    {# Add Refined-specific metadata columns if they don't exist #}
    {% set add_metadata_sql %}
      ALTER TABLE {{ refined_table_name }}
      ADD COLUMN IF NOT EXISTS "_insert_ts" TIMESTAMP_NTZ,
      ADD COLUMN IF NOT EXISTS "_update_ts" TIMESTAMP_NTZ,
      ADD COLUMN IF NOT EXISTS "_record_hash" VARCHAR(64),
      ADD COLUMN IF NOT EXISTS "_source_raw_table" VARCHAR(200),
      ADD COLUMN IF NOT EXISTS "_is_current" BOOLEAN DEFAULT TRUE,
      ADD COLUMN IF NOT EXISTS "_load_batch_id" VARCHAR(200)
    {% endset %}
    {% do run_query(add_metadata_sql) %}

    {# Execute load based on mode #}
    {% if mapping.load_mode == 'FULL' %}
      
      {# ===== FULL MODE ===== #}
      {{ log("Loading to Refined (FULL mode): " ~ refined_table_name, info=true) }}

      {# TRUNCATE Refined table #}
      {% set truncate_sql %}
        TRUNCATE TABLE {{ refined_table_name }}
      {% endset %}
      {% do run_query(truncate_sql) %}

      {# INSERT all records from current RAW batch #}
      {# Get column list from RAW table (excluding metadata columns) #}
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

      {# Build INSERT statement #}
      {% set insert_sql %}
        INSERT INTO {{ refined_table_name }} (
          {% for col in data_columns %}
            "{{ col }}",
          {% endfor %}
          "_insert_ts",
          "_update_ts",
          "_record_hash",
          "_source_raw_table",
          "_is_current",
          "_load_batch_id"
        )
        SELECT 
          {% for col in data_columns %}
            "{{ col }}",
          {% endfor %}
          CURRENT_TIMESTAMP() AS "_insert_ts",
          NULL AS "_update_ts",
          "_row_hash" AS "_record_hash",
          '{{ raw_table_name }}' AS "_source_raw_table",
          TRUE AS "_is_current",
          '{{ run_id }}' AS "_load_batch_id"
        FROM {{ raw_table_name }}
        WHERE "_dbt_run_id" = '{{ run_id }}'
      {% endset %}

      {% do run_query(insert_sql) %}

      {# Get row count #}
      {% set get_row_count_sql %}
        SELECT COUNT(*) AS row_count
        FROM {{ refined_table_name }}
        WHERE "_load_batch_id" = '{{ run_id }}'
      {% endset %}
      
      {% set row_count_result = run_query(get_row_count_sql) %}
      {% set rows_inserted = row_count_result.rows[0]['ROW_COUNT'] %}
      
      {% do result.update({
        'rows_inserted': rows_inserted,
        'rows_updated': 0,
        'rows_deleted': 0,
        'success': true
      }) %}
      
      {{ log("FULL load complete: " ~ rows_inserted ~ " rows inserted", info=true) }}

    {% elif mapping.load_mode == 'INCREMENTAL' %}
      
      {# ===== INCREMENTAL MODE ===== #}
      {{ log("Loading to Refined (INCREMENTAL mode): " ~ refined_table_name, info=true) }}

      {# Validate unique_key_columns is provided #}
      {% if not mapping.unique_key_columns %}
        {{ exceptions.raise_compiler_error("INCREMENTAL mode requires unique_key_columns") }}
      {% endif %}

      {# Deduplicate RAW batch based on collision strategy #}
      {% set deduped_raw = deduplicate_raw(
        raw_table_name,
        mapping.unique_key_columns,
        mapping.collision_handling_strategy | default('LAST_WRITE_WINS'),
        run_id
      ) %}

      {# Build MERGE condition #}
      {% set merge_condition = build_merge_condition(
        mapping.unique_key_columns,
        'src',
        'tgt'
      ) %}

      {# Get column list for MERGE #}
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

      {# Execute MERGE statement #}
      {% set merge_sql %}
        MERGE INTO {{ refined_table_name }} AS tgt
        USING {{ deduped_raw }} AS src
        ON {{ merge_condition }}
        WHEN MATCHED AND src."_row_hash" != tgt."_record_hash" THEN
          UPDATE SET
            {% for col in data_columns %}
              tgt."{{ col }}" = src."{{ col }}",
            {% endfor %}
            tgt."_update_ts" = CURRENT_TIMESTAMP(),
            tgt."_record_hash" = src."_row_hash",
            tgt."_load_batch_id" = '{{ run_id }}'
        WHEN NOT MATCHED THEN
          INSERT (
            {% for col in data_columns %}
              "{{ col }}",
            {% endfor %}
            "_insert_ts",
            "_update_ts",
            "_record_hash",
            "_source_raw_table",
            "_is_current",
            "_load_batch_id"
          )
          VALUES (
            {% for col in data_columns %}
              src."{{ col }}",
            {% endfor %}
            CURRENT_TIMESTAMP(),
            NULL,
            src."_row_hash",
            '{{ raw_table_name }}',
            TRUE,
            '{{ run_id }}'
          )
      {% endset %}

      {% do run_query(merge_sql) %}

      {# Get MERGE statistics #}
      {% set get_merge_stats_sql %}
        SELECT 
          number_of_rows_inserted,
          number_of_rows_updated
        FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()))
      {% endset %}
      
      {% set merge_stats = run_query(get_merge_stats_sql) %}
      {% if merge_stats.rows | length > 0 %}
        {% set rows_inserted = merge_stats.rows[0]['NUMBER_OF_ROWS_INSERTED'] %}
        {% set rows_updated = merge_stats.rows[0]['NUMBER_OF_ROWS_UPDATED'] %}
      {% else %}
        {% set rows_inserted = 0 %}
        {% set rows_updated = 0 %}
      {% endif %}

      {% set rows_deleted = 0 %}

      {# Handle delete detection if explicitly enabled #}
      {% if mapping.enable_delete_detection == true %}
        {{ log("Applying delete detection for mapping " ~ mapping.target_table_name, info=true) }}
        
        {# Delete detection scoped to current mapping's unique keys only #}
        {% set delete_detection_sql %}
          UPDATE {{ refined_table_name }} AS tgt
          SET 
            "_is_current" = FALSE,
            "_update_ts" = CURRENT_TIMESTAMP()
          WHERE tgt."_is_current" = TRUE
            AND NOT EXISTS (
              SELECT 1 
              FROM {{ deduped_raw }} AS src
              WHERE {{ merge_condition }}
            )
        {% endset %}
        
        {% do run_query(delete_detection_sql) %}
        
        {# Get count of deleted records from UPDATE result #}
        {% set get_deleted_count_sql %}
          SELECT 
            COALESCE(number_of_rows_updated, 0) AS deleted_count
          FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()))
        {% endset %}
        
        {% set deleted_result = run_query(get_deleted_count_sql) %}
        {% if deleted_result.rows | length > 0 %}
          {% set rows_deleted = deleted_result.rows[0]['DELETED_COUNT'] %}
        {% endif %}
        
        {{ log("Delete detection marked " ~ rows_deleted ~ " records as not current", info=true) }}
      {% else %}
        {{ log("Delete detection disabled for this mapping", info=true) }}
      {% endif %}

      {% do result.update({
        'rows_inserted': rows_inserted,
        'rows_updated': rows_updated,
        'rows_deleted': rows_deleted,
        'success': true
      }) %}
      
      {{ log("INCREMENTAL load complete: " ~ rows_inserted ~ " inserted, " ~ rows_updated ~ " updated, " ~ rows_deleted ~ " deleted", info=true) }}

    {% else %}
      {{ exceptions.raise_compiler_error("Invalid load_mode: " ~ mapping.load_mode ~ ". Must be 'FULL' or 'INCREMENTAL'") }}
    {% endif %}

  {% endif %}

  {{ return(result) }}

{% endmacro %}
