-- ============================================================================
-- Snowflake External Stage Setup - Service Principal (ALTERNATIVE METHOD)
-- ============================================================================
-- 
-- This script creates a Snowflake external stage using Azure AD Service Principal.
-- Use this method if storage integration is not available and you prefer
-- service principal authentication over SAS tokens.
--
-- Prerequisites:
-- 1. Azure AD service principal created
-- 2. Service principal granted "Storage Blob Data Reader" role on ADLS container
-- 3. Client ID, client secret, and tenant ID available
--
-- Security: Store credentials in Snowflake secrets or dbt Cloud environment variables
-- ============================================================================

USE ROLE dbt_role;
USE DATABASE <your_database>;
USE SCHEMA config;

-- ============================================================================
-- STEP 1: Create Service Principal in Azure
-- ============================================================================
-- 
-- Azure Portal Method:
-- 1. Navigate to Azure Active Directory
-- 2. Go to "App registrations" > "New registration"
-- 3. Name: "snowflake-adls-reader"
-- 4. Supported account types: Single tenant
-- 5. Click "Register"
-- 6. Copy "Application (client) ID" and "Directory (tenant) ID"
-- 7. Go to "Certificates & secrets" > "New client secret"
-- 8. Description: "Snowflake ADLS access"
-- 9. Expiry: 12 months (or per your policy)
-- 10. Click "Add" and copy the secret value immediately
--
-- Azure CLI Method:
-- az ad sp create-for-rbac \
--   --name snowflake-adls-reader \
--   --role "Storage Blob Data Reader" \
--   --scopes /subscriptions/<subscription_id>/resourceGroups/<rg>/providers/Microsoft.Storage/storageAccounts/<account>/blobServices/default/containers/<container>

-- ============================================================================
-- STEP 2: Grant Service Principal Access to ADLS
-- ============================================================================
-- 
-- Azure Portal Method:
-- 1. Navigate to your storage account
-- 2. Go to "Access Control (IAM)"
-- 3. Click "Add role assignment"
-- 4. Role: "Storage Blob Data Reader"
-- 5. Assign access to: "User, group, or service principal"
-- 6. Select: "snowflake-adls-reader"
-- 7. Click "Save"
--
-- Azure CLI Method:
-- az role assignment create \
--   --assignee <client_id> \
--   --role "Storage Blob Data Reader" \
--   --scope /subscriptions/<subscription_id>/resourceGroups/<rg>/providers/Microsoft.Storage/storageAccounts/<account>/blobServices/default/containers/<container>

-- ============================================================================
-- STEP 3: Create External Stage with Service Principal
-- ============================================================================
-- Replace placeholders:
-- - <storage_account>: Your ADLS storage account name
-- - <container>: Your ADLS container name
-- - <path>: Optional subdirectory path
-- - <client_id>: Service principal application (client) ID
-- - <client_secret>: Service principal client secret
-- - <tenant_id>: Azure AD tenant ID

CREATE OR REPLACE STAGE config.adls_stage
  URL = 'azure://<storage_account>.blob.core.windows.net/<container>/<path>'
  CREDENTIALS = (
    AZURE_CLIENT_ID = '<client_id>'
    AZURE_CLIENT_SECRET = '<client_secret>'
    AZURE_TENANT_ID = '<tenant_id>'
  );

-- ============================================================================
-- STEP 4: Test Stage Connectivity
-- ============================================================================

LIST @config.adls_stage;

-- Expected output: List of files in your ADLS container
-- If you see an error, verify:
-- 1. Service principal has "Storage Blob Data Reader" role
-- 2. Client secret is valid and not expired
-- 3. Client ID and tenant ID are correct
-- 4. URL matches your ADLS container path

-- ============================================================================
-- STEP 5: Verify File Metadata Access
-- ============================================================================

SELECT 
  metadata$filename AS file_name,
  metadata$file_size AS file_size,
  metadata$file_last_modified AS last_modified
FROM @config.adls_stage
LIMIT 10;

-- ============================================================================
-- Service Principal Secret Rotation Procedure
-- ============================================================================
-- 
-- Client secrets expire (typically 12-24 months). Follow this rotation procedure:
--
-- 1. Generate new client secret in Azure AD (before old one expires):
--    - Navigate to App registration > Certificates & secrets
--    - Click "New client secret"
--    - Set expiry date
--    - Copy new secret value
--
-- 2. Update stage with new secret:
--
--    ALTER STAGE config.adls_stage
--      SET CREDENTIALS = (
--        AZURE_CLIENT_ID = '<client_id>'
--        AZURE_CLIENT_SECRET = '<new_client_secret>'
--        AZURE_TENANT_ID = '<tenant_id>'
--      );
--
-- 3. Test connectivity:
--
--    LIST @config.adls_stage;
--
-- 4. Delete old client secret in Azure AD after verification
--
-- Best Practice: Set calendar reminders for secret expiration and rotate
-- at least 30 days before expiry.

-- ============================================================================
-- Environment Variable Approach (Recommended)
-- ============================================================================
-- 
-- Store credentials in dbt Cloud environment variables or Snowflake secrets:
--
-- dbt Cloud Environment Variables:
-- - AZURE_CLIENT_ID
-- - AZURE_CLIENT_SECRET
-- - AZURE_TENANT_ID
--
-- In dbt macro:
-- {% set client_id = env_var('AZURE_CLIENT_ID') %}
-- {% set client_secret = env_var('AZURE_CLIENT_SECRET') %}
-- {% set tenant_id = env_var('AZURE_TENANT_ID') %}
--
-- CREATE OR REPLACE STAGE config.adls_stage
--   URL = 'azure://...'
--   CREDENTIALS = (
--     AZURE_CLIENT_ID = '{{ client_id }}'
--     AZURE_CLIENT_SECRET = '{{ client_secret }}'
--     AZURE_TENANT_ID = '{{ tenant_id }}'
--   );

-- ============================================================================
-- Least-Privilege Configuration
-- ============================================================================
-- 
-- Service Principal Permissions:
-- ✓ Role: "Storage Blob Data Reader" (read-only)
-- ✗ Avoid: "Storage Blob Data Contributor" (read/write)
-- ✗ Avoid: "Storage Blob Data Owner" (full control)
--
-- Scope:
-- ✓ Container-level: /containers/<container>
-- ✓ Path-level: /containers/<container>/blobs/<path>/*
-- ✗ Avoid: Storage account-level (too broad)
--
-- Network:
-- ✓ Configure Azure Storage firewall to allow Snowflake IP ranges
-- ✓ Use private endpoints if available
--
-- Monitoring:
-- ✓ Enable Azure Storage diagnostic logs
-- ✓ Monitor service principal sign-in activity
-- ✓ Alert on failed authentication attempts

-- ============================================================================
-- Security Checklist
-- ============================================================================
-- 
-- ✓ Service principal has read-only permissions
-- ✓ Service principal scoped to specific container/path
-- ✓ Client secret stored in secrets manager (not in code)
-- ✓ Client secret expiry tracked and rotation scheduled
-- ✓ Azure Storage firewall configured
-- ✓ Diagnostic logging enabled
-- ✓ No credentials in version control
-- ✓ Regular access reviews performed
--
-- ============================================================================
