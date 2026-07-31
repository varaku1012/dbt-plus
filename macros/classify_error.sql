{% macro classify_error(error_message) %}
  {% set error_type = 'UNKNOWN' %}

  {% set lower_error_message = error_message | lower %}

  {# CONFIG Errors #}
  {% if 'credentials' in lower_error_message or \
        'storage integration' in lower_error_message or \
        'external stage' in lower_error_message or \
        'permission' in lower_error_message and 'grant' in lower_error_message or \
        'control table schema' in lower_error_message %}
    {% set error_type = 'CONFIG' %}

  {# VALIDATION Errors #}
  {% elif 'invalid load_mode' in lower_error_message or \
         'invalid file_format' in lower_error_message or \
         'unique_key_columns' in lower_error_message and 'incremental' in lower_error_message or \
         'duplicate mapping' in lower_error_message or \
         'empty source_file_pattern' in lower_error_message or \
         'empty target_table_name' in lower_error_message %}
    {% set error_type = 'VALIDATION' %}

  {# RUNTIME Errors #}
  {% elif 'network timeout' in lower_error_message or \
         'warehouse' in lower_error_message and 'provisioning' in lower_error_message or \
         'transient' in lower_error_message or \
         'temporary permission' in lower_error_message or \
         'stage listing failed' in lower_error_message %}
    {% set error_type = 'RUNTIME' %}

  {# DATA Errors #}
  {% elif 'schema mismatch' in lower_error_message or \
         'incompatible types' in lower_error_message or \
         'malformed' in lower_error_message and ('csv' in lower_error_message or 'json' in lower_error_message or 'parquet' in lower_error_message) or \
         'constraint violation' in lower_error_message or \
         'data type conversion' in lower_error_message %}
    {% set error_type = 'DATA' %}

  {% endif %}

  {{ return(error_type) }}
{% endmacro %}