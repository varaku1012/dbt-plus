-- ============================================================================
-- Snowflake Grants Configuration for dbt Role
-- ============================================================================
-- 
-- This script configures all necessary grants for the dbt role to execute
-- the ADLS to Snowflake loader. It follows least-privilege principles.
--
-- Prerequisites:
-- 1. dbt_role exists (or create it below)
-- 2. Database and schemas exist (or create them below)
-- 3. ACCOUNTADMIN or SECURITYADMIN role to grant privileges
--
-- Requirements: 7.5
-- ============================================================================

USE ROLE ACCOUNTADMIN;

-- ============================================================================
-- STEP 1: Create dbt Role (if not exists)
-- ============================================================================

CREATE ROLE IF NOT EXISTS dbt_role;

-- Grant role to users who will run dbt
-- GRANT ROLE dbt_role TO USER <your_user>;

-- ============================================================================
-- STEP 2: Create Database and Schemas (if not exist)
-- ============================================================================

-- Replace <your_database> with your actual database name
CREATE DATABASE IF NOT EXISTS <your_database>;

USE DATABASE <your_database>;

-- Create schemas for different zones
CREATE SCHEMA IF NOT EXISTS config;
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS refined;

-- ============================================================================
-- STEP 3: Grant Database and Schema Access
-- ============================================================================

-- Grant USAGE on database
GRANT USAGE ON DATABASE <your_database> TO ROLE dbt_role;

-- Grant USAGE on schemas
GRANT USAGE ON SCHEMA config TO ROLE dbt_role;
GRANT USAGE ON SCHEMA raw TO ROLE dbt_role;
GRANT USAGE ON SCHEMA refined TO ROLE dbt_role;

-- Grant CREATE TABLE privileges on RAW and Refined schemas
-- This allows dbt to create tables dynamically during load operations
GRANT CREATE TABLE ON SCHEMA raw TO ROLE dbt_role;
GRANT CREATE TABLE ON SCHEMA refined TO ROLE dbt_role;

-- Grant CREATE VIEW privileges (for JSON flattening views)
GRANT CREATE VIEW ON SCHEMA raw TO ROLE dbt_role;
GRANT CREATE VIEW ON SCHEMA refined TO ROLE dbt_role;

-- ============================================================================
-- STEP 4: Grant Stage Access
-- ============================================================================

-- Grant READ on external stage
GRANT READ ON STAGE config.adls_stage TO ROLE dbt_role;

-- Grant USAGE on stage (for LIST operations)
GRANT USAGE ON STAGE config.adls_stage TO ROLE dbt_role;

-- ============================================================================
-- STEP 5: Grant File Format Access
-- ============================================================================

GRANT USAGE ON FILE FORMAT config.ff_csv TO ROLE dbt_role;
GRANT USAGE ON FILE FORMAT config.ff_json TO ROLE dbt_role;
GRANT USAGE ON FILE FORMAT config.ff_parquet TO ROLE dbt_role;

-- Grant CREATE FILE FORMAT for dynamic format creation with overrides
GRANT CREATE FILE FORMAT ON SCHEMA config TO ROLE dbt_role;

-- ============================================================================
-- STEP 6: Grant DML Permissions on RAW and Refined Schemas
-- ============================================================================

-- Grant DML on all existing tables in RAW schema
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA raw TO ROLE dbt_role;

-- Grant DML on all existing tables in Refined schema
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA refined TO ROLE dbt_role;

-- Grant DML on future tables in RAW schema (for dynamically created tables)
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON FUTURE TABLES IN SCHEMA raw TO ROLE dbt_role;

-- Grant DML on future tables in Refined schema
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON FUTURE TABLES IN SCHEMA refined TO ROLE dbt_role;

-- ============================================================================
-- STEP 7: Create and Grant Access to Control Tables
-- ============================================================================

-- Note: Control tables will be created in task 2
-- Pre-grant permissions for when they are created

-- Grant DML on all tables in config schema (for control and audit tables)
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA config TO ROLE dbt_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON FUTURE TABLES IN SCHEMA config TO ROLE dbt_role;

-- ============================================================================
-- STEP 8: Grant Warehouse Access
-- ============================================================================

-- Replace <your_warehouse> with your actual warehouse name
-- Or use the warehouse name from your profiles.yml

GRANT USAGE ON WAREHOUSE <your_warehouse> TO ROLE dbt_role;
GRANT OPERATE ON WAREHOUSE <your_warehouse> TO ROLE dbt_role;

