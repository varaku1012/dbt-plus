# Control Table Seed Usage Guide

## Quick Start

### 1. Load the Seed Data

```bash
# Load the initial control table seed
dbt seed --select initial_control_table

# Verify the load
dbt seed --select initial_control_table --show
```

### 2. Verify in Snowflake

```sql
-- Check loaded mappings
SELECT 
  mapping_id,
  source_file_pattern,
  target_table_name,
  load_mode,
  file_format,
  priority_order,
  group_tags,
  is_active
FROM config.file_load_control
ORDER BY priority_order, mapping_id;

-- Count by load mode
SELECT 
  load_mode,
  COUNT(*) as mapping_count
FROM config.file_load_control
GROUP BY load_mode;

-- Count by file format
SELECT 
  file_format,
  COUNT(*) as mapping_count
FROM config.file_load_control
GROUP BY file_format;

-- Count by group tag
SELECT 
  group_tags,
  COUNT(*) as mapping_count
FROM config.file_load_control
GROUP BY group_tags
ORDER BY mapping_count DESC;
```

## Customization Before Loading

### Update for Your Environment

Before loading the seed, customize these values in `initial_control_table.csv`:

1. **stage_name**: Replace `config.adls_stage` with your actual stage name
2. **database_name**: Replace `analytics` with your target database
3. **stage_path**: Update paths to match your ADLS directory structure
4. **source_file_pattern**: Update patterns to match your actual file names

### Example Customization

```csv
# Before (default)
config.adls_stage,sales/,orders_*.csv,analytics,sales,sales,orders,...

# After (customized)
my_company.prod_stage,data/sales/,daily_orders_*.csv,prod_dwh,sales,sales,orders,...
```

## Testing the Seed

### 1. Dry Run Test

After loading the seed, test with dry-run mode:

```bash
dbt run-operation load_files --args '{dry_run: true}'
```

This will validate:
- External stage connectivity
- Control table schema
- Mapping configurations
- File patterns (without loading data)

### 2. Test Specific Group

```bash
# Test reference data (highest priority)
dbt run-operation load_files --args '{group: "reference", dry_run: true}'

# Test daily loads
dbt run-operation load_files --args '{group: "daily", dry_run: true}'

# Test hourly loads
dbt run-operation load_files --args '{group: "hourly", dry_run: true}'
```

### 3. Validate Constraints

```bash
# Run dbt tests on control table
dbt test --select config.file_load_control
```

## Seed Data Summary

The seed includes **12 sample mappings**:

### By Load Mode
- **FULL**: 5 mappings (orders, stock_levels, legacy_data, application_logs, country_codes)
- **INCREMENTAL**: 7 mappings (customers, clickstream, pageviews, transactions, campaigns, catalog, sensor_data)

### By File Format
- **CSV**: 5 mappings (orders, customers, stock_levels, campaigns, country_codes)
- **JSON**: 3 mappings (clickstream, transactions, application_logs)
- **PARQUET**: 4 mappings (pageviews, legacy_data, catalog, sensor_data)

### By Priority
- **Priority 5**: Reference data (country_codes)
- **Priority 10-60**: Regular loads
- **Priority 100**: Historical one-time loads

### By Group Tag
- **daily**: 7 mappings
- **hourly**: 3 mappings
- **historical**: 1 mapping
- **reference**: 1 mapping
- **realtime**: 1 mapping

### Special Features Demonstrated

1. **File Format Options**:
   - Custom CSV delimiters (pipe, semicolon)
   - Custom quote characters
   - Multiple null value handling
   - JSON strip options

2. **Collision Strategies**:
   - LAST_WRITE_WINS: 8 mappings (default)
   - FIRST_WRITE_WINS: 4 mappings

3. **Schema Evolution**:
   - Enabled: 10 mappings
   - Disabled: 2 mappings (strict schema)

4. **Delete Detection**:
   - Enabled: 3 INCREMENTAL mappings
   - Disabled: 4 INCREMENTAL mappings

5. **Load Once**:
   - Enabled: 2 mappings (historical, reference)
   - Disabled: 10 mappings

## Modifying the Seed

### Add New Mapping

1. Open `seeds/initial_control_table.csv`
2. Add a new row with all required columns
3. Reload the seed:

```bash
dbt seed --select initial_control_table --full-refresh
```

### Update Existing Mapping

1. Modify the CSV file
2. Reload with full refresh:

```bash
dbt seed --select initial_control_table --full-refresh
```

**Note**: Full refresh will truncate and reload all seed data. Any manual changes in Snowflake will be lost.

### Disable a Mapping

Set `is_active` to `FALSE` in the CSV:

```csv
config.adls_stage,sales/,orders_*.csv,...,FALSE,...
```

Then reload the seed.

## Production Considerations

### Don't Use Seeds in Production

Seeds are best for:
- Development and testing
- Initial setup
- Reference data

For production control table management:
- Use SQL INSERT/UPDATE statements
- Create stored procedures for common operations
- Implement change tracking/audit trail
- Use version control for control table changes

### Migration from Seed to Production

1. Load seed in development:
   ```bash
   dbt seed --select initial_control_table
   ```

2. Export working mappings:
   ```sql
   SELECT * FROM config.file_load_control
   WHERE is_active = TRUE;
   ```

3. Create INSERT statements for production:
   ```sql
   INSERT INTO config.file_load_control (...)
   VALUES (...);
   ```

4. Apply to production with proper change management

## Troubleshooting

### Seed Load Fails

**Error**: Column type mismatch
- **Solution**: Check `dbt_project.yml` column_types match CSV data

**Error**: Constraint violation
- **Solution**: Verify CHECK constraints (load_mode, file_format values)

**Error**: Duplicate key
- **Solution**: Check composite unique constraint on (stage_name, stage_path, source_file_pattern, target_table_name, raw_schema, refined_schema)

### Validation Errors

**Error**: INCREMENTAL without unique_key_columns
- **Solution**: Add unique_key_columns for all INCREMENTAL mappings

**Error**: Invalid file_format_options JSON
- **Solution**: Ensure proper JSON escaping in CSV (use double quotes: `""`)

### Stage Connectivity Issues

**Error**: Stage not found
- **Solution**: Update stage_name to match your actual external stage

**Error**: Permission denied
- **Solution**: Verify dbt_role has READ access to stage

## Next Steps

After loading the seed:

1. ✅ Verify mappings in Snowflake
2. ✅ Run dry-run validation
3. ✅ Test with small file subset
4. ✅ Monitor audit log for results
5. ✅ Adjust priorities and configurations
6. ✅ Add production mappings

## Related Documentation

- [Control Table Schema](../setup/06_create_control_table.sql)
- [Seed README](README.md)
- [Design Document](../.kiro/specs/dbt-adls-snowflake-loader/design.md)
- [Requirements](../.kiro/specs/dbt-adls-snowflake-loader/requirements.md)
