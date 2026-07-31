-- ============================================================================
-- Snowflake External Stage Setup - Storage Integration (PREFERRED METHOD)
-- ============================================================================
-- 
-- This script creates a Snowflake storage integration for secure access to
-- Azure Data Lake Storage (ADLS) without embedding credentials.
--
-- Prerequisites:
-- 1. ACCOUNTADMIN role or CREATE INTEGRATION privilege
-- 2. Azure tenant ID and storage account details
-- 3. Azure RBAC configured for Snowflake service principal
--
-- Security Benefits:
-- - No credential rotation required
-- - Snowflake manages authentication
-- - Least-privilege access via Azure RBAC
-- ============================================================================

USE ROLE ACCOUNTADMIN;

-- ============================================================================
-- STEP 1: Create Storage Integration
-- ============================================================================
-- Replace placeholders with your actual values:
-- - <tenant_id>: Your Azure AD tenant ID
-- - <storage_account>: Your ADLS storage account name
-- - <container>: Your ADLS container name
-- - <path>: Optional subdirectory path (or leave empty for root)

CREATE STORAGE INTEGRATION IF NOT EXISTS adls_integration
  TYPE = EXTERNAL_STAGE
  STORAGE_PROVIDER = AZURE
  ENABLED = TRUE
  AZURE_TENANT_ID = '<tenant_id>'
  STORAGE_ALLOWED_LOCATIONS = ('azure://<storage_account>.blob.core.windows.net/<container>/<path>');

-- ============================================================================
-- STEP 2: Retrieve Azure Consent URL
-- ============================================================================
-- Run this command and follow the consent URL to grant Snowflake access
-- to your Azure storage account

DESC STORAGE INTEGRATION adls_integration;

-- Copy the AZURE_CONSENT_URL value and open it in a browser
-- Sign in with an Azure account that has permissions to grant consent
-- This creates a service principal in your Azure AD

-- ============================================================================
-- STEP 3: Grant Usage to dbt Role
-- ============================================================================

GRANT USAGE ON INTEGRATION adls_integration TO ROLE dbt_role;

-- ============================================================================
-- STEP 4: Create External Stage
-- ============================================================================
-- This stage references the storage integration and points to your ADLS container

USE ROLE dbt_role;
USE DATABASE <your_database>;
USE SCHEMA config;

CREATE STAGE IF NOT EXISTS config.adls_stage
  URL = 'azure://<storage_account>.blob.core.windows.net/<container>/<path>'
  STORAGE_INTEGRATION = adls_integration;

-- ============================================================================
-- STEP 5: Test Stage Connectivity
-- ============================================================================
-- List files in the stage to verify connectivity

LIST @config.adls_stage;

-- Expected output: List of files in your ADLS container
-- If you see an error, verify:
-- 1. Azure consent was granted successfully
-- 2. Storage integration is enabled
-- 3. URL matches your ADLS container path
-- 4. Azure RBAC grants Snowflake service principal read access

-- ============================================================================
-- STEP 6: Grant Stage Access to dbt Role
-- ============================================================================

USE ROLE ACCOUNTADMIN;
GRANT READ ON STAGE config.adls_stage TO ROLE dbt_role;

-- ============================================================================
-- Verification
-- ============================================================================

USE ROLE dbt_role;

-- Verify you can list files
LIST @config.adls_stage;

-- Verify you can query file metadata
SELECT 
  metadata$filename AS file_name,
  metadata$file_size AS file_size,
  metadata$file_last_modified AS last_modified
FROM @config.adls_stage
LIMIT 10;

-- ============================================================================
-- Notes
-- ============================================================================
-- 
-- Storage Integration Benefits:
-- - No credential rotation required
-- - Centralized access management via Azure RBAC
-- - Audit trail in Azure AD
-- - Supports multiple stages with same integration
--
-- Azure RBAC Configuration:
-- 1. Navigate to your ADLS storage account in Azure Portal
-- 2. Go to Access Control (IAM)
-- 3. Add role assignment: "Storage Blob Data Reader"
-- 4. Assign to the Snowflake service principal (created during consent)
-- 5. Scope to container or specific path for least-privilege access
--
-- Troubleshooting:
-- - If LIST fails with "access denied", verify Azure RBAC permissions
-- - If consent URL expired, recreate storage integration
-- - If URL mismatch, verify STORAGE_ALLOWED_LOCATIONS includes your path
-- ============================================================================
