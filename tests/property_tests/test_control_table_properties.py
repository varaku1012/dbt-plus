"""
Property-Based Tests for Control Table

These tests validate correctness properties using property-based testing.
Requires: pytest, hypothesis, snowflake-connector-python

Installation:
    pip install pytest hypothesis snowflake-connector-python

Run tests:
    pytest tests/property_tests/test_control_table_properties.py -v

**Feature: dbt-adls-snowflake-loader, Property 4: Control table composite uniqueness**
**Validates: Requirements 2.7**
"""

import pytest
from hypothesis import given, settings, strategies as st
from hypothesis import assume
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
        schema='config'
    )
    yield conn
    conn.close()


def insert_mapping(conn, mapping):
    """Insert a mapping into control table"""
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO config.file_load_control (
                stage_name,
                stage_path,
                source_file_pattern,
                target_table_name,
                raw_schema,
                refined_schema,
                file_format,
                load_mode
            ) VALUES (
                %(stage_name)s,
                %(stage_path)s,
                %(source_file_pattern)s,
                %(target_table_name)s,
                %(raw_schema)s,
                %(refined_schema)s,
                %(file_format)s,
                %(load_mode)s
            )
        """, mapping)
        conn.commit()
        return True
    except snowflake.connector.errors.IntegrityError as e:
        conn.rollback()
        if "unique constraint" in str(e).lower():
            return False
        raise
    finally:
        cursor.close()


def cleanup_test_mappings(conn):
    """Remove test mappings from control table"""
    cursor = conn.cursor()
    cursor.execute("""
        DELETE FROM config.file_load_control 
        WHERE stage_name LIKE 'test_%'
    """)
    conn.commit()
    cursor.close()


# ============================================================================
# Hypothesis Strategies
# ============================================================================

# Strategy for generating valid mapping configurations
mapping_strategy = st.fixed_dictionaries({
    'stage_name': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_'),
        min_size=5,
        max_size=20
    ).map(lambda s: f'test_{s}'),
    'stage_path': st.one_of(
        st.none(),
        st.text(
            alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='/_'),
            min_size=1,
            max_size=50
        )
    ),
    'source_file_pattern': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_*.'),
        min_size=5,
        max_size=50
    ),
    'target_table_name': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_'),
        min_size=3,
        max_size=20
    ),
    'raw_schema': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_'),
        min_size=3,
        max_size=20
    ),
    'refined_schema': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_'),
        min_size=3,
        max_size=20
    ),
    'file_format': st.sampled_from(['CSV', 'JSON', 'PARQUET']),
    'load_mode': st.sampled_from(['FULL', 'INCREMENTAL'])
})


# ============================================================================
# Property Tests
# ============================================================================

@given(mapping=mapping_strategy)
@settings(max_examples=100, deadline=None)
def test_property_4_composite_uniqueness(snowflake_connection, mapping):
    """
    **Feature: dbt-adls-snowflake-loader, Property 4: Control table composite uniqueness**
    **Validates: Requirements 2.7**
    
    Property: For any two mappings, if they have identical 
    (stage_name, stage_path, source_file_pattern, target_table_name, raw_schema, refined_schema),
    the system should reject the second mapping as a duplicate.
    
    Test Strategy:
    1. Generate a random mapping
    2. Insert it into the control table (should succeed)
    3. Attempt to insert the same mapping again (should fail with unique constraint violation)
    4. Verify only one row exists with those composite key values
    """
    cleanup_test_mappings(snowflake_connection)
    
    # First insert should succeed
    first_insert = insert_mapping(snowflake_connection, mapping)
    assert first_insert, "First insert of mapping should succeed"
    
    # Second insert with same composite key should fail
    second_insert = insert_mapping(snowflake_connection, mapping)
    assert not second_insert, "Second insert of duplicate mapping should fail due to unique constraint"
    
    # Verify only one row exists
    cursor = snowflake_connection.cursor()
    cursor.execute("""
        SELECT COUNT(*) as cnt
        FROM config.file_load_control
        WHERE stage_name = %(stage_name)s
          AND COALESCE(stage_path, '') = COALESCE(%(stage_path)s, '')
          AND source_file_pattern = %(source_file_pattern)s
          AND target_table_name = %(target_table_name)s
          AND raw_schema = %(raw_schema)s
          AND refined_schema = %(refined_schema)s
    """, mapping)
    
    result = cursor.fetchone()
    cursor.close()
    
    assert result[0] == 1, f"Expected exactly 1 row, found {result[0]}"
    
    # Cleanup
    cleanup_test_mappings(snowflake_connection)


@given(
    mapping1=mapping_strategy,
    mapping2=mapping_strategy
)
@settings(max_examples=100, deadline=None)
def test_property_4_multi_target_fanout_allowed(snowflake_connection, mapping1, mapping2):
    """
    **Feature: dbt-adls-snowflake-loader, Property 4: Control table composite uniqueness**
    **Validates: Requirements 2.7**
    
    Property: The composite unique constraint should allow multi-target fan-out
    (same source to different targets).
    
    Test Strategy:
    1. Generate two mappings with same source but different target
    2. Both inserts should succeed (no unique constraint violation)
    3. Verify both rows exist
    """
    cleanup_test_mappings(snowflake_connection)
    
    # Ensure mappings have same source but different target
    mapping2['stage_name'] = mapping1['stage_name']
    mapping2['stage_path'] = mapping1['stage_path']
    mapping2['source_file_pattern'] = mapping1['source_file_pattern']
    
    # Make target different (at least one of: table name, raw schema, or refined schema)
    assume(
        mapping1['target_table_name'] != mapping2['target_table_name'] or
        mapping1['raw_schema'] != mapping2['raw_schema'] or
        mapping1['refined_schema'] != mapping2['refined_schema']
    )
    
    # Both inserts should succeed
    first_insert = insert_mapping(snowflake_connection, mapping1)
    assert first_insert, "First mapping insert should succeed"
    
    second_insert = insert_mapping(snowflake_connection, mapping2)
    assert second_insert, "Second mapping with different target should succeed (fan-out allowed)"
    
    # Verify both rows exist
    cursor = snowflake_connection.cursor()
    cursor.execute("""
        SELECT COUNT(*) as cnt
        FROM config.file_load_control
        WHERE stage_name = %(stage_name)s
          AND COALESCE(stage_path, '') = COALESCE(%(stage_path)s, '')
          AND source_file_pattern = %(source_file_pattern)s
    """, mapping1)
    
    result = cursor.fetchone()
    cursor.close()
    
    assert result[0] == 2, f"Expected 2 rows for fan-out, found {result[0]}"
    
    # Cleanup
    cleanup_test_mappings(snowflake_connection)


# ============================================================================
# Notes
# ============================================================================
"""
Property Test Implementation Notes:

