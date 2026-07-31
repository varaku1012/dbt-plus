{% macro get_active_mappings(group_tags=none) %}
  
  {% set control_table_relation = adapter.get_relation(database=var('config_database'), schema=var('config_schema'), identifier='file_load_control') %}
  
  {% if control_table_relation is none %}
    {{ exceptions.raise_compiler_error("Control table (config.file_load_control) not found. Please ensure it is created.") }}
  {% endif %}

  {% set query %}
    SELECT
      mapping_id,
      stage_name,
      stage_path,
      source_file_pattern,
      database_name,
      raw_schema,
      refined_schema,
      target_table_name,
      file_format,
      file_format_options,
      load_mode,
      unique_key_columns,
      collision_handling_strategy,
      allow_schema_evolution,
      enable_delete_detection,
      load_once,
      last_loaded_ts,
      etag_checksum,
      force_reload,
      is_active,
      priority_order,
      dependency_tags,
      group_tags
    FROM {{ control_table_relation }}
    WHERE is_active = TRUE
    {% if group_tags is not none %}
      AND {{ dbt_utils.split_string_to_array(group_tags, ',') }} && {{ control_table_relation }}.group_tags -- Assuming group_tags is an array column in Snowflake
    {% endif %}
    ORDER BY priority_order ASC, mapping_id ASC
  {% endset %}

  {% set results = run_query(query) %}
  
  {% set mappings = [] %}
  {% for row in results %}
    {% do mappings.append(row.as_dict()) %}
  {% endfor %}

  {{ return(mappings) }}

{% endmacro %}
