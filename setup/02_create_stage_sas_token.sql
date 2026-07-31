-- ============================================================================
-- Snowflake External Stage Setup - SAS Token (ALTERNATIVE METHOD)
-- ============================================================================
-- 
-- This script creates a Snowflake external stage using Azure SAS tokens.
-- Use this method only if storage integration is not available.
--
-- SECURITY REQUIREMENTS:
-- - Maximum 24-hour token lifetime
-- - Path-scoped to specific container/path
-- - Read-only permissions (List + Read)
-- - Rotation with overlap (generate new before old expires)
--
-- WARNING: SAS tokens require regular rotation. Storage integration is preferred.
-- ============================================================================

USE ROLE dbt_role;
USE DATABASE <your_database>;
USE SCHEMA config;

-- ============================================================================
-- STEP 1: Generate SAS Token in Azure
-- ============================================================================
-- 
-- Azure Portal Method:
-- 1. Navigate to your storage account
-- 2. Go to "Shared access signature"
-- 3. Configure:
--    - Allowed services: Blob
--    - Allowed resource types: Container, Object
--    - Allowed permissions: Read, List
--    - Start time: Now
--    - Expiry time: 24 hours from now (maximum)
--    - Allowed protocols: HTTPS only
--    - Signing key: key1 or key2
-- 4. Click "Generate SAS and connection string"
-- 5. Copy the SAS token (starts with "?sv=...")
--
-- Azure CLI Method:
-- az storage container generate-sas \
--   --account-name <storage_account> \
--   --name <container> \
--   --permissions rl \
--   --expiry $(date -u -d "24 hours" '+%Y-%m-%dT%H:%MZ') \
--   --https-only \
--   --output tsv

-- ============================================================================
-- STEP 2: Create External Stage with SAS Token
-- ============================================================================
-- Replace placeholders:
-- - <storage_account>: Your ADLS storage account name
-- - <container>: Your ADLS container name
-- - <path>: Optional subdirectory path
-- - <sas_token>: Your generated SAS token (including leading "?")

CREATE OR REPLACE STAGE config.adls_stage
  URL = 'azure://<storage_account>.blob.core.windows.net/<container>/<path>'
  CREDENTIALS = (AZURE_SAS_TOKEN = '<sas_token>');

-- ============================================================================
-- STEP 3: Test Stage Connectivity
-- ============================================================================

LIST @config.adls_stage;

-- Expected output: List of files in your ADLS container
-- If you see an error, verify:
-- 1. SAS token is valid and not expired
-- 2. SAS token has Read and List permissions
-- 3. URL matches your ADLS container path
-- 4. SAS token is path-scoped correctly

-- ============================================================================
-- STEP 4: Verify File Metadata Access
-- ============================================================================

SELECT 
  metadata$filename AS file_name,
  metadata$file_size AS file_size,
  metadata$file_last_modified AS last_modified
FROM @config.adls_stage
LIMIT 10;

-- ============================================================================
-- SAS Token Rotation Procedure
-- ============================================================================
-- 
-- IMPORTANT: SAS tokens expire after 24 hours. Follow this rotation procedure:
--
-- 1. Schedule rotation 1 hour before expiration
-- 2. Generate new SAS token in Azure (24-hour lifetime)
-- 3. Update stage with new token:
--
--    ALTER STAGE config.adls_stage
--      SET CREDENTIALS = (AZURE_SAS_TOKEN = '<new_sas_token>');
--
-- 4. Test connectivity:
--
--    LIST @config.adls_stage;
--
-- 5. Old token expires automatically after 24 hours
--
-- Automation Options:
-- - Azure Key Vault with automatic rotation
-- - Snowflake task to refresh token from Key Vault
-- - External orchestration (Airflow, Azure Functions) to rotate token
--
-- Best Practice: Store SAS token in Snowflake secrets or dbt Cloud environment
-- variables, never in SQL files or version control.

-- ============================================================================
-- Environment Variable Approach (Recommended)
-- ============================================================================
-- 
-- Instead of hardcoding the SAS token, use dbt Cloud environment variables:
--
-- 1. In dbt Cloud, set environment variable: AZURE_SAS_TOKEN
-- 2. In dbt macro, reference the variable:
--
-- {% set sas_token = env_var('AZURE_SAS_TOKEN') %}
-- CREATE OR REPLACE STAGE config.adls_stage
--   URL = 'azure://...'
--   CREDENTIALS = (AZURE_SAS_TOKEN = '{{ sas_token }}');
--
-- This approach keeps credentials out of code and simplifies rotation.

-- ============================================================================
-- Security Checklist
-- ============================================================================
-- 
-- ✓ SAS token lifetime ≤ 24 hours
-- ✓ SAS token scoped to specific container/path
-- ✓ SAS token has read-only permissions (no write/delete)
-- ✓ SAS token uses HTTPS only
-- ✓ SAS token stored in secrets manager (not in code)
-- ✓ Rotation procedure documented and automated
-- ✓ Monitoring for token expiration
-- ✓ Fallback plan if rotation fails
--
-- ============================================================================
