-- ============================================================================
-- Custom dbt Test: INCREMENTAL Mode Unique Key Validation
-- ============================================================================
-- 
-- **Feature: dbt-adls-snowflake-loader, Property 5: INCREMENTAL mode unique key requirement**
-- **Validates: Requirements 2.8**
--
-- This test validates that all mappings with load_mode='INCREMENTAL' have
-- non-null and non-empty unique_key_columns defined.
--
-- Test fails if any INCREMENTAL mappings are missing unique keys.
-- ============================================================================

SELECT
  mapping_id,
  source_file_pattern,
  target_table_name,
  load_mode,
  unique_key_columns
FROM {{ source('config', 'file_load_control') }}
WHERE load_mode = 'INCREMENTAL'
  AND (
    unique_key_columns IS NULL 
    OR TRIM(unique_key_columns) = ''
  )
  AND is_active = TRUE
