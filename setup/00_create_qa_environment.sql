-- ============================================================================
-- QA Environment Setup Script
-- ============================================================================
-- Purpose: Creates isolated QA environment for dbt-plus testing
-- Run as: ACCOUNTADMIN or SECURITYADMIN with appropriate privileges
--
-- This script creates:
--   1. QA Database (ANALYTICS_QA)
--   2. QA Warehouse (DBT_WH_QA) - X-SMALL for cost control
--   3. QA Role (DBT_ROLE_QA)
--   4. Required schemas (config, raw, refined)
--   5. Grants and permissions
--
-- Usage:
--   snowsql -f setup/00_create_qa_environment.sql
--   OR run manually in Snowflake worksheet
-- ============================================================================

-- Switch to ACCOUNTADMIN for infrastructure creation
USE ROLE ACCOUNTADMIN;

-- ============================================================================
-- 1. CREATE QA DATABASE
-- ============================================================================
CREATE DATABASE IF NOT EXISTS ANALYTICS_QA
    COMMENT = 'QA environment database for dbt-plus data ingestion testing';

-- ============================================================================
-- 2. CREATE QA WAREHOUSE (X-SMALL for cost optimization)
-- ============================================================================
CREATE WAREHOUSE IF NOT EXISTS DBT_WH_QA
    WAREHOUSE_SIZE = 'X-SMALL'
    WAREHOUSE_TYPE = 'STANDARD'
    AUTO_SUSPEND = 60          -- Suspend after 1 minute of inactivity
    AUTO_RESUME = TRUE
    INITIALLY_SUSPENDED = TRUE
    MIN_CLUSTER_COUNT = 1
    MAX_CLUSTER_COUNT = 1
    SCALING_POLICY = 'STANDARD'
    COMMENT = 'QA warehouse for dbt-plus operations';

-- ============================================================================
-- 3. CREATE QA ROLE
-- ============================================================================
CREATE ROLE IF NOT EXISTS DBT_ROLE_QA
    COMMENT = 'QA role for dbt-plus data ingestion operations';

-- ============================================================================
-- 4. CREATE SCHEMAS
-- ============================================================================
USE DATABASE ANALYTICS_QA;

-- Config schema (control tables, audit logs)
CREATE SCHEMA IF NOT EXISTS config
    COMMENT = 'Configuration and metadata tables for dbt-plus';

-- RAW zone schema (landing zone for COPY INTO)
CREATE SCHEMA IF NOT EXISTS raw
    COMMENT = 'RAW zone - landing area for ingested data';

-- Refined zone schema (transformed/merged data)
CREATE SCHEMA IF NOT EXISTS refined
    COMMENT = 'Refined zone - transformed and merged data';

-- ============================================================================
-- 5. GRANT WAREHOUSE PERMISSIONS
-- ============================================================================
GRANT USAGE ON WAREHOUSE DBT_WH_QA TO ROLE DBT_ROLE_QA;
GRANT OPERATE ON WAREHOUSE DBT_WH_QA TO ROLE DBT_ROLE_QA;

-- ============================================================================
-- 6. GRANT DATABASE PERMISSIONS
-- ============================================================================
GRANT USAGE ON DATABASE ANALYTICS_QA TO ROLE DBT_ROLE_QA;

-- ============================================================================
-- 7. GRANT SCHEMA PERMISSIONS
-- ============================================================================
-- Config schema
GRANT USAGE ON SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;
GRANT CREATE TABLE ON SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;
GRANT CREATE VIEW ON SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;
GRANT CREATE STAGE ON SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;
GRANT CREATE FILE FORMAT ON SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;
GRANT CREATE SEQUENCE ON SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;

-- RAW schema
GRANT USAGE ON SCHEMA ANALYTICS_QA.raw TO ROLE DBT_ROLE_QA;
GRANT CREATE TABLE ON SCHEMA ANALYTICS_QA.raw TO ROLE DBT_ROLE_QA;
GRANT CREATE VIEW ON SCHEMA ANALYTICS_QA.raw TO ROLE DBT_ROLE_QA;

-- Refined schema
GRANT USAGE ON SCHEMA ANALYTICS_QA.refined TO ROLE DBT_ROLE_QA;
GRANT CREATE TABLE ON SCHEMA ANALYTICS_QA.refined TO ROLE DBT_ROLE_QA;
GRANT CREATE VIEW ON SCHEMA ANALYTICS_QA.refined TO ROLE DBT_ROLE_QA;