1. Test Environment:
   - Requires access to Snowflake test database
   - Uses test_ prefix for stage names to isolate test data
   - Cleans up test data after each test

2. Hypothesis Configuration:
   - max_examples=100: Run 100 random test cases per property
   - deadline=None: Disable timeout for Snowflake operations
   - Strategies generate valid Snowflake identifiers

3. Composite Key Testing:
   - Tests both duplicate rejection and fan-out allowance
   - Verifies constraint at database level (not just application logic)
   - Uses COALESCE for nullable stage_path comparison

4. Limitations:
   - Requires Snowflake connection (not pure unit test)
   - Slower than unit tests due to database operations
   - Requires test database with control table created

5. Future Enhancements:
   - Add property tests for CHECK constraints
   - Add property tests for default values
   - Add property tests for index performance
"""


# ============================================================================
# Audit Log Property Tests
# ============================================================================

from datetime import datetime

def insert_audit_entry(conn, entry):
    """Insert an audit entry into audit log"""
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO config.dbt_audit_log (
                run_id,
                mapping_id,
                source_file_pattern,
                file_path,
                etag_checksum,
                target_table_name,
                zone,
                load_mode,
                execution_start_ts,
                status
            ) VALUES (
                %(run_id)s,
                %(mapping_id)s,
                %(source_file_pattern)s,
                %(file_path)s,
                %(etag_checksum)s,
                %(target_table_name)s,
                %(zone)s,
                %(load_mode)s,
                %(execution_start_ts)s,
                %(status)s
            )
        """, entry)
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        raise
    finally:
        cursor.close()


