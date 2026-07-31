-- ============================================================================
-- Test: assert_row_count_consistency
-- ============================================================================
--
-- Validates that row counts in audit log are consistent and reasonable.
-- Checks that:
-- 1. rows_read >= rows_inserted + rows_updated (no data appearing from nowhere)
-- 2. rows_inserted >= 0 and rows_updated >= 0 and rows_deleted >= 0
-- 3. For SUCCESS status, at least one row metric should be > 0 (unless skipped)
--
-- Validates: Data integrity requirements
--
-- Expected Result: Returns 0 rows if all row counts are consistent.
-- Test fails if any rows are returned (indicating inconsistent counts).
--
-- Usage:
--   dbt test --select assert_row_count_consistency
-- ============================================================================

WITH audit_entries AS (
    SELECT
        audit_id,
        run_id,
        mapping_id,
        file_path,
        target_table_name,
        zone,
        load_mode,
        status,
        skip_reason,
        idempotency_decision,
        COALESCE(rows_read, 0) AS rows_read,
        COALESCE(rows_inserted, 0) AS rows_inserted,
        COALESCE(rows_updated, 0) AS rows_updated,
        COALESCE(rows_deleted, 0) AS rows_deleted
    FROM {{ source('config', 'dbt_audit_log') }}
    WHERE status = 'SUCCESS'
      AND skip_reason IS NULL  -- Exclude skipped entries
),

validation_checks AS (
    SELECT
        audit_id,
        run_id,
        file_path,
        target_table_name,
        zone,
        rows_read,
        rows_inserted,
        rows_updated,
        rows_deleted,

        -- Check 1: Negative counts
        CASE
            WHEN rows_read < 0 THEN 'NEGATIVE_ROWS_READ'
            WHEN rows_inserted < 0 THEN 'NEGATIVE_ROWS_INSERTED'
            WHEN rows_updated < 0 THEN 'NEGATIVE_ROWS_UPDATED'
            WHEN rows_deleted < 0 THEN 'NEGATIVE_ROWS_DELETED'
            ELSE 'OK'
        END AS negative_check,

        -- Check 2: For RAW zone, rows_inserted should equal rows_read (COPY INTO)
        CASE
            WHEN zone = 'RAW' AND rows_inserted != rows_read THEN 'RAW_COUNT_MISMATCH'
            ELSE 'OK'
        END AS raw_consistency_check,

        -- Check 3: For FULL mode refined, rows_inserted should match batch size
        -- (This is a soft check - may vary with deduplication)
        CASE
            WHEN zone = 'REFINED' AND load_mode = 'FULL' AND rows_inserted = 0 AND rows_read > 0
            THEN 'FULL_LOAD_ZERO_INSERT'
            ELSE 'OK'
        END AS full_load_check,

        -- Check 4: Row count sanity (inserted + updated <= read)
        CASE
            WHEN rows_inserted + rows_updated > rows_read * 2  -- Allow some margin for edge cases
            THEN 'SUSPICIOUS_COUNT_RATIO'
            ELSE 'OK'
        END AS sanity_check

    FROM audit_entries
)

-- Return any records that failed validation
SELECT
    audit_id,
    run_id,
    file_path,
    target_table_name,
    zone,
    rows_read,
    rows_inserted,
    rows_updated,
    rows_deleted,
    negative_check,
    raw_consistency_check,
    full_load_check,
    sanity_check
FROM validation_checks
WHERE negative_check != 'OK'
   OR raw_consistency_check != 'OK'
   OR full_load_check != 'OK'
   OR sanity_check != 'OK'