-- Optional: Grant MODIFY for warehouse resizing (if needed)
-- GRANT MODIFY ON WAREHOUSE <your_warehouse> TO ROLE dbt_role;

-- ============================================================================
-- STEP 9: Grant Additional Privileges for dbt Operations
-- ============================================================================

-- Grant MONITOR for query history and performance analysis
GRANT MONITOR ON DATABASE <your_database> TO ROLE dbt_role;

-- Grant CREATE SCHEMA if dbt needs to create additional schemas
-- GRANT CREATE SCHEMA ON DATABASE <your_database> TO ROLE dbt_role;

-- ============================================================================
-- STEP 10: Verification
-- ============================================================================

-- Switch to dbt_role and verify grants
USE ROLE dbt_role;
USE DATABASE <your_database>;

-- Verify database access
SHOW GRANTS ON DATABASE <your_database>;

-- Verify schema access
SHOW GRANTS ON SCHEMA config;
SHOW GRANTS ON SCHEMA raw;
SHOW GRANTS ON SCHEMA refined;

-- Verify stage access
SHOW GRANTS ON STAGE config.adls_stage;

-- Verify file format access
SHOW GRANTS ON FILE FORMAT config.ff_csv;
SHOW GRANTS ON FILE FORMAT config.ff_json;
SHOW GRANTS ON FILE FORMAT config.ff_parquet;

-- Verify warehouse access
SHOW GRANTS ON WAREHOUSE <your_warehouse>;

-- Test stage connectivity
LIST @config.adls_stage LIMIT 10;

-- ============================================================================
-- Security Best Practices
-- ============================================================================
-- 
-- Least-Privilege Principles:
-- ✓ dbt_role has only necessary permissions
-- ✓ No ACCOUNTADMIN or SECURITYADMIN privileges
-- ✓ No DROP or DELETE privileges on schemas
-- ✓ Read-only access to external stage
-- ✓ DML only on RAW, Refined, and config schemas
--
-- Separation of Duties:
-- ✓ ACCOUNTADMIN creates infrastructure (stage, formats, schemas)
-- ✓ dbt_role performs data loading and transformation
-- ✓ Separate roles for production vs development
--
-- Audit and Monitoring:
-- ✓ Enable query history for dbt_role
-- ✓ Monitor failed queries and access patterns
-- ✓ Review grants periodically
-- ✓ Alert on privilege escalation attempts
--
-- Future Grants:
-- ✓ Use FUTURE TABLES grants for dynamic table creation
-- ✓ Review and update grants when adding new schemas
-- ✓ Document all custom grants in this file

-- ============================================================================
-- Multi-Environment Setup
-- ============================================================================
-- 
-- For separate dev/prod environments, create separate roles:
--
-- CREATE ROLE IF NOT EXISTS dbt_role_dev;
-- CREATE ROLE IF NOT EXISTS dbt_role_prod;
--
-- Grant to separate databases:
-- GRANT USAGE ON DATABASE analytics_dev TO ROLE dbt_role_dev;
-- GRANT USAGE ON DATABASE analytics_prod TO ROLE dbt_role_prod;
--
-- Or use separate schemas within same database:
-- GRANT USAGE ON SCHEMA raw_dev TO ROLE dbt_role_dev;
-- GRANT USAGE ON SCHEMA raw_prod TO ROLE dbt_role_prod;

-- ============================================================================
-- Troubleshooting
-- ============================================================================
-- 
-- If dbt operations fail with permission errors:
--
-- 1. Verify role is active:
--    SELECT CURRENT_ROLE();
--
-- 2. Check grants on specific object:
--    SHOW GRANTS ON TABLE <table_name>;
--    SHOW GRANTS TO ROLE dbt_role;
--
-- 3. Test specific operation:
--    CREATE TABLE test_table (id INT);
--    INSERT INTO test_table VALUES (1);
--    DROP TABLE test_table;
--
-- 4. Check warehouse access:
--    USE WAREHOUSE <your_warehouse>;
--
-- 5. Verify stage connectivity:
--    LIST @config.adls_stage;
--
-- Common Issues:
-- - "Insufficient privileges": Missing grant on object
-- - "Object does not exist": Schema or database not created
-- - "Cannot perform operation": Missing USAGE on warehouse
-- - "Access denied": Stage credentials invalid or expired

-- ============================================================================