def cleanup_test_audit_entries(conn):
    """Remove test audit entries"""
    cursor = conn.cursor()
    cursor.execute("""
        DELETE FROM config.dbt_audit_log 
        WHERE run_id LIKE 'test_%'
    """)
    conn.commit()
    cursor.close()


# Strategy for generating audit entries
audit_entry_strategy = st.fixed_dictionaries({
    'run_id': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_'),
        min_size=10,
        max_size=30
    ).map(lambda s: f'test_{s}'),
    'mapping_id': st.integers(min_value=1, max_value=1000),
    'source_file_pattern': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_*.'),
        min_size=5,
        max_size=50
    ),
    'file_path': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_/.'),
        min_size=5,
        max_size=100
    ),
    'etag_checksum': st.text(
        alphabet='0123456789abcdef',
        min_size=32,
        max_size=64
    ),
    'target_table_name': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_'),
        min_size=3,
        max_size=20
    ),
    'zone': st.sampled_from(['RAW', 'REFINED']),
    'load_mode': st.sampled_from(['FULL', 'INCREMENTAL']),
    'execution_start_ts': st.datetimes(
        min_value=datetime(2025, 1, 1),
        max_value=datetime(2025, 12, 31)
    ),
    'status': st.sampled_from(['SUCCESS', 'FAILED', 'SKIPPED'])
})


@given(entry=audit_entry_strategy)
@settings(max_examples=100, deadline=None)
def test_property_18_audit_log_field_completeness(snowflake_connection, entry):
    """
    **Feature: dbt-adls-snowflake-loader, Property 18: Audit log field completeness**
    **Validates: Requirements 6.1, 6.2**
    
    Property: For any load operation (SUCCESS, FAILED, or SKIPPED), the audit log entry
    should contain run_id, mapping_id, file_path, etag_checksum, load_mode, 
    execution_start_ts, and status.
    
    Test Strategy:
    1. Generate a random audit entry with all required fields
    2. Insert it into the audit log
    3. Query back and verify all required fields are present and non-null
    """
    cleanup_test_audit_entries(snowflake_connection)
    
    # Insert audit entry
    insert_audit_entry(snowflake_connection, entry)
    
    # Query back and verify fields
    cursor = snowflake_connection.cursor()
    cursor.execute("""
        SELECT 
            run_id,
            mapping_id,
            source_file_pattern,
            file_path,
            etag_checksum,
            target_table_name,
            zone,
            load_mode,
            execution_start_ts,
            status
        FROM config.dbt_audit_log
        WHERE run_id = %(run_id)s
          AND file_path = %(file_path)s
    """, entry)
    
    result = cursor.fetchone()
    cursor.close()
    
    assert result is not None, "Audit entry not found after insert"
    
    # Verify all required fields are present
    assert result[0] == entry['run_id'], "run_id mismatch"
    assert result[1] == entry['mapping_id'], "mapping_id mismatch"
    assert result[2] == entry['source_file_pattern'], "source_file_pattern mismatch"
    assert result[3] == entry['file_path'], "file_path mismatch"
    assert result[4] == entry['etag_checksum'], "etag_checksum mismatch"
    assert result[5] == entry['target_table_name'], "target_table_name mismatch"
    assert result[6] == entry['zone'], "zone mismatch"
    assert result[7] == entry['load_mode'], "load_mode mismatch"
    assert result[8] is not None, "execution_start_ts is null"
    assert result[9] == entry['status'], "status mismatch"
    
    # Cleanup
    cleanup_test_audit_entries(snowflake_connection)
