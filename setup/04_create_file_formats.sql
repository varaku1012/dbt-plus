-- ============================================================================
-- Centralized FILE_FORMAT Objects
-- ============================================================================
-- 
-- This script creates reusable FILE_FORMAT objects for CSV, JSON, and Parquet
-- files. These formats serve as defaults and can be overridden per-mapping
-- using file_format_options in the control table.
--
-- Requirements: 14.1
-- ============================================================================

USE ROLE dbt_role;
USE DATABASE <your_database>;
USE SCHEMA config;

-- ============================================================================
-- CSV File Format (Default)
-- ============================================================================
-- 
-- Default CSV format with common settings:
-- - Comma delimiter
-- - Header row skipped
-- - Fields optionally enclosed by double quotes
-- - Backslash escape character
-- - NULL values: 'NULL' and empty strings
-- - Error handling: abort on error

CREATE OR REPLACE FILE FORMAT config.ff_csv
  TYPE = 'CSV'
  COMPRESSION = 'AUTO'
  FIELD_DELIMITER = ','
  RECORD_DELIMITER = '\n'
  SKIP_HEADER = 1
  FIELD_OPTIONALLY_ENCLOSED_BY = '"'
  ESCAPE = '\\'
  ESCAPE_UNENCLOSED_FIELD = '\\'
  TRIM_SPACE = FALSE
  ERROR_ON_COLUMN_COUNT_MISMATCH = TRUE
  NULL_IF = ('NULL', '')
  EMPTY_FIELD_AS_NULL = TRUE
  ENCODING = 'UTF8'
  DATE_FORMAT = 'AUTO'
  TIME_FORMAT = 'AUTO'
  TIMESTAMP_FORMAT = 'AUTO';

-- ============================================================================
-- JSON File Format (VARIANT Landing)
-- ============================================================================
-- 
-- Default JSON format for landing data as VARIANT:
-- - Strip outer array for array-of-objects files
-- - Preserve null values
-- - Error handling: abort on error

CREATE OR REPLACE FILE FORMAT config.ff_json
  TYPE = 'JSON'
  COMPRESSION = 'AUTO'
  ENABLE_OCTAL = FALSE
  ALLOW_DUPLICATE = FALSE
  STRIP_OUTER_ARRAY = TRUE
  STRIP_NULL_VALUES = FALSE
  IGNORE_UTF8_ERRORS = FALSE
  SKIP_BYTE_ORDER_MARK = TRUE;

-- ============================================================================
-- Parquet File Format (Native Support)
-- ============================================================================
-- 
-- Default Parquet format with automatic schema inference:
-- - Binary format with columnar storage
-- - Automatic schema detection
-- - Efficient for large datasets

CREATE OR REPLACE FILE FORMAT config.ff_parquet
  TYPE = 'PARQUET'
  COMPRESSION = 'AUTO'
  BINARY_AS_TEXT = TRUE
  TRIM_SPACE = FALSE
  NULL_IF = ();

-- ============================================================================
-- Verification
-- ============================================================================

-- List all file formats in config schema
SHOW FILE FORMATS IN SCHEMA config;

-- Describe each format to verify settings
DESC FILE FORMAT config.ff_csv;
DESC FILE FORMAT config.ff_json;
DESC FILE FORMAT config.ff_parquet;

-- ============================================================================
-- Usage Examples
-- ============================================================================

-- Example 1: Load CSV with default format
-- COPY INTO raw.sales.raw_orders
-- FROM @config.adls_stage/orders.csv
-- FILE_FORMAT = (FORMAT_NAME = 'config.ff_csv');

-- Example 2: Load JSON with default format
-- COPY INTO raw.events.raw_clickstream
-- FROM @config.adls_stage/events.json
-- FILE_FORMAT = (FORMAT_NAME = 'config.ff_json');

-- Example 3: Load Parquet with default format
-- COPY INTO raw.analytics.raw_pageviews
-- FROM @config.adls_stage/pageviews.parquet
-- FILE_FORMAT = (FORMAT_NAME = 'config.ff_parquet');

-- ============================================================================
-- Per-Mapping Overrides
-- ============================================================================
-- 
-- The control table supports per-mapping file_format_options (JSON) to override
-- default settings. Examples:
--
-- CSV with pipe delimiter:
-- file_format_options = {"delimiter": "|", "quote": "'"}
--
-- CSV with custom null handling:
-- file_format_options = {"null_if": ["NA", "N/A", "NULL", ""]}
--
-- JSON without stripping outer array:
-- file_format_options = {"strip_outer_array": false}
--
-- The load_files macro will create temporary FILE_FORMAT objects with these
-- overrides when needed.

-- ============================================================================
-- Grant Usage to dbt Role
-- ============================================================================

USE ROLE ACCOUNTADMIN;

GRANT USAGE ON FILE FORMAT config.ff_csv TO ROLE dbt_role;
GRANT USAGE ON FILE FORMAT config.ff_json TO ROLE dbt_role;
GRANT USAGE ON FILE FORMAT config.ff_parquet TO ROLE dbt_role;

-- ============================================================================
-- Notes
-- ============================================================================
-- 
-- CSV Format Considerations:
-- - SKIP_HEADER = 1 assumes first row is header
-- - ERROR_ON_COLUMN_COUNT_MISMATCH = TRUE enforces schema consistency
-- - Adjust FIELD_DELIMITER for TSV (tab) or pipe-delimited files
-- - Use TRIM_SPACE = TRUE if leading/trailing spaces should be removed
--
-- JSON Format Considerations:
-- - STRIP_OUTER_ARRAY = TRUE handles array-of-objects files
-- - Set to FALSE for single-object JSON files
-- - STRIP_NULL_VALUES = FALSE preserves null fields (recommended)
-- - For nested JSON, query VARIANT columns with dot notation or FLATTEN
--
-- Parquet Format Considerations:
-- - Schema is automatically inferred from Parquet metadata
-- - BINARY_AS_TEXT = TRUE converts binary columns to text
-- - Parquet is most efficient for large datasets (columnar compression)
-- - Supports complex types (arrays, structs) via VARIANT
--
-- Performance Tips:
-- - Use Parquet for large datasets (best compression and query performance)
-- - Use JSON for semi-structured data with varying schemas
-- - Use CSV for compatibility with legacy systems
-- - Consider converting CSV to Parquet for long-term storage
--
-- ============================================================================
