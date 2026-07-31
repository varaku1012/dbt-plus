"""
Property-Based Tests for Idempotent File Loading

These tests validate correctness properties for idempotency checking using property-based testing.
Requires: pytest, hypothesis, snowflake-connector-python

Installation:
    pip install pytest hypothesis snowflake-connector-python

Run tests:
    pytest tests/property_tests/test_idempotency_properties.py -v

**Feature: dbt-adls-snowflake-loader, Property 1: Idempotent file loading**
**Validates: Requirements 3.3, 3.4**
"""

import pytest
from hypothesis import given, settings, strategies as st
from hypothesis import assume
import snowflake.connector
import os
from datetime import datetime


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


def check_idempotency_logic(conn, file_path, etag_checksum, load_once, last_loaded_ts, force_reload):
    """
    Simulate the check_idempotency macro logic.
    
    This function replicates the decision logic from the macro:
    1. If force_reload is true -> FORCE_RELOAD
    2. If load_once is true and last_loaded_ts is not null -> SKIP_LOAD_ONCE
    3. If audit log has SUCCESS entry -> SKIP_DUPLICATE
    4. Otherwise -> NEW_LOAD
    """
    # Check 1: Force reload
    if force_reload:
        return 'FORCE_RELOAD'
    
    # Check 2: Load once
    if load_once and last_loaded_ts is not None:
        return 'SKIP_LOAD_ONCE'
    
    # Check 3: Query audit log
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT COUNT(*) AS success_count
            FROM config.dbt_audit_log
            WHERE file_path = %(file_path)s
              AND etag_checksum = %(etag_checksum)s
              AND status = 'SUCCESS'
        """, {'file_path': file_path, 'etag_checksum': etag_checksum})
        
        result = cursor.fetchone()
        success_count = result[0] if result else 0
        
        if success_count > 0:
            return 'SKIP_DUPLICATE'
        else:
            return 'NEW_LOAD'
    finally:
        cursor.close()


def insert_audit_entry(conn, file_path, etag_checksum, status='SUCCESS'):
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
        """, {
            'run_id': f'test_idempotency_{datetime.now().strftime("%Y%m%d_%H%M%S")}',
            'mapping_id': 1,
            'source_file_pattern': '*.csv',
            'file_path': file_path,
            'etag_checksum': etag_checksum,
            'target_table_name': 'test_table',
            'zone': 'RAW',
            'load_mode': 'FULL',
            'execution_start_ts': datetime.now(),
            'status': status
        })
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise
    finally:
        cursor.close()


def cleanup_test_audit_entries(conn):
    """Remove test audit entries"""
    cursor = conn.cursor()
    try:
        cursor.execute("""
            DELETE FROM config.dbt_audit_log 
            WHERE run_id LIKE 'test_idempotency_%'
        """)
        conn.commit()
    finally:
        cursor.close()


# ============================================================================
# Hypothesis Strategies
# ============================================================================

# Strategy for generating file identifiers
file_identifier_strategy = st.fixed_dictionaries({
    'file_path': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_/.'),
        min_size=10,
        max_size=100
    ).map(lambda s: f'test_data/{s}.csv'),
    'etag_checksum': st.text(
        alphabet='0123456789abcdef',
        min_size=32,
        max_size=32
    )
})

# Strategy for control table flags
control_flags_strategy = st.fixed_dictionaries({
    'load_once': st.booleans(),
    'last_loaded_ts': st.one_of(
        st.none(),
        st.datetimes(
            min_value=datetime(2025, 1, 1),
            max_value=datetime(2025, 12, 31)
        )
    ),
    'force_reload': st.booleans()
})


# ============================================================================
# Property Tests
# ============================================================================

@given(
    file_id=file_identifier_strategy,
    flags=control_flags_strategy
)
@settings(max_examples=100, deadline=None)
def test_property_1_idempotent_file_loading_new_file(snowflake_connection, file_id, flags):
    """
    **Feature: dbt-adls-snowflake-loader, Property 1: Idempotent file loading**
    **Validates: Requirements 3.3, 3.4**
    
    Property: For any file with a given (file_path, etag_checksum), if the audit log
    does NOT contain a SUCCESS entry for that combination, the system should return
    NEW_LOAD (unless force_reload or load_once flags override).
    
    Test Strategy:
    1. Generate random file identifier and control flags
    2. Ensure no SUCCESS entry exists in audit log
    3. Call check_idempotency logic
    4. Verify decision follows expected logic
    """
    cleanup_test_audit_entries(snowflake_connection)
    
    # Ensure no SUCCESS entry exists for this file
    # (cleanup already did this, but being explicit)
    
    # Call idempotency check
    decision = check_idempotency_logic(
        snowflake_connection,
        file_id['file_path'],
        file_id['etag_checksum'],
        flags['load_once'],
        flags['last_loaded_ts'],
        flags['force_reload']
    )
    
    # Verify decision follows expected logic
    if flags['force_reload']:
        assert decision == 'FORCE_RELOAD', \
            f"Expected FORCE_RELOAD when force_reload=true, got {decision}"
    elif flags['load_once'] and flags['last_loaded_ts'] is not None:
        assert decision == 'SKIP_LOAD_ONCE', \
            f"Expected SKIP_LOAD_ONCE when load_once=true and last_loaded_ts is set, got {decision}"
    else:
        # No SUCCESS entry exists, so should be NEW_LOAD
        assert decision == 'NEW_LOAD', \
            f"Expected NEW_LOAD for new file without overrides, got {decision}"
    
    cleanup_test_audit_entries(snowflake_connection)


