-- ============================================================================
-- Custom dbt Test: Audit Log Partial Unique Constraint
-- ============================================================================
-- 
-- **Feature: dbt-adls-snowflake-loader, Partial Unique Constraint Enforcement**
-- **Validates: Requirements 6.6**
--
-- This test validates that no duplicate SUCCESS entries exist for the same
-- (file_path, etag_checksum) combination. This enforces the partial unique
-- constraint that Snowflake cannot enforce natively.
--
-- The constraint is: UNIQUE (file_path, etag_checksum) WHERE status = 'SUCCESS'
--
-- Test fails if any (file_path, etag_checksum) has multiple SUCCESS entries.
--
-- Note: Multiple FAILED or SKIPPED entries for the same file are allowed
-- (e.g., retries, different runs), but only one SUCCESS entry should exist.
-- ============================================================================

WITH success_entries AS (
  SELECT
    file_path,
    etag_checksum,
    COUNT(*) as success_count
  FROM {{ source('config', 'dbt_audit_log') }}
  WHERE status = 'SUCCESS'
  GROUP BY file_path, etag_checksum
  HAVING COUNT(*) > 1
)

SELECT
  file_path,
  etag_checksum,
  success_count,
  'Duplicate SUCCESS entries found for same file version' as violation_message
FROM success_entries
