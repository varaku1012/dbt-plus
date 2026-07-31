# Snowflake Infrastructure Setup Guide

This directory contains SQL scripts to set up the Snowflake infrastructure required for the DBT ADLS to Snowflake loader.

## Setup Order

Execute the scripts in the following order:

### 1. External Stage Setup (Choose ONE method)

**Option A: Storage Integration (RECOMMENDED)**
```bash
# Execute: 01_create_storage_integration.sql
```
- Most secure method
- No credential rotation required
- Requires ACCOUNTADMIN privileges
- Follow Azure consent workflow

**Option B: SAS Token**
```bash
# Execute: 02_create_stage_sas_token.sql
```
- Use if storage integration unavailable
- Requires 24-hour token rotation
- Store token in environment variables

**Option C: Service Principal**
```bash
# Execute: 03_create_stage_service_principal.sql
```
- Use if storage integration unavailable
- Requires periodic secret rotation
- Store credentials in secrets manager

### 2. File Formats

```bash
# Execute: 04_create_file_formats.sql
```
Creates centralized FILE_FORMAT objects for CSV, JSON, and Parquet files.

### 3. Grants Configuration

```bash
# Execute: 05_configure_grants.sql
```
Configures all necessary grants for the dbt_role to execute load operations.

## Prerequisites

Before running these scripts:

1. **Snowflake Access**
   - ACCOUNTADMIN role (for storage integration and role creation)
   - Or SECURITYADMIN role (for grants only)

2. **Azure Access** (for storage integration or service principal)
   - Azure AD permissions to grant consent
   - Or permissions to create service principals
   - Or permissions to generate SAS tokens

3. **Environment Variables**
   Set these in your environment or dbt Cloud:
   ```bash
   export SNOWFLAKE_ACCOUNT="your_account"
   export SNOWFLAKE_USER="your_user"
   export SNOWFLAKE_PASSWORD="your_password"
   export SNOWFLAKE_ROLE="ACCOUNTADMIN"
   export SNOWFLAKE_WAREHOUSE="your_warehouse"
   export SNOWFLAKE_DATABASE="your_database"
   ```

## Customization

Before executing the scripts, replace these placeholders:

- `<your_database>`: Your Snowflake database name (e.g., ANALYTICS)
- `<your_warehouse>`: Your Snowflake warehouse name (e.g., DBT_WH)
- `<storage_account>`: Your Azure storage account name
- `<container>`: Your ADLS container name
- `<path>`: Optional subdirectory path in ADLS
- `<tenant_id>`: Your Azure AD tenant ID
- `<client_id>`: Service principal client ID (if using service principal)
- `<client_secret>`: Service principal secret (if using service principal)
- `<sas_token>`: SAS token (if using SAS token method)

## Verification

After running all scripts, verify the setup:

```sql
-- Switch to dbt_role
USE ROLE dbt_role;
USE DATABASE <your_database>;

-- Test stage connectivity
LIST @config.adls_stage LIMIT 10;

-- Verify file formats exist
SHOW FILE FORMATS IN SCHEMA config;

-- Verify grants
SHOW GRANTS TO ROLE dbt_role;
```

## Security Checklist

- [ ] Credentials stored in environment variables or secrets manager
- [ ] No credentials committed to version control
- [ ] profiles.yml added to .gitignore
- [ ] Storage integration consent granted (if using storage integration)
- [ ] SAS token rotation scheduled (if using SAS tokens)
- [ ] Service principal secret expiry tracked (if using service principal)
- [ ] dbt_role has least-privilege permissions
- [ ] Azure RBAC configured for read-only access
- [ ] Snowflake query history monitoring enabled

## Troubleshooting

### Stage Connectivity Issues

**Error: "Access denied"**
- Verify Azure RBAC permissions
- Check storage integration consent status
- Verify SAS token is valid and not expired
- Verify service principal credentials are correct

**Error: "Stage does not exist"**
- Verify stage was created successfully
- Check database and schema context
- Verify grants on stage

### Permission Issues

**Error: "Insufficient privileges"**
- Verify all grants were applied
- Check current role: `SELECT CURRENT_ROLE();`
- Review grants: `SHOW GRANTS TO ROLE dbt_role;`

**Error: "Cannot perform operation"**
- Verify warehouse access
- Check warehouse is running
- Verify USAGE and OPERATE grants on warehouse

### File Format Issues

**Error: "File format does not exist"**
- Verify file formats were created
- Check schema context
- Verify USAGE grants on file formats

## Next Steps

After completing infrastructure setup:

1. Load control table seed data:
   ```bash
   dbt seed --select initial_control_table
   ```

2. Validate dbt connection:
   ```bash
   dbt debug
   ```

3. Proceed to task 2: Create control and audit tables

## Support

For issues or questions:
- Review the design document: `.kiro/specs/dbt-adls-snowflake-loader/design.md`
- Review the requirements: `.kiro/specs/dbt-adls-snowflake-loader/requirements.md`
- Check Snowflake documentation: https://docs.snowflake.com
- Check Azure documentation: https://docs.microsoft.com/azure