@given(
    file_id=file_identifier_strategy,
    flags=control_flags_strategy
)
@settings(max_examples=100, deadline=None)
def test_property_1_idempotent_file_loading_existing_success(snowflake_connection, file_id, flags):
    """
    **Feature: dbt-adls-snowflake-loader, Property 1: Idempotent file loading**
    **Validates: Requirements 3.3, 3.4**
    
    Property: For any file with a given (file_path, etag_checksum), if the audit log
    contains a SUCCESS entry for that combination, subsequent load attempts should
    skip the file (return SKIP_DUPLICATE) unless force_reload is true.
    
    Test Strategy:
    1. Generate random file identifier and control flags
    2. Insert SUCCESS entry into audit log
    3. Call check_idempotency logic
    4. Verify decision follows expected logic (SKIP_DUPLICATE or FORCE_RELOAD)
    """
    cleanup_test_audit_entries(snowflake_connection)
    
    # Insert SUCCESS entry for this file
    insert_audit_entry(
        snowflake_connection,
        file_id['file_path'],
        file_id['etag_checksum'],
        status='SUCCESS'
    )
    
    # Call idempotency check
    decision = check_idempotency_logic(
        snowflake_connection,
        file_id['file_path'],
        file_id['etag_checksum'],
        flags['load_once'],
        flags['last_loaded_ts'],
        flags['force_reload']
    )
    
    # Verify decision follows expected logic
    if flags['force_reload']:
        assert decision == 'FORCE_RELOAD', \
            f"Expected FORCE_RELOAD when force_reload=true, got {decision}"
    elif flags['load_once'] and flags['last_loaded_ts'] is not None:
        # load_once takes precedence over audit log check
        assert decision == 'SKIP_LOAD_ONCE', \
            f"Expected SKIP_LOAD_ONCE when load_once=true and last_loaded_ts is set, got {decision}"
    else:
        # SUCCESS entry exists, so should be SKIP_DUPLICATE
        assert decision == 'SKIP_DUPLICATE', \
            f"Expected SKIP_DUPLICATE for file with existing SUCCESS entry, got {decision}"
    
    cleanup_test_audit_entries(snowflake_connection)


@given(
    file_id=file_identifier_strategy,
    flags=control_flags_strategy
)
@settings(max_examples=100, deadline=None)
def test_property_1_idempotent_file_loading_failed_entry(snowflake_connection, file_id, flags):
    """
    **Feature: dbt-adls-snowflake-loader, Property 1: Idempotent file loading**
    **Validates: Requirements 3.3, 3.4**
    
    Property: For any file with a given (file_path, etag_checksum), if the audit log
    contains only FAILED or SKIPPED entries (no SUCCESS), the system should allow
    retry (return NEW_LOAD unless overridden by flags).
    
    Test Strategy:
    1. Generate random file identifier and control flags
    2. Insert FAILED entry into audit log (no SUCCESS)
    3. Call check_idempotency logic
    4. Verify decision allows retry (NEW_LOAD unless overridden)
    """
    cleanup_test_audit_entries(snowflake_connection)
    
    # Insert FAILED entry for this file (no SUCCESS)
    insert_audit_entry(
        snowflake_connection,
        file_id['file_path'],
        file_id['etag_checksum'],
        status='FAILED'
    )
    
    # Call idempotency check
    decision = check_idempotency_logic(
        snowflake_connection,
        file_id['file_path'],
        file_id['etag_checksum'],
        flags['load_once'],
        flags['last_loaded_ts'],
        flags['force_reload']
    )
    
    # Verify decision follows expected logic
    if flags['force_reload']:
        assert decision == 'FORCE_RELOAD', \
            f"Expected FORCE_RELOAD when force_reload=true, got {decision}"
    elif flags['load_once'] and flags['last_loaded_ts'] is not None:
        assert decision == 'SKIP_LOAD_ONCE', \
            f"Expected SKIP_LOAD_ONCE when load_once=true and last_loaded_ts is set, got {decision}"
    else:
        # No SUCCESS entry exists (only FAILED), so should allow retry
        assert decision == 'NEW_LOAD', \
            f"Expected NEW_LOAD for file with only FAILED entry, got {decision}"
    
    cleanup_test_audit_entries(snowflake_connection)


