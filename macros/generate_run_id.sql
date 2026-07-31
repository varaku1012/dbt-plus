{% macro generate_run_id() %}
  {# dbt's invocation_id is a unique ID generated for each dbt invocation #}
  {% set run_id = invocation_id %}

  {# If for some reason invocation_id is not available or desired, a timestamp-based ID can be used #}
  {# For example: #}
  {#
  {% if run_id is none %}
    {% set run_id = "manual_" ~ modules.datetime.datetime.now().strftime("%Y%m%d%H%M%S") %}
  {% endif %}
  #}

  {{ return(run_id) }}
{% endmacro %}
