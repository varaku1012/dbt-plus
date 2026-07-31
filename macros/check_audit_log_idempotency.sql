-- ============================================================================
-- Macro: check_audit_log_idempotency
-- ============================================================================
-- 
-- Enforces the partial unique constraint on audit log:
-- UNIQUE (file_path, etag_checksum) WHERE status = 'SUCCESS'
--
-- This macro checks if a SUCCESS entry already exists before allowing a new
-- SUCCESS entry to be inserted. This prevents duplicate SUCCESS entries for
-- the same file version.
--
-- Parameters:
--   - file_path: Full path to the file
--   - etag_checksum: Checksum computed from file metadata
--
-- Returns:
--   - true: SUCCESS entry already exists (duplicate)
--   - false: No SUCCESS entry exists (safe to insert)
--
-- Usage in load_files macro:
--   {% set is_duplicate = check_audit_log_idempotency(file_path, etag) %}
--   {% if is_duplicate %}
--     -- Skip load, insert SKIPPED entry
--   {% else %}
--     -- Proceed with load, insert SUCCESS entry
--   {% endif %}
-- ============================================================================

{% macro check_audit_log_idempotency(file_path, etag_checksum) %}

  {% set query %}
    SELECT COUNT(*) as success_count
    FROM {{ source('config', 'dbt_audit_log') }}
    WHERE file_path = '{{ file_path }}'
      AND etag_checksum = '{{ etag_checksum }}'
      AND status = 'SUCCESS'
  {% endset %}

  {% set result = run_query(query) %}
  
  {% if execute %}
    {% set success_count = result.rows[0]['SUCCESS_COUNT'] %}
    {% if success_count > 0 %}
      {{ return(true) }}
    {% else %}
      {{ return(false) }}
    {% endif %}
  {% else %}
    {{ return(false) }}
  {% endif %}

{% endmacro %}
