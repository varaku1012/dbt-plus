-- ============================================================================
-- Macro: deduplicate_raw
-- ============================================================================
-- 
-- Handles duplicate keys within a RAW zone batch by applying collision handling strategy.
-- Returns a CTE with deduplicated records based on unique key columns.
--
-- Collision Handling Strategies:
-- - LAST_WRITE_WINS: Keep row with maximum _load_ts (most recent)
-- - FIRST_WRITE_WINS: Keep row with minimum _load_ts (earliest)
--
-- Parameters:
--   - raw_table: Full name of RAW table (database.schema.table)
--   - unique_key_columns: Comma-delimited list of column names (e.g., 'customer_id,order_date')
--   - strategy: 'LAST_WRITE_WINS' or 'FIRST_WRITE_WINS'
--   - run_id: Run identifier to filter current batch
--
-- Returns:
--   - SQL string containing CTE with deduplicated records
--
-- Requirements: 3.8, 12.5
--
-- Property: Property 11 - Collision handling strategy
-- For any RAW batch containing duplicate values for unique_key_columns,
-- if collision_handling_strategy is LAST_WRITE_WINS, the system should keep
-- the row with maximum _load_ts; if FIRST_WRITE_WINS, keep the row with
-- minimum _load_ts.
--
-- Usage:
--   {% set deduped_cte = deduplicate_raw(
--       raw_table='analytics.raw.sales.raw_orders',
--       unique_key_columns='customer_id,order_date',
--       strategy='LAST_WRITE_WINS',
--       run_id='pipeline_prod_20250121_143022'
--   ) %}
-- ============================================================================

{% macro deduplicate_raw(raw_table, unique_key_columns, strategy, run_id) %}

  {# Validate required parameters #}
  {% if not raw_table %}
    {{ exceptions.raise_compiler_error("deduplicate_raw: raw_table is required") }}
  {% endif %}
  {% if not unique_key_columns %}
    {{ exceptions.raise_compiler_error("deduplicate_raw: unique_key_columns is required") }}
  {% endif %}
  {% if not strategy %}
    {{ exceptions.raise_compiler_error("deduplicate_raw: strategy is required") }}
  {% endif %}
  {% if not run_id %}
    {{ exceptions.raise_compiler_error("deduplicate_raw: run_id is required") }}
  {% endif %}

  {# Parse unique key columns (comma-delimited) and quote them #}
  {% set keys = unique_key_columns.split(',') %}
  {% set key_list = [] %}
  {% for key in keys %}
    {% do key_list.append('"' ~ key.strip() ~ '"') %}
  {% endfor %}

  {# Determine sort order based on strategy #}
  {% if strategy == 'LAST_WRITE_WINS' %}
    {% set rank_order = '"_load_ts" DESC' %}
  {% elif strategy == 'FIRST_WRITE_WINS' %}
    {% set rank_order = '"_load_ts" ASC' %}
  {% else %}
    {{ exceptions.raise_compiler_error("deduplicate_raw: Invalid strategy '" ~ strategy ~ "'. Must be 'LAST_WRITE_WINS' or 'FIRST_WRITE_WINS'") }}
  {% endif %}

  {# Build CTE with ROW_NUMBER() window function #}
  {# Note: EXCLUDE syntax requires Snowflake 6.0+. For older versions, use explicit column list #}
  {% set deduped_cte %}
    (
      WITH ranked AS (
        SELECT 
          *,
          ROW_NUMBER() OVER (
            PARTITION BY {{ key_list | join(', ') }}
            ORDER BY {{ rank_order }}
          ) AS rn
        FROM {{ raw_table }}
        WHERE "_dbt_run_id" = '{{ run_id }}'
      )
      SELECT * EXCLUDE (rn)
      FROM ranked
      WHERE rn = 1
    )
  {% endset %}

  {{ return(deduped_cte) }}

{# Alternative for Snowflake < 6.0 (if EXCLUDE not supported):
  SELECT 
    column1, column2, ..., columnN  -- explicit list excluding rn
  FROM ranked
  WHERE rn = 1
#}

{% endmacro %}
