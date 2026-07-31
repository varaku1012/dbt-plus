-- ============================================================================
-- Test: assert_timestamp_ordering
-- ============================================================================
--
-- Validates that timestamps in audit log are logically ordered:
-- 1. execution_start_ts <= execution_end_ts
-- 2. execution_duration_seconds matches the timestamp difference
-- 3. created_ts is reasonable (not in the future)
--
-- Validates: Audit log integrity requirements
--
-- Expected Result: Returns 0 rows if all timestamps are properly ordered.
-- Test fails if any rows are returned (indicating timestamp inconsistencies).
--
-- Usage:
--   dbt test --select assert_timestamp_ordering
-- ============================================================================

WITH audit_entries AS (
    SELECT
        audit_id,
        run_id,
        file_path,
        target_table_name,
        status,
        execution_start_ts,
        execution_end_ts,
        execution_duration_seconds,
        created_ts,
        updated_ts
    FROM {{ source('config', 'dbt_audit_log') }}
    WHERE execution_start_ts IS NOT NULL
),

timestamp_checks AS (
    SELECT
        audit_id,
        run_id,
        file_path,
        target_table_name,
        status,
        execution_start_ts,
        execution_end_ts,
        execution_duration_seconds,
        created_ts,

        -- Check 1: Start before end
        CASE
            WHEN execution_end_ts IS NOT NULL
                 AND execution_start_ts > execution_end_ts
            THEN 'START_AFTER_END'
            ELSE 'OK'
        END AS start_end_check,

        -- Check 2: Duration matches timestamps (within 5 second tolerance)
        CASE
            WHEN execution_end_ts IS NOT NULL
                 AND execution_duration_seconds IS NOT NULL
                 AND ABS(
                     DATEDIFF('second', execution_start_ts, execution_end_ts)
                     - execution_duration_seconds
                 ) > 5
            THEN 'DURATION_MISMATCH'
            ELSE 'OK'
        END AS duration_check,

        -- Check 3: No future timestamps
        CASE
            WHEN execution_start_ts > CURRENT_TIMESTAMP()
            THEN 'FUTURE_START_TS'
            WHEN execution_end_ts > CURRENT_TIMESTAMP()
            THEN 'FUTURE_END_TS'
            WHEN created_ts > CURRENT_TIMESTAMP()
            THEN 'FUTURE_CREATED_TS'
            ELSE 'OK'
        END AS future_check,

        -- Check 4: Negative duration
        CASE
            WHEN execution_duration_seconds IS NOT NULL
                 AND execution_duration_seconds < 0
            THEN 'NEGATIVE_DURATION'
            ELSE 'OK'
        END AS negative_duration_check,

        -- Check 5: created_ts should be around execution time
        CASE
            WHEN created_ts IS NOT NULL
                 AND execution_start_ts IS NOT NULL
                 AND ABS(DATEDIFF('hour', created_ts, execution_start_ts)) > 24
            THEN 'CREATED_TS_DRIFT'
            ELSE 'OK'
        END AS created_ts_check

    FROM audit_entries
)

-- Return any records that failed validation
SELECT
    audit_id,
    run_id,
    file_path,
    target_table_name,
    status,
    execution_start_ts,
    execution_end_ts,
    execution_duration_seconds,
    start_end_check,
    duration_check,
    future_check,
    negative_duration_check,
    created_ts_check
FROM timestamp_checks
WHERE start_end_check != 'OK'
   OR duration_check != 'OK'
   OR future_check != 'OK'
   OR negative_duration_check != 'OK'
   OR created_ts_check != 'OK'
