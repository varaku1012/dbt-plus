-- ============================================================================
-- Macro: update_audit_entry
-- ============================================================================
-- 
-- Generates and executes an UPDATE statement for the audit log table.
-- Updates an existing audit entry with completion details after a load operation.
--
-- This macro is called after a load operation completes (successfully or with error)
-- to update the audit entry with execution results, timing, row counts, and error
-- information if applicable.
--
-- Parameters:
--   - audit_id: The audit_id of the entry to update (required)
--   - execution_end_ts: Timestamp when load operation completed (optional, defaults to CURRENT_TIMESTAMP)
--   - execution_duration_seconds: Duration of load operation in seconds (optional, calculated if not provided)
--   - rows_read: Number of rows read from source file (optional)
--   - rows_inserted: Number of rows inserted into target table (optional)
--   - rows_updated: Number of rows updated in target table (optional)
--   - rows_deleted: Number of rows marked as deleted (optional)
--   - status: Updated load status ('SUCCESS', 'FAILED', or 'SKIPPED') (optional)
--   - error_code: Snowflake error code (optional)
--   - error_type: Error classification (CONFIG, VALIDATION, RUNTIME, DATA) (optional)
--   - error_message: Error message with PII redacted (optional)
--
-- Returns:
--   - None (executes UPDATE statement)
--
-- Requirements: 6.2, 6.5
--
-- Usage:
--   {% do update_audit_entry(
--       audit_id=12345,
--       execution_end_ts='2025-01-21 14:35:22',
--       rows_read=1000,
--       rows_inserted=1000,
--       status='SUCCESS'
--   ) %}
--
--   {% do update_audit_entry(
--       audit_id=12346,
--       status='FAILED',
--       error_code='100038',
--       error_type='DATA',
--       error_message='Data type mismatch in column customer_id'
--   ) %}
-- ============================================================================

{% macro update_audit_entry(
    audit_id,
    execution_end_ts=none,
    execution_duration_seconds=none,
    rows_read=none,
    rows_inserted=none,
    rows_updated=none,
    rows_deleted=none,
    status=none,
    error_code=none,
    error_type=none,
    error_message=none
) %}

  {# Validate required parameters #}
  {% if not audit_id %}
    {{ exceptions.raise_compiler_error("update_audit_entry: audit_id is required") }}
  {% endif %}

  {# Build UPDATE statement with SET clauses for provided parameters #}
  {% set update_sql %}
    UPDATE {{ source('config', 'dbt_audit_log') }}
    SET
      {% if execution_end_ts is not none %}
        {% if execution_end_ts is string %}
          execution_end_ts = '{{ execution_end_ts }}',
        {% else %}
          execution_end_ts = CURRENT_TIMESTAMP(),
        {% endif %}
      {% else %}
        execution_end_ts = CURRENT_TIMESTAMP(),
      {% endif %}
      
      {% if execution_duration_seconds is not none %}
        execution_duration_seconds = {{ execution_duration_seconds }},
      {% else %}
        {# Calculate duration from start and end timestamps #}
        execution_duration_seconds = DATEDIFF(SECOND, execution_start_ts, 
          {% if execution_end_ts is not none and execution_end_ts is string %}
            '{{ execution_end_ts }}'
          {% else %}
            CURRENT_TIMESTAMP()
          {% endif %}
        ),
      {% endif %}
      
      {% if rows_read is not none %}
        rows_read = {{ rows_read }},
      {% endif %}
      
      {% if rows_inserted is not none %}
        rows_inserted = {{ rows_inserted }},
      {% endif %}
      
      {% if rows_updated is not none %}
        rows_updated = {{ rows_updated }},
      {% endif %}
      
      {% if rows_deleted is not none %}
        rows_deleted = {{ rows_deleted }},
      {% endif %}
      
      {% if status is not none %}
        status = '{{ status }}',
      {% endif %}
      
      {% if error_code is not none %}
        error_code = '{{ error_code }}',
      {% endif %}
      
      {% if error_type is not none %}
        error_type = '{{ error_type }}',
      {% endif %}
      
      {% if error_message is not none %}
        error_message = '{{ error_message | replace("'", "''") }}',
      {% endif %}
      
      {# Always update the updated timestamp (using created_ts as a proxy since we don't have updated_ts) #}
      created_ts = created_ts  {# No-op to ensure valid SQL #}
    
    WHERE audit_id = {{ audit_id }}
  {% endset %}

  {# Execute UPDATE statement #}
  {% do run_query(update_sql) %}

  {# Log update for debugging #}
  {% if flags.WHICH == 'run-operation' %}
    {{ log("Updated audit entry " ~ audit_id, info=true) }}
  {% endif %}

{% endmacro %}
