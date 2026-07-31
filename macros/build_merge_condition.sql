-- ============================================================================
-- Macro: build_merge_condition
-- ============================================================================
-- 
-- Generates a MERGE ON condition for INCREMENTAL loads based on unique key columns.
-- Parses comma-delimited unique_key_columns and builds AND logic for all columns.
--
-- Parameters:
--   - unique_key_columns: Comma-delimited list of column names (e.g., 'customer_id,order_date')
--   - source_alias: Alias for source table in MERGE (default: 'src')
--   - target_alias: Alias for target table in MERGE (default: 'tgt')
--
-- Returns:
--   - SQL string with MERGE ON condition (e.g., 'tgt.customer_id = src.customer_id AND tgt.order_date = src.order_date')
--
-- Requirements: 12.8
--
-- Property: Property 15 - Multi-column unique key parsing
-- For any unique_key_columns value containing comma-delimited column names,
-- the system should parse all columns and use them in the MERGE ON condition
-- with AND logic.
--
-- Usage:
--   {% set merge_condition = build_merge_condition(
--       unique_key_columns='customer_id,order_date',
--       source_alias='src',
--       target_alias='tgt'
--   ) %}
--   -- Returns: tgt.customer_id = src.customer_id AND tgt.order_date = src.order_date
-- ============================================================================

{% macro build_merge_condition(unique_key_columns, source_alias='src', target_alias='tgt') %}

  {# Validate required parameters #}
  {% if not unique_key_columns %}
    {{ exceptions.raise_compiler_error("build_merge_condition: unique_key_columns is required") }}
  {% endif %}

  {# Parse unique key columns (comma-delimited) #}
  {% set keys = unique_key_columns.split(',') %}
  {% set key_list = [] %}
  {% for key in keys %}
    {% do key_list.append(key.strip()) %}
  {% endfor %}

  {# Build AND condition for all keys with proper quoting #}
  {% set conditions = [] %}
  {% for key in key_list %}
    {% do conditions.append(target_alias ~ '."' ~ key ~ '" = ' ~ source_alias ~ '."' ~ key ~ '"') %}
  {% endfor %}

  {% set merge_condition = conditions | join(' AND ') %}

  {{ return(merge_condition) }}

{% endmacro %}
