{% macro redact_pii(error_message) %}
  {% set redacted_message = error_message %}

  {# Define PII patterns - simplified for Jinja #}
  {# Email addresses: very basic, might miss some complex cases #}
  {% if modules.re is defined %}
    {% set email_pattern = r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}' %}
    {% if modules.re.search(email_pattern, redacted_message) %}
      {% set redacted_message = modules.re.sub(email_pattern, '[REDACTED_EMAIL]', redacted_message) %}
    {% endif %}

    {# Social Security Numbers (SSN): XXX-XX-XXXX format #}
    {% set ssn_pattern = r'\b\d{3}-\d{2}-\d{4}\b' %}
    {% if modules.re.search(ssn_pattern, redacted_message) %}
      {% set redacted_message = modules.re.sub(ssn_pattern, '[REDACTED_SSN]', redacted_message) %}
    {% endif %}

    {# Credit Card Numbers: basic 16-digit pattern, very simple #}
    {% set credit_card_pattern = r'\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b' %}
    {% if modules.re.search(credit_card_pattern, redacted_message) %}
      {% set redacted_message = modules.re.sub(credit_card_pattern, '[REDACTED_CREDIT_CARD]', redacted_message) %}
    {% endif %}
  {% else %}
    {# Fallback if modules.re is not available - simple string replacement for common terms #}
    {# This is a very basic fallback and will not catch patterns effectively #}
    {% if 'email' in redacted_message | lower %}
      {% set redacted_message = redacted_message | replace('email', '[REDACTED_EMAIL]') | replace('Email', '[REDACTED_EMAIL]') %}
    {% endif %}
    {% if 'ssn' in redacted_message | lower %}
      {% set redacted_message = redacted_message | replace('ssn', '[REDACTED_SSN]') | replace('SSN', '[REDACTED_SSN]') %}
    {% endif %}
    {% if 'credit card' in redacted_message | lower %}
      {% set redacted_message = redacted_message | replace('credit card', '[REDACTED_CREDIT_CARD]') | replace('Credit Card', '[REDACTED_CREDIT_CARD]') %}
    {% endif %}
    {{ log("Warning: modules.re is not available. PII redaction is limited to basic string replacement.", info=true) }}
  {% endif %}

  {{ return(redacted_message) }}
{% endmacro %}