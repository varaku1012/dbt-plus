-- ============================================================================
-- Macro: add_audit_entry
-- ============================================================================
-- 
-- Generates and executes an INSERT statement for the audit log table.
-- Creates a new audit entry to track a load operation.
--
-- This macro accepts all audit log fields as parameters and handles NULL values
-- appropriately. It's called at the start of a load operation to create an
-- initial audit entry, which is later updated with results.
--
-- Parameters:
--   - run_id: Run identifier (format: pipeline_env_timestamp)
--   - mapping_id: Foreign key to file_load_control.mapping_id
--   - source_file_pattern: Pattern from control table that matched this file
--   - file_path: Full path to the file being loaded
--   - etag_checksum: Checksum computed from file metadata
--   - target_table_name: Target table name (without raw_/refined_ prefix)
--   - zone: Data zone ('RAW' or 'REFINED')
--   - load_mode: Load mode ('FULL' or 'INCREMENTAL')
--   - execution_start_ts: Timestamp when load operation started
--   - status: Load status ('SUCCESS', 'FAILED', or 'SKIPPED')
--   - skip_reason: Reason for skip (optional)
--   - idempotency_decision: Idempotency decision (optional)
--   - rows_read: Number of rows read (optional, for initial entry)
--   - rows_inserted: Number of rows inserted (optional, for initial entry)
--   - rows_updated: Number of rows updated (optional, for initial entry)
--   - rows_deleted: Number of rows deleted (optional, for initial entry)
--   - error_code: Snowflake error code (optional)
--   - error_type: Error classification (optional)
--   - error_message: Error message with PII redacted (optional)
--
-- Returns:
--   - audit_id: The auto-generated audit_id of the inserted entry
--
-- Requirements: 6.1, 6.2
--
-- Usage:
--   {% set audit_id = add_audit_entry(
--       run_id='pipeline_prod_20250121_143022',
--       mapping_id=1,
--       source_file_pattern='sales_*.csv',
--       file_path='data/sales_2024.csv',
--       etag_checksum='abc123...',
--       target_table_name='sales',
--       zone='RAW',
--       load_mode='FULL',
--       execution_start_ts='2025-01-21 14:30:22',
--       status='SUCCESS'
--   ) %}
-- ============================================================================

{% macro add_audit_entry(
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
    skip_reason=none,
    idempotency_decision=none,
    rows_read=none,
    rows_inserted=none,
    rows_updated=none,
    rows_deleted=none,
    error_code=none,
    error_type=none,
    error_message=none
) %}

  {# Validate required parameters #}
  {% if not run_id %}
    {{ exceptions.raise_compiler_error("add_audit_entry: run_id is required") }}
  {% endif %}
  {% if not file_path %}
    {{ exceptions.raise_compiler_error("add_audit_entry: file_path is required") }}
  {% endif %}
  {% if not etag_checksum %}
    {{ exceptions.raise_compiler_error("add_audit_entry: etag_checksum is required") }}
  {% endif %}
  {% if not status %}
    {{ exceptions.raise_compiler_error("add_audit_entry: status is required") }}
  {% endif %}

  {# Build INSERT statement #}
  {% set insert_sql %}
    INSERT INTO {{ source('config', 'dbt_audit_log') }} (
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
      rows_read,
      rows_inserted,
      rows_updated,
      rows_deleted,
      error_code,
      error_type,
      error_message
    ) VALUES (
      '{{ run_id }}',
      {% if mapping_id is not none %}{{ mapping_id }}{% else %}NULL{% endif %},
      {% if source_file_pattern is not none %}'{{ source_file_pattern }}'{% else %}NULL{% endif %},
      '{{ file_path }}',
      '{{ etag_checksum }}',
      {% if target_table_name is not none %}'{{ target_table_name }}'{% else %}NULL{% endif %},
      {% if zone is not none %}'{{ zone }}'{% else %}NULL{% endif %},
      {% if load_mode is not none %}'{{ load_mode }}'{% else %}NULL{% endif %},
      {% if execution_start_ts is not none %}
        {% if execution_start_ts is string %}
          '{{ execution_start_ts }}'
        {% else %}
          CURRENT_TIMESTAMP()
        {% endif %}
      {% else %}
        CURRENT_TIMESTAMP()
      {% endif %},
      '{{ status }}',
      {% if skip_reason is not none %}'{{ skip_reason }}'{% else %}NULL{% endif %},
      {% if idempotency_decision is not none %}'{{ idempotency_decision }}'{% else %}NULL{% endif %},
      {% if rows_read is not none %}{{ rows_read }}{% else %}NULL{% endif %},
      {% if rows_inserted is not none %}{{ rows_inserted }}{% else %}NULL{% endif %},
      {% if rows_updated is not none %}{{ rows_updated }}{% else %}NULL{% endif %},
      {% if rows_deleted is not none %}{{ rows_deleted }}{% else %}NULL{% endif %},
      {% if error_code is not none %}'{{ error_code }}'{% else %}NULL{% endif %},
      {% if error_type is not none %}'{{ error_type }}'{% else %}NULL{% endif %},
      {% if error_message is not none %}'{{ error_message | replace("'", "''") }}'{% else %}NULL{% endif %}
    )
  {% endset %}

  {# Execute INSERT and get the audit_id #}
  {% do run_query(insert_sql) %}

  {# Query to get the last inserted audit_id #}
  {% set get_audit_id_sql %}
    SELECT MAX(audit_id) AS audit_id
    FROM {{ source('config', 'dbt_audit_log') }}
    WHERE run_id = '{{ run_id }}'
      AND file_path = '{{ file_path }}'
      AND etag_checksum = '{{ etag_checksum }}'
  {% endset %}

  {% set result = run_query(get_audit_id_sql) %}
  
  {% if execute and result.rows | length > 0 %}
    {% set audit_id = result.rows[0]['AUDIT_ID'] %}
    {{ return(audit_id) }}
  {% else %}
    {{ return(none) }}
  {% endif %}

{% endmacro %}
