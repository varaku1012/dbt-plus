"""
Property-Based Tests for Error Classification

These tests validate the logic of the classify_error macro, ensuring that various
error messages are correctly categorized into CONFIG, VALIDATION, RUNTIME, DATA, or UNKNOWN.

Requires: pytest, hypothesis

Installation:
    pip install pytest hypothesis

Run tests:
    pytest tests/property_tests/test_error_classification_properties.py -v
"""

import pytest
from hypothesis import given, settings, strategies as st

# Python implementation mimicking the classify_error dbt macro logic
def python_classify_error(error_message):
    error_type = 'UNKNOWN'
    lower_error_message = error_message.lower()

    # CONFIG Errors
    if 'credentials' in lower_error_message or \
       'storage integration' in lower_error_message or \
       'external stage' in lower_error_message or \
       ('permission' in lower_error_message and 'grant' in lower_error_message) or \
       'control table schema' in lower_error_message:
        error_type = 'CONFIG'
    # VALIDATION Errors
    elif 'invalid load_mode' in lower_error_message or \
         'invalid file_format' in lower_error_message or \
         ('unique_key_columns' in lower_error_message and 'incremental' in lower_error_message) or \
         'duplicate mapping' in lower_error_message or \
         'empty source_file_pattern' in lower_error_message or \
         'empty target_table_name' in lower_error_message:
        error_type = 'VALIDATION'
    # RUNTIME Errors
    elif 'network timeout' in lower_error_message or \
         ('warehouse' in lower_error_message and 'provisioning' in lower_error_message) or \
         'transient' in lower_error_message or \
         'temporary permission' in lower_error_message or \
         'stage listing failed' in lower_error_message:
        error_type = 'RUNTIME'
    # DATA Errors
    elif 'schema mismatch' in lower_error_message or \
         'incompatible types' in lower_error_message or \
         ('malformed' in lower_error_message and ('csv' in lower_error_message or 'json' in lower_error_message or 'parquet' in lower_error_message)) or \
         'constraint violation' in lower_error_message or \
         'data type conversion' in lower_error_message:
        error_type = 'DATA'
    
    return error_type

# =============================================================================
# Hypothesis Strategies
# ============================================================================

# Strategy for generating various error messages with expected classifications
@st.composite
def error_message_strategy(draw):
    error_types = ["CONFIG", "VALIDATION", "RUNTIME", "DATA", "UNKNOWN"]
    chosen_type = draw(st.sampled_from(error_types))
    
    if chosen_type == "CONFIG":
        keyword = draw(st.sampled_from([
            "credentials error", "storage integration failed", "external stage not found",
            "permission denied grant", "invalid control table schema"
        ]))
        message = f"ERROR: A {keyword} occurred."
    elif chosen_type == "VALIDATION":
        keyword = draw(st.sampled_from([
            "invalid load_mode 'APPEND'", "invalid file_format 'XML'",
            "incremental load missing unique_key_columns", "duplicate mapping detected",
            "empty source_file_pattern", "empty target_table_name"
        ]))
        message = f"Validation failed: {keyword}."
    elif chosen_type == "RUNTIME":
        keyword = draw(st.sampled_from([
            "network timeout connecting to ADLS", "Snowflake warehouse provisioning delay",
            "transient stage listing failure", "temporary permission issue",
            "stage listing failed with general error"
        ]))
        message = f"Operation interrupted: {keyword}."
    elif chosen_type == "DATA":
        keyword = draw(st.sampled_from([
            "schema mismatch detected", "incompatible types found",
            "malformed CSV file", "malformed JSON data", "malformed Parquet record",
            "constraint violation on primary key", "data type conversion error"
        ]))
        message = f"Data processing error: {keyword}."
    else: # UNKNOWN
        message = draw(st.text(min_size=10, max_size=100).filter(
            lambda s: not any(k in s.lower() for k in [
                "credentials", "storage integration", "external stage", "permission denied grant", "control table schema",
                "invalid load_mode", "invalid file_format", "unique_key_columns", "duplicate mapping", "empty source_file_pattern", "empty target_table_name",
                "network timeout", "warehouse provisioning", "transient", "temporary permission", "stage listing failed",
                "schema mismatch", "incompatible types", "malformed", "constraint violation", "data type conversion"
            ])
        ))
        if not message: # Fallback for very restrictive filters
            message = "Some other unrecognized error message."
        chosen_type = "UNKNOWN" # Ensure consistent return for filtered messages

    return {'message': message, 'expected_type': chosen_type}

# =============================================================================
# Property Tests
# ============================================================================

@given(error_info=error_message_strategy())
@settings(max_examples=200, deadline=None)
def test_property_19_error_classification(error_info):
    """
    **Feature: dbt-adls-snowflake-loader, Property 19: Error classification**
    **Validates: Requirements 16.1**
    
    Property: For any error that occurs, the system should correctly classify it as
    CONFIG, VALIDATION, RUNTIME, DATA, or UNKNOWN based on the error message content.
    
    Test Strategy:
    1. Generate diverse error messages designed to fit specific categories (CONFIG, etc.)
    2. Pass the generated message to the Python-simulated classify_error function
    3. Assert that the returned classification matches the expected category
    """
    error_message = error_info['message']
    expected_type = error_info['expected_type']
    
    actual_type = python_classify_error(error_message)
    
    assert actual_type == expected_type, \
        f"Message: '{error_message}' was classified as '{actual_type}', but expected '{expected_type}'."

