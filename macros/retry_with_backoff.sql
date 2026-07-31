{% macro retry_with_backoff(callable_macro, max_retries=3, initial_backoff_seconds=5) %}
  {% set current_attempt = 0 %}
  {% set succeeded = false %}
  {% set result = none %}
  {% set error_message = none %}

  {% for i in range(max_retries + 1) %}
    {% set current_attempt = i + 1 %}
    {% set backoff_seconds = initial_backoff_seconds * (2 ** i) %}

    {% if current_attempt > 1 %}
      {{ log("Retrying... Attempt " ~ current_attempt ~ " after " ~ backoff_seconds ~ " seconds.", info=true) }}
      {{ adapter.sleep(backoff_seconds) }}
    {% endif %}

    {% set try_result = dbt_utils.try_call_macro(callable_macro) %}

    {% if try_result.success %}
      {% set succeeded = true %}
      {% set result = try_result.result %}
      {{ log("Operation succeeded on attempt " ~ current_attempt, info=true) }}
      {{ break }}
    {% else %}
      {% set error_message = try_result.error %}
      {% set error_type = dbt_project.classify_error(error_message) %}

      {{ log("Operation failed on attempt " ~ current_attempt ~ " with error: " ~ error_message, info=true) }}
      {{ log("Error type classified as: " ~ error_type, info=true) }}

      {% if error_type == 'CONFIG' %}
        {{ exceptions.raise_compiler_error("CONFIG error: " ~ error_message) }}
      {% elif error_type == 'RUNTIME' and current_attempt <= max_retries %}
        {# Continue to next iteration for retry #}
        {{ log("Identified as RUNTIME error. Retrying...", info=true) }}
      {% else %}
        {# For VALIDATION, DATA, UNKNOWN, or RUNTIME after max_retries, log and break #}
        {{ log("Operation failed, no more retries or error type does not warrant retry.", info=true) }}
        {{ break }}
      {% endif %}
    {% endif %}
  {% endfor %}

  {% if not succeeded %}
    {{ log("Operation ultimately failed after " ~ max_retries ~ " retries.", info=true) }}
    {# For VALIDATION/DATA/UNKNOWN errors, or RUNTIME after retries, return failure info #}
    {{ return({'success': false, 'error': error_message, 'error_type': dbt_project.classify_error(error_message)}) }}
  {% else %}
    {{ return({'success': true, 'result': result}) }}
  {% endif %}

{% endmacro %}