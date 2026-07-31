# DBT ADLS to Snowflake Loader

A metadata-driven data ingestion system that dynamically loads files from Azure Data Lake Storage (ADLS) into Snowflake using DBT run-operations.

## Overview

This project implements ingestion as a dbt run-operation macro (not dbt-managed models) that operates outside the standard dbt DAG. It uses a control table to orchestrate idempotent, auditable, and secure file loading with support for:

- Multiple file formats (CSV, JSON, Parquet)
- FULL and INCREMENTAL load modes
- Schema evolution
- Collision handling strategies
- Delete detection
- Comprehensive audit logging

## Project Structure

```
dbt_project/
├── dbt_project.yml              # Project configuration
├── profiles.yml                 # Snowflake connection (DO NOT COMMIT)
├── macros/                      # DBT macros for ingestion logic
├── models/
│   ├── raw/                     # RAW zone models (optional)
│   └── refined/                 # Refined zone models (optional)
├── seeds/                       # Control table seed data
├── tests/                       # Custom dbt tests
└── docs/                        # Documentation
```

## Setup

### 1. Environment Variables

Set the following environment variables (or configure in dbt Cloud):

```bash
export SNOWFLAKE_ACCOUNT="your_account"
export SNOWFLAKE_USER="your_user"
export SNOWFLAKE_PASSWORD="your_password"
export SNOWFLAKE_ROLE="DBT_ROLE"
export SNOWFLAKE_WAREHOUSE="DBT_WH"
export SNOWFLAKE_DATABASE="ANALYTICS"
```

### 2. Snowflake Infrastructure

Run the setup scripts in `setup/` to create:
- External stage with storage integration
- Control and audit tables
- File format objects
- Required grants

### 3. Install Dependencies

```bash
dbt deps
```

### 4. Validate Connection

```bash
dbt debug
```

### 5. Load Control Table

```bash
dbt seed --select initial_control_table
```

## Usage

### Load Files

```bash
# Load all active mappings
dbt run-operation load_files

# Dry-run mode (validation only)
dbt run-operation load_files --args '{dry_run: true}'

# Load specific group
dbt run-operation load_files --args '{group: "daily"}'

# Force reload (ignore idempotency)
dbt run-operation load_files --args '{force_reload: true}'
```

### Run Tests

```bash
dbt test
```

## Security

- **Never commit credentials**: profiles.yml is git-ignored
- **Use environment variables**: Store credentials in dbt Cloud or environment variables
- **Prefer storage integration**: Use Snowflake storage integration over SAS tokens
- **Rotate credentials**: If using SAS tokens, rotate every 24 hours

## Documentation

See `docs/` for detailed documentation on:
- Control table schema and configuration
- Audit log schema and queries
- Setup and configuration guide
- Troubleshooting

## License

[Your License]