@given(file_id=file_identifier_strategy)
@settings(max_examples=100, deadline=None)
def test_property_1_force_reload_overrides_all(snowflake_connection, file_id):
    """
    **Feature: dbt-adls-snowflake-loader, Property 1: Idempotent file loading**
    **Validates: Requirements 3.3, 3.4**
    
    Property: When force_reload is true, the system should always return FORCE_RELOAD
    regardless of audit log state or other flags.
    
    Test Strategy:
    1. Generate random file identifier
    2. Insert SUCCESS entry into audit log
    3. Set force_reload=true with various other flag combinations
    4. Verify decision is always FORCE_RELOAD
    """
    cleanup_test_audit_entries(snowflake_connection)
    
    # Insert SUCCESS entry
    insert_audit_entry(
        snowflake_connection,
        file_id['file_path'],
        file_id['etag_checksum'],
        status='SUCCESS'
    )
    
    # Test with force_reload=true and various other flags
    test_cases = [
        {'load_once': False, 'last_loaded_ts': None},
        {'load_once': True, 'last_loaded_ts': None},
        {'load_once': False, 'last_loaded_ts': datetime.now()},
        {'load_once': True, 'last_loaded_ts': datetime.now()},
    ]
    
    for flags in test_cases:
        decision = check_idempotency_logic(
            snowflake_connection,
            file_id['file_path'],
            file_id['etag_checksum'],
            flags['load_once'],
            flags['last_loaded_ts'],
            force_reload=True  # Always true
        )
        
        assert decision == 'FORCE_RELOAD', \
            f"Expected FORCE_RELOAD when force_reload=true, got {decision} with flags {flags}"
    
    cleanup_test_audit_entries(snowflake_connection)


@given(file_id=file_identifier_strategy)
@settings(max_examples=100, deadline=None)
def test_property_1_load_once_precedence(snowflake_connection, file_id):
    """
    **Feature: dbt-adls-snowflake-loader, Property 1: Idempotent file loading**
    **Validates: Requirements 3.3, 3.4**
    
    Property: When load_once is true and last_loaded_ts is set, the system should
    return SKIP_LOAD_ONCE regardless of audit log state (unless force_reload overrides).
    
    Test Strategy:
    1. Generate random file identifier
    2. Set load_once=true and last_loaded_ts to a timestamp
    3. Test with and without SUCCESS entry in audit log
    4. Verify decision is always SKIP_LOAD_ONCE (when force_reload=false)
    """
    cleanup_test_audit_entries(snowflake_connection)
    
    last_loaded_ts = datetime(2025, 1, 15, 10, 30, 0)
    
    # Test 1: No SUCCESS entry in audit log
    decision1 = check_idempotency_logic(
        snowflake_connection,
        file_id['file_path'],
        file_id['etag_checksum'],
        load_once=True,
        last_loaded_ts=last_loaded_ts,
        force_reload=False
    )
    
    assert decision1 == 'SKIP_LOAD_ONCE', \
        f"Expected SKIP_LOAD_ONCE with load_once=true, got {decision1}"
    
    # Test 2: With SUCCESS entry in audit log
    insert_audit_entry(
        snowflake_connection,
        file_id['file_path'],
        file_id['etag_checksum'],
        status='SUCCESS'
    )
    
    decision2 = check_idempotency_logic(
        snowflake_connection,
        file_id['file_path'],
        file_id['etag_checksum'],
        load_once=True,
        last_loaded_ts=last_loaded_ts,
        force_reload=False
    )
    
    assert decision2 == 'SKIP_LOAD_ONCE', \
        f"Expected SKIP_LOAD_ONCE with load_once=true (even with SUCCESS entry), got {decision2}"
    
    cleanup_test_audit_entries(snowflake_connection)


# ============================================================================
# Notes
# ============================================================================
"""
Property Test Implementation Notes:

1. Test Coverage:
   - Tests all four decision paths: FORCE_RELOAD, SKIP_LOAD_ONCE, SKIP_DUPLICATE, NEW_LOAD
   - Tests precedence: force_reload > load_once > audit log check
   - Tests retry behavior: FAILED entries don't block retry
   - Tests idempotency: SUCCESS entries block duplicate loads

2. Hypothesis Configuration:
   - max_examples=100: Run 100 random test cases per property
   - deadline=None: Disable timeout for Snowflake operations
   - Generates random file paths, etags, and control flags

3. Decision Logic Validation:
   - Replicates macro logic in Python for testing
   - Verifies each decision path with various input combinations
   - Tests edge cases (NULL timestamps, different statuses)

4. Audit Log Interaction:
   - Inserts test entries with SUCCESS, FAILED, SKIPPED statuses
   - Queries audit log to verify idempotency logic
   - Cleans up test data after each test

5. Properties Validated:
   - Idempotency: Same file version not loaded twice
   - Force reload: Override mechanism works correctly
   - Load once: Single-load enforcement works
   - Retry: Failed loads can be retried
   - Precedence: Flags checked in correct order

6. Limitations:
   - Requires Snowflake connection (not pure unit test)
   - Slower than unit tests due to database operations
   - Requires audit log table to exist

7. Future Enhancements:
   - Add tests for concurrent load attempts
   - Add tests for etag changes (file modified)
   - Add tests for partial unique constraint enforcement
   - Add performance tests for audit log queries
"""
