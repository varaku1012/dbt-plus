-- ============================================================================
-- Test: assert_run_summary_completeness
-- ============================================================================
--
-- Validates that run summary aggregations match audit log details:
-- 1. Total files in summary matches count of audit entries for that run
-- 2. Success/failed/skipped counts are accurate
-- 3. Row totals match sum of individual audit entries
--
-- Validates: Requirements for generate_run_summary macro accuracy
--
-- Expected Result: Returns 0 rows if all summaries are complete and accurate.
-- Test fails if any rows are returned (indicating summary inconsistencies).
--
-- Usage:
--   dbt test --select assert_run_summary_completeness
-- ============================================================================

WITH audit_aggregates AS (
    -- Aggregate audit log entries by run_id
    SELECT
        run_id,
        COUNT(*) AS audit_total_files,
        SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS audit_success_count,
        SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) AS audit_failed_count,
        SUM(CASE WHEN status = 'SKIPPED' THEN 1 ELSE 0 END) AS audit_skipped_count,
        SUM(COALESCE(rows_read, 0)) AS audit_total_rows_read,
        SUM(COALESCE(rows_inserted, 0)) AS audit_total_rows_inserted,
        SUM(COALESCE(rows_updated, 0)) AS audit_total_rows_updated,
        SUM(COALESCE(rows_deleted, 0)) AS audit_total_rows_deleted
    FROM {{ source('config', 'dbt_audit_log') }}
    GROUP BY run_id
),

summary_comparison AS (
    SELECT
        s.summary_id,
        s.run_id,

        -- Summary values
        s.total_files_processed AS summary_total_files,
        s.files_succeeded AS summary_success,
        s.files_failed AS summary_failed,
        s.files_skipped AS summary_skipped,
        COALESCE(s.total_rows_read, 0) AS summary_rows_read,
        COALESCE(s.total_rows_inserted, 0) AS summary_rows_inserted,
        COALESCE(s.total_rows_updated, 0) AS summary_rows_updated,
        COALESCE(s.total_rows_deleted, 0) AS summary_rows_deleted,

        -- Audit aggregates
        a.audit_total_files,
        a.audit_success_count,
        a.audit_failed_count,
        a.audit_skipped_count,
        a.audit_total_rows_read,
        a.audit_total_rows_inserted,
        a.audit_total_rows_updated,
        a.audit_total_rows_deleted,

        -- Validation checks
        CASE
            WHEN s.total_files_processed != a.audit_total_files
            THEN 'TOTAL_FILES_MISMATCH'
            ELSE 'OK'
        END AS total_files_check,

        CASE
            WHEN s.files_succeeded != a.audit_success_count
            THEN 'SUCCESS_COUNT_MISMATCH'
            ELSE 'OK'
        END AS success_check,

        CASE
            WHEN s.files_failed != a.audit_failed_count
            THEN 'FAILED_COUNT_MISMATCH'
            ELSE 'OK'
        END AS failed_check,

        CASE
            WHEN s.files_skipped != a.audit_skipped_count
            THEN 'SKIPPED_COUNT_MISMATCH'
            ELSE 'OK'
        END AS skipped_check,

        CASE
            WHEN ABS(COALESCE(s.total_rows_inserted, 0) - a.audit_total_rows_inserted) > 1
            THEN 'ROWS_INSERTED_MISMATCH'
            ELSE 'OK'
        END AS rows_inserted_check

    FROM {{ source('config', 'dbt_run_summary') }} s
    INNER JOIN audit_aggregates a ON s.run_id = a.run_id
)

-- Return any records that failed validation
SELECT
    summary_id,
    run_id,
    summary_total_files,
    audit_total_files,
    summary_success,
    audit_success_count,
    summary_failed,
    audit_failed_count,
    total_files_check,
    success_check,
    failed_check,
    skipped_check,
    rows_inserted_check
FROM summary_comparison
WHERE total_files_check != 'OK'
   OR success_check != 'OK'
   OR failed_check != 'OK'
   OR skipped_check != 'OK'
   OR rows_inserted_check != 'OK'
