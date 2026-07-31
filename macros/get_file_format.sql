-- ============================================================================
-- Macro: get_file_format
-- ============================================================================
-- 
-- Returns the appropriate FILE_FORMAT for a file load operation.
-- Uses default centralized FILE_FORMAT objects or creates temporary format
-- with custom options from control table.
--
-- Logic:
-- 1. If file_format_options is NULL -> return default FILE_FORMAT name
-- 2. If file_format_options is not NULL -> create temporary FILE_FORMAT with overrides
--
-- Default FILE_FORMAT objects (must be pre-created):
-- - config.ff_csv: CSV with standard settings
-- - config.ff_json: JSON with VARIANT landing
-- - config.ff_parquet: Parquet with native support
--
-- Parameters:
--   - file_format: File format type ('CSV', 'JSON', or 'PARQUET')
--   - file_format_options: JSON object with format-specific options (can be NULL)
--
-- Returns:
--   - FILE_FORMAT name (e.g., 'config.ff_csv')
--   - Or inline FILE_FORMAT definition with custom options
--
-- Requirements: 5.1, 5.7, 14.2, 14.3
--
-- Property: Property 10 - File format options application
-- For any mapping with non-null file_format_options, the system should apply
-- those options when creating the FILE_FORMAT for the COPY command.
--
-- Supported Options (CSV):
--   - delimiter: Field delimiter character (default: ',')
--   - quote: Quote character (default: '"')
--   - escape: Escape character (default: '\\')
--   - null_if: Array of strings to treat as NULL (default: ['NULL', ''])
--   - skip_header: Number of header rows to skip (default: 1)
--
-- Supported Options (JSON):
--   - strip_outer_array: Remove outer array (default: true)
--   - flatten: Create flattened view (default: false)
--
-- Supported Options (PARQUET):
--   - (Parquet uses native schema inference, minimal options needed)
--
-- Usage:
--   {% set format = get_file_format('CSV', {'delimiter': '|', 'quote': "'"}) %}
--   COPY INTO table FROM @stage FILE_FORMAT = {{ format }}
-- ============================================================================

{% macro get_file_format(file_format, file_format_options) %}

  {# Validate file_format parameter #}
  {% if file_format not in ['CSV', 'JSON', 'PARQUET'] %}
    {{ exceptions.raise_compiler_error(
      "Invalid file_format: " ~ file_format ~ ". Must be CSV, JSON, or PARQUET."
    ) }}
  {% endif %}

  {# If no custom options, return default FILE_FORMAT #}
  {% if file_format_options is none or file_format_options == '' %}
    {% if file_format == 'CSV' %}
      {{ return('config.ff_csv') }}
    {% elif file_format == 'JSON' %}
      {{ return('config.ff_json') }}
    {% elif file_format == 'PARQUET' %}
      {{ return('config.ff_parquet') }}
    {% endif %}
  {% endif %}

  {# Parse file_format_options JSON #}
  {% set options = fromjson(file_format_options) %}

  {# Build inline FILE_FORMAT with custom options #}
  {% if file_format == 'CSV' %}
    {% set format_def %}
      (
        TYPE = 'CSV'
        {% if options.delimiter is defined %}
        , FIELD_DELIMITER = '{{ options.delimiter }}'
        {% else %}
        , FIELD_DELIMITER = ','
        {% endif %}
        {% if options.skip_header is defined %}
        , SKIP_HEADER = {{ options.skip_header }}
        {% else %}
        , SKIP_HEADER = 1
        {% endif %}
        {% if options.quote is defined %}
        , FIELD_OPTIONALLY_ENCLOSED_BY = '{{ options.quote }}'
        {% else %}
        , FIELD_OPTIONALLY_ENCLOSED_BY = '"'
        {% endif %}
        {% if options.escape is defined %}
        , ESCAPE = '{{ options.escape }}'
        {% else %}
        , ESCAPE = '\\\\'
        {% endif %}
        {% if options.null_if is defined %}
        , NULL_IF = (
          {%- for null_val in options.null_if -%}
            '{{ null_val }}'
            {%- if not loop.last -%}, {% endif -%}
          {%- endfor -%}
        )
        {% else %}
        , NULL_IF = ('NULL', '')
        {% endif %}
      )
    {% endset %}
    {{ return(format_def) }}

  {% elif file_format == 'JSON' %}
    {% set format_def %}
      (
        TYPE = 'JSON'
        {% if options.strip_outer_array is defined %}
        , STRIP_OUTER_ARRAY = {{ options.strip_outer_array | upper }}
        {% else %}
        , STRIP_OUTER_ARRAY = TRUE
        {% endif %}
      )
    {% endset %}
    {{ return(format_def) }}

  {% elif file_format == 'PARQUET' %}
    {# Parquet uses native schema inference, minimal options #}
    {% set format_def %}
      (
        TYPE = 'PARQUET'
      )
    {% endset %}
    {{ return(format_def) }}

  {% endif %}

{% endmacro %}
