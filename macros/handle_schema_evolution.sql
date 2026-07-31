-- ============================================================================
-- Macro: handle_schema_evolution
-- ============================================================================
--
-- Compares file schema (from stage) with an existing target table and:
-- - If allow_schema_evolution=true: adds any new columns (additive-only)
-- - If allow_schema_evolution=false: raises on schema drift
-- - Always raises on breaking changes (type mismatch) regardless of flag
--
-- Parameters:
--   - target_table_fqn: Fully-qualified table name (database.schema.table)
--   - stage_name: External stage name
--   - file_path: File or pattern within the stage used to infer schema
--   - file_format: CSV | JSON | PARQUET
--   - file_format_options: JSON string or NULL for defaults
--   - allow_schema_evolution: BOOLEAN flag from control table
--
-- Requirements: 5.5, 5.6
-- Property: Property 9 - Schema evolution with allow flag
--
-- Notes:
-- - Only additive evolution is permitted. Type changes are treated as breaking.
-- - Uses Snowflake INFER_SCHEMA to read column names and types from the file.
-- - target_table_fqn must be fully qualified to resolve information_schema.
-- ============================================================================

{% macro handle_schema_evolution(
    target_table_fqn,
    stage_name,
    file_path,
    file_format,
    file_format_options,
    allow_schema_evolution
) %}

  {# Fail fast on missing table identifier #}
  {% set parts = target_table_fqn.split('.') %}
  {% if parts | length != 3 %}
    {{ exceptions.raise_compiler_error(
      "handle_schema_evolution expects a fully-qualified table name (database.schema.table). Got: " ~ target_table_fqn
    ) }}
  {% endif %}

  {% set database = parts[0] %}
  {% set schema = parts[1] %}
  {% set identifier = parts[2] %}

  {# No-op during compile #}
  {% if not execute %}
    {{ return({'columns_added': 0, 'new_columns': []}) }}
  {% endif %}

  {# Check if table exists first #}
  {% set table_exists_sql %}
    SELECT COUNT(*) AS table_exists
    FROM {{ database }}.information_schema.tables
    WHERE table_schema = '{{ schema | upper }}'
      AND table_name = '{{ identifier | upper }}'
  {% endset %}
  {% set table_exists_result = run_query(table_exists_sql) %}
  {% set table_exists = table_exists_result.rows[0]['TABLE_EXISTS'] > 0 %}

  {# If table doesn't exist, create minimal stub #}
  {% set created_stub = false %}
  {% if not table_exists %}
    {% set create_stub_sql %}
      CREATE TABLE IF NOT EXISTS {{ target_table_fqn }} (
        _placeholder VARCHAR(1)
      )
    {% endset %}
    {% do run_query(create_stub_sql) %}
    {% set created_stub = true %}
    {{ log("Created stub table " ~ target_table_fqn ~ " for schema evolution", info=true) }}
  {% endif %}

  {# Pull current table columns #}
  {% set current_cols_sql %}
    SELECT UPPER(column_name) AS column_name, UPPER(data_type) AS data_type
    FROM {{ database }}.information_schema.columns
    WHERE table_schema = '{{ schema | upper }}'
      AND table_name = '{{ identifier | upper }}'
    ORDER BY ordinal_position
  {% endset %}
  {% set current_cols_result = run_query(current_cols_sql) %}

  {% set current_cols = {} %}
  {% for row in current_cols_result %}
    {% do current_cols.update({ row['COLUMN_NAME']: row['DATA_TYPE'] }) %}
  {% endfor %}

  {# Get file format and determine if it's a named format or inline definition #}
  {% set format_clause = get_file_format(file_format, file_format_options) %}
  {% set is_named_format = not format_clause.strip().startswith('(') %}
  
  {# Build FILE_FORMAT clause for INFER_SCHEMA #}
  {% if is_named_format %}
    {% set file_format_param = "'" ~ format_clause ~ "'" %}
  {% else %}
    {% set file_format_param = format_clause %}
  {% endif %}

  {# Limit to single file if file_path contains wildcards #}
  {# Use FILES parameter to cap scope and avoid scanning many files #}
  {% set location_clause = '@' ~ stage_name ~ '/' ~ file_path %}
  
  {# Infer file columns using Snowflake INFER_SCHEMA with FILES limit #}
  {% set inferred_cols_sql %}
    SELECT UPPER(column_name) AS column_name, UPPER(data_type) AS data_type
    FROM TABLE(
      INFER_SCHEMA(
        LOCATION => '{{ location_clause }}',
        FILE_FORMAT => {{ file_format_param }},
        FILES => '{{ file_path }}'
      )
    )
  {% endset %}
  {% set inferred_cols_result = run_query(inferred_cols_sql) %}

  {% set inferred_cols = {} %}
  {% for row in inferred_cols_result %}
    {% do inferred_cols.update({ row['COLUMN_NAME']: row['DATA_TYPE'] }) %}
  {% endfor %}

  {# Determine new columns and breaking changes #}
  {% set new_columns = [] %}
  {% set breaking_changes = [] %}

  {% for col_name, col_type in inferred_cols.items() %}
    {% if col_name not in current_cols %}
      {% do new_columns.append({'name': col_name, 'type': col_type}) %}
    {% elif current_cols[col_name] != col_type %}
      {% do breaking_changes.append({
        'name': col_name,
        'existing': current_cols[col_name],
        'incoming': col_type
      }) %}
    {% endif %}
  {% endfor %}

  {# Reject breaking changes regardless of allow flag #}
  {% if breaking_changes | length > 0 %}
    {{ exceptions.raise_compiler_error(
      "Schema drift detected. Column type changes are not allowed: " ~ breaking_changes | tojson
    ) }}
  {% endif %}

  {# If evolution is disallowed, fail on additive drift #}
  {% if not allow_schema_evolution and new_columns | length > 0 %}
    {{ exceptions.raise_compiler_error(
      "Schema drift detected and allow_schema_evolution is FALSE. New columns: " ~ new_columns | tojson
    ) }}
  {% endif %}

  {# Apply additive columns if permitted #}
  {% if allow_schema_evolution and new_columns | length > 0 %}
    {% for col in new_columns %}
      {% set alter_sql %}
        ALTER TABLE {{ target_table_fqn }}
        ADD COLUMN IF NOT EXISTS "{{ col.name }}" {{ col.type }}
      {% endset %}
      {% do run_query(alter_sql) %}
    {% endfor %}
    {{ log("Added " ~ new_columns | length ~ " columns to " ~ target_table_fqn, info=true) }}
    
    {# Drop placeholder column if it was created and real columns now exist #}
    {% if created_stub and '_PLACEHOLDER' in current_cols %}
      {% set drop_placeholder_sql %}
        ALTER TABLE {{ target_table_fqn }}
        DROP COLUMN IF EXISTS "_placeholder"
      {% endset %}
      {% do run_query(drop_placeholder_sql) %}
      {{ log("Dropped placeholder column from " ~ target_table_fqn, info=true) }}
    {% endif %}
  {% endif %}

  {{ return({'columns_added': new_columns | length, 'new_columns': new_columns}) }}

{% endmacro %}
