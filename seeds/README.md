# Control Table Seed Data

## Overview

This directory contains seed data for the `config.file_load_control` table. The seed provides sample mappings that demonstrate various configuration options for the ADLS to Snowflake ingestion system.

## Files

### initial_control_table.csv

Sample control table mappings with diverse examples covering:

- **File Formats**: CSV, JSON, and Parquet
- **Load Modes**: FULL and INCREMENTAL
- **Priority Ordering**: Different priority_order values (5, 10, 15, 20, etc.)
- **File Format Options**: Custom delimiters, quotes, null handling, JSON options
- **Collision Strategies**: LAST_WRITE_WINS and FIRST_WRITE_WINS
- **Schema Evolution**: Both enabled and disabled
- **Delete Detection**: Enabled for some INCREMENTAL loads
- **Load Once**: Historical/reference data that should only load once
- **Group Tags**: daily, hourly, historical, reference, realtime

## Sample Mappings

### 1. Sales Orders (Priority 10)
- **Pattern**: `sales/orders_*.csv`
- **Mode**: FULL load
- **Format**: CSV with defaults
- **Group**: daily
- **Use Case**: Daily full refresh of sales orders

### 2. Sales Customers (Priority 15)
- **Pattern**: `sales/customers.csv`
- **Mode**: INCREMENTAL on `customer_id`
- **Format**: CSV with pipe delimiter and custom quote/null handling
- **Group**: daily
- **Use Case**: Incremental customer dimension updates

### 3. Event Clickstream (Priority 20)
- **Pattern**: `events/clickstream_*.json`
- **Mode**: INCREMENTAL on `event_id,timestamp`
- **Format**: JSON with strip_outer_array
- **Group**: hourly
- **Use Case**: Streaming event data with composite key

### 4. Analytics Pageviews (Priority 30)
- **Pattern**: `analytics/pageviews.parquet`
- **Mode**: INCREMENTAL on `page_id,view_timestamp`
- **Format**: Parquet
- **Strategy**: FIRST_WRITE_WINS (keep earliest)
- **Delete Detection**: Enabled
- **Group**: hourly
- **Use Case**: Web analytics with delete detection

### 5. Inventory Stock Levels (Priority 40)
- **Pattern**: `inventory/stock_levels_*.csv`
- **Mode**: FULL load
- **Format**: CSV with semicolon delimiter
- **Schema Evolution**: Disabled (strict schema)
- **Group**: daily
- **Use Case**: Daily inventory snapshot with fixed schema

### 6. Finance Transactions (Priority 50)
- **Pattern**: `finance/transactions.json`
- **Mode**: INCREMENTAL on `transaction_id,posted_date`
- **Format**: JSON
- **Delete Detection**: Enabled
- **Group**: daily
- **Use Case**: Financial transactions with audit trail

### 7. Historical Legacy Data (Priority 100)
- **Pattern**: `historical/legacy_data.parquet`
- **Mode**: FULL load
- **Format**: Parquet
- **Load Once**: TRUE (one-time historical load)
- **Group**: historical
- **Use Case**: One-time migration of legacy data

### 8. Marketing Campaigns (Priority 25)
- **Pattern**: `marketing/campaigns_*.csv`
- **Mode**: INCREMENTAL on `campaign_id`
- **Format**: CSV with quoted fields and multiple null values
- **Strategy**: FIRST_WRITE_WINS
- **Group**: daily
- **Use Case**: Marketing campaign tracking

### 9. Application Logs (Priority 60)
- **Pattern**: `logs/application_logs_*.json`
- **Mode**: FULL load
- **Format**: JSON with strip_null_values
- **Group**: hourly
- **Use Case**: Application log aggregation

### 10. Product Catalog (Priority 35)
- **Pattern**: `products/catalog.parquet`
- **Mode**: INCREMENTAL on `product_id,effective_date`
- **Format**: Parquet
- **Delete Detection**: Enabled
- **Group**: daily
- **Use Case**: Product catalog with SCD Type 2 tracking

### 11. Reference Country Codes (Priority 5)
- **Pattern**: `reference/country_codes.csv`
- **Mode**: FULL load
- **Format**: CSV
- **Schema Evolution**: Disabled
- **Load Once**: TRUE
- **Group**: reference
- **Use Case**: Static reference data (highest priority)

### 12. IoT Sensor Data (Priority 45)
- **Pattern**: `streaming/sensor_data_*.parquet`
- **Mode**: INCREMENTAL on `sensor_id,reading_timestamp`
- **Format**: Parquet
- **Strategy**: FIRST_WRITE_WINS (keep first reading)
- **Group**: realtime
- **Use Case**: IoT sensor readings with deduplication

## Loading the Seed

To load this seed data into Snowflake:

```bash
# Load the seed
dbt seed --select initial_control_table

# Or load all seeds
dbt seed
```

## Customization

To customize for your environment:

1. Update `stage_name` to match your external stage name
2. Update `database_name` to match your target database
3. Adjust `stage_path` and `source_file_pattern` to match your ADLS structure
4. Modify `raw_schema` and `refined_schema` to match your schema names
5. Update `priority_order` to control execution sequence
6. Set `is_active` to FALSE for mappings you want to disable

## File Format Options

The seed demonstrates various `file_format_options` JSON configurations:

### CSV Options
```json
{
  "delimiter": "|",
  "quote": "'",
  "null_if": ["NA", "NULL"],
  "escape": "\\",
  "skip_header": 1,
  "field_optionally_enclosed_by": "\""
}
```

### JSON Options
```json
{
  "strip_outer_array": true,
  "strip_null_values": true
}
```

### Parquet Options
Parquet typically doesn't require options as schema is inferred from the file.

## Group Tags

The seed includes various group tags for selective execution:

- **daily**: Daily batch loads
- **hourly**: Hourly incremental loads
- **historical**: One-time historical loads
- **reference**: Static reference data
- **realtime**: Near-realtime streaming data

Execute specific groups:
```bash
dbt run-operation load_files --args '{group: "daily"}'
dbt run-operation load_files --args '{group: "hourly"}'
```

## Priority Order

Mappings are processed in ascending priority_order:

1. Priority 5: Reference data (country_codes)
2. Priority 10: Sales orders
3. Priority 15: Sales customers
4. Priority 20: Event clickstream
5. Priority 25: Marketing campaigns
6. Priority 30: Analytics pageviews
7. Priority 35: Product catalog
8. Priority 40: Inventory stock levels
9. Priority 45: IoT sensor data
10. Priority 50: Finance transactions
11. Priority 60: Application logs
12. Priority 100: Historical legacy data

## Requirements Validation

This seed satisfies task requirements:

- ✅ **2.1**: Includes all required control table columns
- ✅ **2.2**: Demonstrates FULL and INCREMENTAL load modes
- ✅ **2.3**: Includes examples with different priority_order values (5-100)
- ✅ **2.3**: Includes examples with file_format_options for CSV and JSON

## Notes

- All timestamps use format `YYYY-MM-DD HH:MM:SS` for compatibility
- `file_format_options` uses JSON format with escaped quotes
- Empty values in CSV represent NULL
- `mapping_id` is auto-generated by Snowflake and should not be included in seed
- `last_loaded_ts` and `etag_checksum` are initially NULL (populated by load process)
