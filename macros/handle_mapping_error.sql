{% macro handle_mapping_error(run_id, mapping_id, file_path, etag_checksum, error_message, error_code=none, error_type=none) %}
  
  {# Define the fully qualified audit log table name #}
  {% set audit_log_table = adapter.get_relation(database=var('config_database'), schema=var('config_schema'), identifier='dbt_audit_log') %}
  
  {% if audit_log_table is none %}
    {{ exceptions.raise_compiler_error("Audit log table (config.dbt_audit_log) not found. Please ensure it is created.") }}
  {% endif %}

  {% if error_type is none %}
    {# Classify error if not already provided #}
    {% set error_type = dbt_project.classify_error(error_message) %}
  {% endif %}

  {{ log("Handling error for mapping_id " ~ mapping_id ~ ", file: " ~ file_path ~ ": " ~ error_message ~ " (Type: " ~ error_type ~ ")", info=true) }}

  {% if error_type == 'CONFIG' %}
    {# CONFIG errors should halt execution immediately #}
    {{ exceptions.raise_compiler_error("CONFIG error detected for mapping " ~ mapping_id ~ ": " ~ error_message) }}
  {% else %}
    {# For other error types (VALIDATION, RUNTIME, DATA, UNKNOWN), log to audit and continue #}
    {# redact_pii is called here to ensure sensitive info in the error message is removed before logging #}
    {% set redacted_error_message = dbt_project.redact_pii(error_message) %}

    {% set update_audit_sql %}
      UPDATE {{ audit_log_table }}
      SET
        status = 'FAILED',
        error_type = '{{ error_type }}',
        error_code = {% if error_code %} '{{ error_code }}' {% else %} NULL {% endif %},
        error_message = '{{ redacted_error_message | replace("'", "''") }}', -- Escape single quotes for SQL
        execution_end_ts = CURRENT_TIMESTAMP(),
        execution_duration_seconds = DATEDIFF(SECOND, execution_start_ts, CURRENT_TIMESTAMP())
      WHERE run_id = '{{ run_id }}'
        AND mapping_id = {{ mapping_id }}
        AND file_path = '{{ file_path }}'
        AND etag_checksum = '{{ etag_checksum }}'
        AND status = 'IN_PROGRESS' -- Only update if still in progress
    {% endset %}

    {% do run_query(update_audit_sql) %}

    {{ log("Error logged to audit for mapping_id " ~ mapping_id ~ ". Continuing to next mapping.", info=true) }}
  {% endif %}

{% endmacro %}