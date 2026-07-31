-- ============================================================================
-- Macro: validate_control_table
-- ============================================================================
--
-- Performs validation on the control table configuration and returns a list
-- of human-readable errors. Intended for use in dry-run validation and before
-- processing mappings.
--
-- Checks:
--   1) Required columns exist
--   2) Enum values are valid (file_format, load_mode, collision_handling_strategy)
--   3) INCREMENTAL mappings have non-null unique_key_columns
--   4) Composite uniqueness on (stage_name, stage_path, source_file_pattern,
--      target_table_name, raw_schema, refined_schema)
--
-- Parameters:
--   - control_table (default: config.file_load_control)
--
-- Returns:
--   - List of error strings (empty list if valid)
--
-- Requirements: 8.6, 2.4, 2.5, 2.6, 2.8
-- ============================================================================

{% macro validate_control_table(control_table='config.file_load_control') %}

  {% if not execute %}
    {{ return([]) }}
  {% endif %}

  {% set parts = control_table.split('.') %}
  {% if parts | length != 3 %}
    {{ exceptions.raise_compiler_error(
      "validate_control_table expects fully-qualified table name (database.schema.table). Got: " ~ control_table
    ) }}
  {% endif %}
  {% set database = parts[0] %}
  {% set schema = parts[1] %}
  {% set identifier = parts[2] %}

  {% set errors = [] %}

  {# 1) Required columns #}
  {% set required_columns = [
    'STAGE_NAME', 'STAGE_PATH', 'SOURCE_FILE_PATTERN',
    'TARGET_TABLE_NAME', 'DATABASE_NAME', 'RAW_SCHEMA', 'REFINED_SCHEMA',
    'FILE_FORMAT', 'FILE_FORMAT_OPTIONS', 'LOAD_MODE', 'UNIQUE_KEY_COLUMNS',
    'COLLISION_HANDLING_STRATEGY', 'ALLOW_SCHEMA_EVOLUTION',
    'ENABLE_DELETE_DETECTION', 'LOAD_ONCE', 'LAST_LOADED_TS', 'ETAG_CHECKSUM',
    'FORCE_RELOAD', 'IS_ACTIVE', 'PRIORITY_ORDER', 'DEPENDENCY_TAGS',
    'GROUP_TAGS'
  ] %}

  {% set columns_sql %}
    SELECT UPPER(column_name) AS column_name
    FROM {{ database }}.information_schema.columns
    WHERE table_schema = '{{ schema | upper }}'
      AND table_name = '{{ identifier | upper }}'
  {% endset %}
  {% set columns_result = run_query(columns_sql) %}
  {% set present_columns = [] %}
  {% for row in columns_result %}
    {% do present_columns.append(row['COLUMN_NAME']) %}
  {% endfor %}

  {% for required in required_columns %}
    {% if required not in present_columns %}
      {% do errors.append("Missing required column: " ~ required) %}
    {% endif %}
  {% endfor %}

  {# Skip further checks if columns are missing #}
  {% if errors | length > 0 %}
    {{ return(errors) }}
  {% endif %}

  {# 2) Enum validations #}
  {% set enum_checks = [
    {
      'name': 'file_format',
      'sql': "SELECT COUNT(*) AS cnt FROM " ~ control_table ~ " WHERE UPPER(file_format) NOT IN ('CSV','JSON','PARQUET')"
    },
    {
      'name': 'load_mode',
      'sql': "SELECT COUNT(*) AS cnt FROM " ~ control_table ~ " WHERE UPPER(load_mode) NOT IN ('FULL','INCREMENTAL')"
    },
    {
      'name': 'collision_handling_strategy',
      'sql': "SELECT COUNT(*) AS cnt FROM " ~ control_table ~ " WHERE UPPER(collision_handling_strategy) NOT IN ('LAST_WRITE_WINS','FIRST_WRITE_WINS')"
    }
  ] %}

  {% for check in enum_checks %}
    {% set result = run_query(check['sql']) %}
    {% if result.rows[0]['CNT'] | int > 0 %}
      {% do errors.append("Invalid " ~ check['name'] ~ " values detected") %}
    {% endif %}
  {% endfor %}

  {# 3) INCREMENTAL unique_key_columns present #}
  {% set incremental_sql %}
    SELECT COUNT(*) AS cnt
    FROM {{ control_table }}
    WHERE UPPER(load_mode) = 'INCREMENTAL'
      AND (unique_key_columns IS NULL OR TRIM(unique_key_columns) = '')
  {% endset %}
  {% set incremental_result = run_query(incremental_sql) %}
  {% if incremental_result.rows[0]['CNT'] | int > 0 %}
    {% do errors.append("INCREMENTAL mappings require unique_key_columns") %}
  {% endif %}

  {# 4) Composite uniqueness (only check active rows) #}
  {% set duplicate_sql %}
    SELECT COUNT(*) AS cnt
    FROM (
      SELECT
        stage_name, stage_path, source_file_pattern,
        target_table_name, raw_schema, refined_schema,
        COUNT(*) AS dup_cnt
      FROM {{ control_table }}
      WHERE is_active = TRUE
      GROUP BY 1,2,3,4,5,6
      HAVING COUNT(*) > 1
    )
  {% endset %}
  {% set duplicate_result = run_query(duplicate_sql) %}
  {% if duplicate_result.rows[0]['CNT'] | int > 0 %}
    {% do errors.append("Composite uniqueness violated for active mappings (stage/path/pattern/target/raw/refined)") %}
  {% endif %}

  {{ return(errors) }}

{% endmacro %}
