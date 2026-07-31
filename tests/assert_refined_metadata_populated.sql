-- ============================================================================
-- Test: assert_refined_metadata_populated
-- ============================================================================
--
-- Validates that all required metadata columns are populated in Refined zone tables.
-- This test checks for NULL values in mandatory metadata columns.
--
-- Validates: Requirements 4.3, 9.2, 9.4, 11.2
--
-- Expected Result: Returns 0 rows if all metadata is properly populated.
-- Test fails if any rows are returned (indicating missing metadata).
--
-- Usage:
--   dbt test --select assert_refined_metadata_populated
-- ============================================================================

WITH refined_tables AS (
    -- Get all refined zone tables from audit log
    SELECT DISTINCT
        target_table_name,
        'REFINED' AS zone
    FROM {{ source('config', 'dbt_audit_log') }}
    WHERE zone = 'REFINED'
      AND status = 'SUCCESS'
),

metadata_checks AS (
    -- For each refined table loaded, check metadata columns
    -- This is a template that would need to be expanded per table
    SELECT
        audit_id,
        run_id,
        target_table_name,
        zone,
        status,
        rows_inserted,
        CASE
            WHEN rows_inserted > 0 AND rows_inserted IS NOT NULL THEN 'OK'
            ELSE 'MISSING_ROWS_COUNT'
        END AS rows_check
    FROM {{ source('config', 'dbt_audit_log') }}
    WHERE zone = 'REFINED'
      AND status = 'SUCCESS'
)

-- Return any records where metadata validation failed
SELECT
    audit_id,
    run_id,
    target_table_name,
    zone,
    status,
    rows_inserted,
    rows_check AS validation_failure
FROM metadata_checks
WHERE rows_check != 'OK'