-- ============================================================================
-- 8. GRANT TABLE PERMISSIONS (for future tables)
-- ============================================================================
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE
    ON FUTURE TABLES IN SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE
    ON FUTURE TABLES IN SCHEMA ANALYTICS_QA.raw TO ROLE DBT_ROLE_QA;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE
    ON FUTURE TABLES IN SCHEMA ANALYTICS_QA.refined TO ROLE DBT_ROLE_QA;

-- Grant on existing tables (if any)
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE
    ON ALL TABLES IN SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE
    ON ALL TABLES IN SCHEMA ANALYTICS_QA.raw TO ROLE DBT_ROLE_QA;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE
    ON ALL TABLES IN SCHEMA ANALYTICS_QA.refined TO ROLE DBT_ROLE_QA;

-- ============================================================================
-- 9. GRANT VIEW PERMISSIONS (for future views)
-- ============================================================================
GRANT SELECT ON FUTURE VIEWS IN SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;
GRANT SELECT ON FUTURE VIEWS IN SCHEMA ANALYTICS_QA.raw TO ROLE DBT_ROLE_QA;
GRANT SELECT ON FUTURE VIEWS IN SCHEMA ANALYTICS_QA.refined TO ROLE DBT_ROLE_QA;

-- ============================================================================
-- 10. GRANT STAGE PERMISSIONS (for future stages)
-- ============================================================================
GRANT USAGE ON FUTURE STAGES IN SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;
GRANT READ ON FUTURE STAGES IN SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;

-- ============================================================================
-- 11. GRANT FILE FORMAT PERMISSIONS
-- ============================================================================
GRANT USAGE ON FUTURE FILE FORMATS IN SCHEMA ANALYTICS_QA.config TO ROLE DBT_ROLE_QA;

-- ============================================================================
-- 12. CREATE QA SERVICE ACCOUNT USER (Optional - for CI/CD)
-- ============================================================================
-- Uncomment and customize if you need a dedicated service account:
--
-- CREATE USER IF NOT EXISTS DBT_SERVICE_USER_QA
--     PASSWORD = '<SECURE_PASSWORD>'  -- Replace with secure password
--     DEFAULT_WAREHOUSE = DBT_WH_QA
--     DEFAULT_ROLE = DBT_ROLE_QA
--     DEFAULT_NAMESPACE = ANALYTICS_QA.config
--     MUST_CHANGE_PASSWORD = FALSE
--     COMMENT = 'Service account for QA dbt-plus CI/CD';
--
-- GRANT ROLE DBT_ROLE_QA TO USER DBT_SERVICE_USER_QA;

-- ============================================================================
-- 13. GRANT STORAGE INTEGRATION ACCESS (if using shared integration)
-- ============================================================================
-- If you have an existing storage integration, grant usage to QA role:
-- GRANT USAGE ON INTEGRATION ADLS_STORAGE_INTEGRATION TO ROLE DBT_ROLE_QA;

-- ============================================================================
-- VERIFICATION QUERIES
-- ============================================================================
-- Run these to verify setup:

-- Check database exists
SELECT 'Database Check' AS check_type,
       DATABASE_NAME,
       CREATED
FROM SNOWFLAKE.INFORMATION_SCHEMA.DATABASES
WHERE DATABASE_NAME = 'ANALYTICS_QA';

-- Check schemas exist
SELECT 'Schema Check' AS check_type,
       SCHEMA_NAME,
       CREATED
FROM ANALYTICS_QA.INFORMATION_SCHEMA.SCHEMATA
WHERE SCHEMA_NAME IN ('CONFIG', 'RAW', 'REFINED');

-- Check warehouse exists
SHOW WAREHOUSES LIKE 'DBT_WH_QA';

-- Check role exists
SHOW ROLES LIKE 'DBT_ROLE_QA';

-- Check grants on role
SHOW GRANTS TO ROLE DBT_ROLE_QA;

-- ============================================================================
-- CLEANUP SCRIPT (Use with caution!)
-- ============================================================================
-- To tear down QA environment, uncomment and run:
--
-- DROP DATABASE IF EXISTS ANALYTICS_QA;
-- DROP WAREHOUSE IF EXISTS DBT_WH_QA;
-- DROP ROLE IF EXISTS DBT_ROLE_QA;
-- DROP USER IF EXISTS DBT_SERVICE_USER_QA;

SELECT 'QA Environment Setup Complete!' AS status;
