# Deployment Guide

This document describes how to deploy dbt-plus to QA and Production environments.

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Environment Setup](#environment-setup)
- [GitHub Secrets Configuration](#github-secrets-configuration)
- [Deployment Workflows](#deployment-workflows)
- [Manual Deployment](#manual-deployment)
- [Troubleshooting](#troubleshooting)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                    GitHub Repository                             │
│                        (main branch)                             │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│                   GitHub Actions CI/CD                           │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐          │
│  │  PR Checks   │  │   QA Deploy  │  │ Prod Deploy  │          │
│  │  (Lint+Test) │  │ (Auto/Manual)│  │  (Manual)    │          │
│  └──────────────┘  └──────────────┘  └──────────────┘          │
└─────────────────────────────────────────────────────────────────┘
                             │
        ┌────────────────────┼────────────────────┐
        ▼                    ▼                    ▼
┌──────────────┐    ┌──────────────┐    ┌──────────────┐
│  Snowflake   │    │  Snowflake   │    │  Snowflake   │
│     DEV      │    │      QA      │    │    PROD      │
│  ANALYTICS   │    │ ANALYTICS_QA │    │  ANALYTICS   │
└──────────────┘    └──────────────┘    └──────────────┘
```

### Environment Profiles

| Environment | Database | Warehouse | Role | Threads |
|-------------|----------|-----------|------|---------|
| dev | ANALYTICS | DBT_WH | DBT_ROLE | 4 |
| qa | ANALYTICS_QA | DBT_WH_QA | DBT_ROLE_QA | 4 |
| prod | ANALYTICS | DBT_WH | DBT_ROLE | 8 |

---

## Environment Setup

### 1. QA Environment (First-Time Setup)

Run the setup script in Snowflake as ACCOUNTADMIN:

```bash
# Option 1: Using SnowSQL
snowsql -f setup/00_create_qa_environment.sql

# Option 2: Copy contents to Snowflake worksheet and execute
```

This creates:
- `ANALYTICS_QA` database
- `DBT_WH_QA` warehouse (X-SMALL)
- `DBT_ROLE_QA` role
- `config`, `raw`, `refined` schemas
- All required grants

### 2. Run Remaining Setup Scripts

After creating the QA database, run the setup scripts (01-08) against QA:

```sql
USE DATABASE ANALYTICS_QA;

-- Run each setup script in order
-- Modify any hardcoded database references to ANALYTICS_QA
```

### 3. Load Initial Seed Data

```bash
# Set environment variables
export SNOWFLAKE_ACCOUNT="your_account"
export SNOWFLAKE_USER="your_user"
export SNOWFLAKE_PASSWORD="your_password"
export SNOWFLAKE_DATABASE="ANALYTICS_QA"
export SNOWFLAKE_WAREHOUSE="DBT_WH_QA"
export SNOWFLAKE_ROLE="DBT_ROLE_QA"

# Install dbt packages
dbt deps

# Verify connection
dbt debug --target qa

# Load seed data
dbt seed --target qa --full-refresh
```

---

## GitHub Secrets Configuration

Navigate to: **Repository → Settings → Secrets and variables → Actions**

### Required Secrets for QA

| Secret Name | Description | Example |
|-------------|-------------|---------|
| `SNOWFLAKE_ACCOUNT_QA` | Snowflake account identifier | `xy12345.us-east-1` |
| `SNOWFLAKE_USER_QA` | QA service account username | `DBT_SERVICE_USER_QA` |
| `SNOWFLAKE_PASSWORD_QA` | QA service account password | `<secure_password>` |

### Required Secrets for Production

| Secret Name | Description | Example |
|-------------|-------------|---------|
| `SNOWFLAKE_ACCOUNT_PROD` | Snowflake account identifier | `xy12345.us-east-1` |
| `SNOWFLAKE_USER_PROD` | Prod service account username | `DBT_SERVICE_USER` |
| `SNOWFLAKE_PASSWORD_PROD` | Prod service account password | `<secure_password>` |

### Optional: Shared Secrets (for PR validation)

| Secret Name | Description |
|-------------|-------------|
| `SNOWFLAKE_ACCOUNT` | Shared account for dev/compile checks |
| `SNOWFLAKE_USER` | Shared user for dev |
| `SNOWFLAKE_PASSWORD` | Shared password for dev |

---

## Deployment Workflows

### Automatic Deployments

| Trigger | Environment | Mode |
|---------|-------------|------|
| PR opened/updated | - | Lint + Compile check only |
| Merge to `main` | QA | Dry-run (validation only) |

### Manual Deployments

Navigate to: **Actions → dbt CI/CD Pipeline → Run workflow**

#### Parameters

| Parameter | Description | Options |
|-----------|-------------|---------|
| `environment` | Target environment | `qa`, `prod` |
| `dry_run` | Validation only, no data load | `true`, `false` |
| `group` | Filter by group_tags | e.g., `daily`, `hourly` |
| `force_reload` | Override idempotency | `true`, `false` |

### Deployment Examples

#### Deploy to QA (Dry Run)
```yaml
environment: qa
dry_run: true
group: (empty)
force_reload: false
```

#### Deploy to QA (Actual Load)
```yaml
environment: qa
dry_run: false
group: (empty)
force_reload: false
```

#### Deploy Specific Group to QA
```yaml
environment: qa
dry_run: false
group: daily
force_reload: false
```

#### Force Reload to QA
```yaml
environment: qa
dry_run: false
group: (empty)
force_reload: true
```

#### Deploy to Production
```yaml
environment: prod
dry_run: false
group: (empty)
force_reload: false
```

---

## Manual Deployment

If you need to deploy manually without GitHub Actions:

### QA Deployment

```bash
# Set QA environment variables
export SNOWFLAKE_ACCOUNT="your_account"
export SNOWFLAKE_USER="your_qa_user"
export SNOWFLAKE_PASSWORD="your_qa_password"
export SNOWFLAKE_DATABASE="ANALYTICS_QA"
export SNOWFLAKE_WAREHOUSE="DBT_WH_QA"
export SNOWFLAKE_ROLE="DBT_ROLE_QA"

# Install packages
dbt deps

# Verify connection
dbt debug --target qa

# Run tests
dbt test --target qa

# Dry run (validation)
dbt run-operation load_files --target qa --args '{dry_run: true}'

# Actual load
dbt run-operation load_files --target qa

# Load specific group
dbt run-operation load_files --target qa --args '{group: "daily"}'

# Force reload
dbt run-operation load_files --target qa --args '{force_reload: true}'
```

### Production Deployment

```bash
# Set Production environment variables
export SNOWFLAKE_ACCOUNT="your_account"
export SNOWFLAKE_USER="your_prod_user"
export SNOWFLAKE_PASSWORD="your_prod_password"
export SNOWFLAKE_DATABASE="ANALYTICS"
export SNOWFLAKE_WAREHOUSE="DBT_WH"
export SNOWFLAKE_ROLE="DBT_ROLE"

# Same commands as QA, but with --target prod
dbt run-operation load_files --target prod
```

---

## Pipeline Jobs

### Job 1: lint-and-validate (PR only)

- SQLFluff linting
- dbt compile syntax check
- Runs on all pull requests

### Job 2: deploy-qa

- Deploys to QA environment
- Auto-triggers on merge to main
- Can be manually triggered
- Includes seed data refresh

### Job 3: integration-tests

- Runs Python property tests
- Executes after deploy-qa
- Validates data quality

### Job 4: validate-deployment

- Checks `dbt_run_summary` table
- Fails if any mappings failed
- Provides deployment status

### Job 5: deploy-prod

- Manual trigger only
- Requires `prod` environment selection
- Protected by GitHub environment rules

---

## Troubleshooting

### Connection Issues

```bash
# Test connection
dbt debug --target qa

# Common issues:
# - Wrong account format (should be: xy12345.region)
# - IP not allowlisted in Snowflake
# - Role doesn't have required grants
```

### Load Failures

Check the audit log:
```sql
SELECT *
FROM ANALYTICS_QA.config.dbt_audit_log
WHERE load_status = 'FAILED'
ORDER BY audit_ts DESC
LIMIT 10;
```

Check run summary:
```sql
SELECT *
FROM ANALYTICS_QA.config.dbt_run_summary
ORDER BY run_started_at DESC
LIMIT 5;
```

### Permission Issues

Verify grants:
```sql
SHOW GRANTS TO ROLE DBT_ROLE_QA;
SHOW GRANTS ON DATABASE ANALYTICS_QA;
SHOW GRANTS ON SCHEMA ANALYTICS_QA.config;
```

### Workflow Failures

1. Check Actions tab for error logs
2. Download dbt artifacts from workflow run
3. Review `target/run_results.json`
4. Check `logs/dbt.log`

---

## Security Best Practices

1. **Never commit credentials** - Use GitHub secrets
2. **Use service accounts** - Create dedicated users for CI/CD
3. **Rotate passwords** - Quarterly rotation recommended
4. **Limit role permissions** - Only grant what's needed
5. **Enable MFA** - For human users accessing Snowflake
6. **Review audit logs** - Monitor for suspicious activity

---

## Related Documentation

- [CLAUDE.md](../CLAUDE.md) - Project overview and commands
- [setup/README.md](../setup/README.md) - Infrastructure setup guide
- [ARCHITECTURE.md](../ARCHITECTURE.md) - System architecture
