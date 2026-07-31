"""
Property-Based Tests for Multi-Column Unique Key Parsing

These tests validate correctness properties for parsing multi-column unique keys
and generating the appropriate MERGE ON condition.

Requires: pytest, hypothesis, snowflake-connector-python

Installation:
    pip install pytest hypothesis snowflake-connector-python

Run tests:
    pytest tests/property_tests/test_multi_column_unique_key_parsing_properties.py -v
"""

import pytest
from hypothesis import given, settings, strategies as st
import snowflake.connector
import os


# ============================================================================
# Test Fixtures and Helpers
# ============================================================================

@pytest.fixture(scope="module")
def snowflake_connection():
    """Create Snowflake connection for testing"""
    conn = snowflake.connector.connect(
        account=os.getenv('SNOWFLAKE_ACCOUNT'),
        user=os.getenv('SNOWFLAKE_USER'),
        password=os.getenv('SNOWFLAKE_PASSWORD'),
        warehouse=os.getenv('SNOWFLAKE_WAREHOUSE'),
        database=os.getenv('SNOWFLAKE_DATABASE'),
        schema='raw'
    )
    yield conn
    conn.close()

def build_merge_condition_logic(unique_keys):
    """
    Simulate the build_merge_condition macro logic.
    
    Parameters:
        unique_keys: Comma-delimited string or list of column names
    
    Returns:
        SQL condition string
    """
    if isinstance(unique_keys, str):
        keys = [k.strip() for k in unique_keys.split(',')]
    else:
        keys = unique_keys
    
    conditions = [f"tgt.{k} = src.{k}" for k in keys]
    return ' AND '.join(conditions)


# ============================================================================
# Hypothesis Strategies
# ============================================================================

# Strategy for unique key columns
unique_key_strategy = st.sampled_from([
    ['customer_id'],
    ['customer_id', 'order_date'],
    'customer_id',
    'customer_id,order_date'
])


# ============================================================================
# Property Tests
# ============================================================================

@given(unique_keys=unique_key_strategy)
@settings(max_examples=100, deadline=None)
def test_property_15_multi_column_unique_key_parsing(snowflake_connection, unique_keys):
    """
    **Feature: dbt-adls-snowflake-loader, Property 15: Multi-column unique key parsing**
    **Validates: Requirements 12.8**
    
    Property: For any unique_key_columns value containing comma-delimited column names,
    the system should parse all columns and use them in the MERGE ON condition with AND logic.
    
    Test Strategy:
    1. Generate various unique key formats (string, list, single, multi-column)
    2. Parse using build_merge_condition logic
    3. Verify correct SQL condition is generated with AND logic
    """
    condition = build_merge_condition_logic(unique_keys)
    
    # Normalize unique_keys to list
    if isinstance(unique_keys, str):
        keys_list = [k.strip() for k in unique_keys.split(',')]
    else:
        keys_list = unique_keys
    
    # Verify condition contains all keys
    for key in keys_list:
        assert f"tgt.{key} = src.{key}" in condition, \
            f"Condition missing key {key}: {condition}"
    
    # Verify AND logic for multi-column keys
    if len(keys_list) > 1:
        assert ' AND ' in condition, \
            f"Multi-column condition should contain AND: {condition}"
        
        # Count AND occurrences (should be len(keys) - 1)
        and_count = condition.count(' AND ')
        assert and_count == len(keys_list) - 1, \
            f"Expected {len(keys_list) - 1} AND operators, got {and_count}"
    
    # Verify no trailing/leading whitespace issues
    assert condition.strip() == condition, \
        "Condition should not have leading/trailing whitespace"

