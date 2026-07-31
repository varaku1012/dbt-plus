-- ============================================================================
-- Macro: check_idempotency
-- ============================================================================
-- 
-- Determines if a file should be loaded based on idempotency rules.
-- Checks force_reload flag, load_once flag, and audit log for existing SUCCESS entries.
--
-- Decision Logic:
-- 1. If force_reload is true -> FORCE_RELOAD (always load)
-- 2. If load_once is true and last_loaded_ts is not null -> SKIP_LOAD_ONCE (skip)
-- 3. If audit log has SUCCESS entry for (file_path, etag_checksum) -> SKIP_DUPLICATE (skip)
-- 4. Otherwise -> NEW_LOAD (proceed with load)
--
-- Parameters:
--   - file_path: Full path to the file
--   - etag_checksum: Checksum computed from file metadata
--   - load_once: Boolean flag from control table
--   - last_loaded_ts: Timestamp of last load from control table
--   - force_reload: Boolean flag to override idempotency
--
-- Returns:
--   - 'FORCE_RELOAD': Load despite existing entries
--   - 'SKIP_LOAD_ONCE': Skip due to load_once flag
--   - 'SKIP_DUPLICATE': Skip due to existing SUCCESS entry
--   - 'NEW_LOAD': Proceed with load
--
-- Requirements: 3.3, 3.4, 3.5
--
-- Property: Property 1 - Idempotent file loading
-- For any file with a given (file_path, etag_checksum), if the audit log contains
-- a SUCCESS entry for that combination, subsequent load attempts should skip the file
-- unless force_reload is true.
--
-- Usage:
--   {% set decision = check_idempotency(
--       file_path='data/sales_2024.csv',
--       etag_checksum='abc123...',
--       load_once=false,
--       last_loaded_ts=none,
--       force_reload=false
--   ) %}
-- ============================================================================

{% macro check_idempotency(file_path, etag_checksum, load_once, last_loaded_ts, force_reload) %}

  {# Check 1: Force reload flag #}
  {% if force_reload %}
    {{ return('FORCE_RELOAD') }}
  {% endif %}
  
  {# Check 2: Load once flag #}
  {% if load_once and last_loaded_ts is not none %}
    {{ return('SKIP_LOAD_ONCE') }}
  {% endif %}
  
  {# Check 3: Query audit log for existing SUCCESS entry #}
  {% set query %}
    SELECT COUNT(*) AS success_count
    FROM {{ source('config', 'dbt_audit_log') }}
    WHERE file_path = '{{ file_path }}'
      AND etag_checksum = '{{ etag_checksum }}'
      AND status = 'SUCCESS'
  {% endset %}
  
  {% set result = run_query(query) %}
  
  {% if execute %}
    {% set success_count = result.rows[0]['SUCCESS_COUNT'] %}
    {% if success_count > 0 %}
      {{ return('SKIP_DUPLICATE') }}
    {% else %}
      {{ return('NEW_LOAD') }}
    {% endif %}
  {% else %}
    {# During parse phase, default to NEW_LOAD #}
    {{ return('NEW_LOAD') }}
  {% endif %}

{% endmacro %}
