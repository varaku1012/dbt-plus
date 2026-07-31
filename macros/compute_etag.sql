-- ============================================================================
-- Macro: compute_etag
-- ============================================================================
-- 
-- Computes a stable checksum (etag) for a file based on its metadata.
-- The etag is used for idempotency checking to detect if a file has changed.
--
-- The etag is computed by:
-- 1. Querying stage metadata (filename, size, last_modified)
-- 2. Concatenating metadata fields with delimiter '|'
-- 3. Computing MD5 hash to create stable etag_checksum
--
-- Parameters:
--   - stage_name: Name of the Snowflake external stage
--   - file_path: Path to the file within the stage
--
-- Returns:
--   - 32-character MD5 hash as etag_checksum
--   - NULL if file not found
--
-- Requirements: 3.1, 3.2
--
-- Property: Property 2 - ETag computation stability
-- For any file in the external stage, computing the etag multiple times for
-- the same file version should produce the same checksum.
--
-- Usage:
--   {% set etag = compute_etag('config.adls_stage', 'data/sales_2024.csv') %}
-- ============================================================================

{% macro compute_etag(stage_name, file_path) %}

  {% set query %}
    SELECT 
      MD5(
        metadata$filename || '|' || 
        metadata$file_size || '|' || 
        metadata$file_last_modified
      ) AS etag_checksum
    FROM @{{ stage_name }}
    WHERE metadata$filename = '{{ file_path }}'
    LIMIT 1
  {% endset %}

  {% set result = run_query(query) %}
  
  {% if execute %}
    {% if result.rows | length > 0 %}
      {% set etag = result.rows[0]['ETAG_CHECKSUM'] %}
      {{ return(etag) }}
    {% else %}
      {{ return(none) }}
    {% endif %}
  {% else %}
    {{ return(none) }}
  {% endif %}

{% endmacro %}
