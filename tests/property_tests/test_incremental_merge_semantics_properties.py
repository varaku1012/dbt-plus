"""
Property-Based Tests for Incremental Merge Semantics

These tests validate correctness properties for INCREMENTAL merge semantics,
ensuring that inserts, updates, and skips behave as expected based on record hashes.

Requires: pytest, hypothesis, snowflake-connector-python

Installation:
    pip install pytest hypothesis snowflake-connector-python

Run tests:
    pytest tests/property_tests/test_incremental_merge_semantics_properties.py -v
"""

import pytest
from hypothesis import given, settings, strategies as st
import snowflake.connector
import os
from datetime import datetime, timedelta
import hashlib
import json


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


def create_test_raw_table(conn, table_name):
    """Create a test RAW table with metadata columns"""
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            CREATE OR REPLACE TABLE {table_name} (
                customer_id INTEGER,
                order_date DATE,
                amount DECIMAL(10,2),
                _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                _source_file VARCHAR(1000),
                _dbt_run_id VARCHAR(200),
                _row_hash VARCHAR(64)
            )
        """)
        conn.commit()
    finally:
        cursor.close()


def create_test_refined_table(conn, table_name):
    """Create a test Refined table with metadata columns"""
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            CREATE OR REPLACE TABLE {table_name} (
                customer_id INTEGER,
                order_date DATE,
                amount DECIMAL(10,2),
                _load_ts TIMESTAMP_NTZ,
                _source_file VARCHAR(1000),
                _dbt_run_id VARCHAR(200),
                _row_hash VARCHAR(64),
                _insert_ts TIMESTAMP_NTZ,
                _update_ts TIMESTAMP_NTZ,
                _record_hash VARCHAR(64),
                _source_raw_table VARCHAR(200),
                _is_current BOOLEAN DEFAULT TRUE,
                _load_batch_id VARCHAR(200)
            )
        """)
        conn.commit()
    finally:
        cursor.close()


def insert_raw_records(conn, table_name, records, run_id):
    """Insert records into RAW table"""
    cursor = conn.cursor()
    try:
        for record in records:
            row_hash = hashlib.md5(json.dumps({
                'customer_id': record['customer_id'],
                'order_date': str(record['order_date']),
                'amount': float(record['amount'])
            }, sort_keys=True).encode()).hexdigest()

            cursor.execute(f"""
                INSERT INTO {table_name} (
                    customer_id, order_date, amount,
                    _load_ts, _source_file, _dbt_run_id, _row_hash
                ) VALUES (
                    %(customer_id)s, %(order_date)s, %(amount)s,
                    %(load_ts)s, %(source_file)s, %(run_id)s, %(row_hash)s
                )
            """, {
                'customer_id': record['customer_id'],
                'order_date': record['order_date'],
                'amount': record['amount'],
                'load_ts': record.get('load_ts', datetime.now()),
                'source_file': 'test_file.csv',
                'run_id': run_id,
                'row_hash': row_hash
            })
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise
    finally:
        cursor.close()


def cleanup_test_tables(conn, table_prefix):
    """Remove test tables"""
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SHOW TABLES LIKE '{table_prefix}%' IN SCHEMA raw
        """)
        tables_in_raw = cursor.fetchall()

        cursor.execute(f"""
            SHOW TABLES LIKE '{table_prefix}%' IN SCHEMA refined
        """)
        tables_in_refined = cursor.fetchall()
        
        all_tables_to_drop = tables_in_raw + tables_in_refined

        for table in all_tables_to_drop:
            schema_name = table[0]
            table_name = table[1]
            full_table_path = f"{conn.database}.{schema_name}.{table_name}"
            print(f"Dropping table: {full_table_path}")
            cursor.execute(f"DROP TABLE IF EXISTS {full_table_path}")
        conn.commit()
    except Exception as e:
        print(f"Error during cleanup: {e}")
        conn.rollback()
    finally:
        cursor.close()


# ============================================================================ 
# Hypothesis Strategies
# ============================================================================ 

# Strategy for generating customer records
customer_record_strategy = st.fixed_dictionaries({
    'customer_id': st.integers(min_value=1, max_value=1000),
    'order_date': st.dates(
        min_value=datetime(2025, 1, 1).date(),
        max_value=datetime(2025, 12, 31).date()
    ),
    'amount': st.decimals(
        min_value=1.0,
        max_value=10000.0,
        places=2
    ),
    'load_ts': st.datetimes(
        min_value=datetime(2025, 1, 1),
        max_value=datetime(2025, 12, 31)
    )
})

# Strategy for generating lists of records with potential duplicates
records_with_duplicates_strategy = st.lists(
    customer_record_strategy,
    min_size=3, # At least 3 records needed for this test scenario
    max_size=20
)


# ============================================================================ 
# Property Tests
# ============================================================================ 

@given(records=records_with_duplicates_strategy)
@settings(max_examples=100, deadline=None)
def test_property_14_incremental_merge_semantics(snowflake_connection, records):
    """
    **Feature: dbt-adls-snowflake-loader, Property 14: INCREMENTAL merge semantics**
    **Validates: Requirements 12.2, 12.3, 12.4**
    
    Property: For any INCREMENTAL load:
    - Records in RAW but not in Refined should be inserted with _insert_ts
    - Records in both with different _record_hash should be updated with _update_ts
    - Records with identical _record_hash should be skipped
    
    Test Strategy:
    1. Create test tables
    2. Insert initial records into Refined
    3. Insert RAW batch with: new records, modified records, unchanged records
    4. Simulate INCREMENTAL MERGE
    5. Verify correct insert/update/skip behavior
    """
    if len(records) < 3:
        return
    
    table_suffix = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    raw_table = f"RAW.TEST_RAW_INCR_{table_suffix}"
    refined_table = f"REFINED.TEST_REFINED_INCR_{table_suffix}"
    run_id = f"test_run_{table_suffix}"
    
    try:
        # Create tables
        full_raw_table_name = f"{snowflake_connection.database}.{raw_table}"
        full_refined_table_name = f"{snowflake_connection.database}.{refined_table}"
        create_test_raw_table(snowflake_connection, full_raw_table_name)
        create_test_refined_table(snowflake_connection, full_refined_table_name)
        
        # Prepare test data
        # Record 0: Existing unchanged (should be skipped)
        # Record 1: Existing modified (should be updated)
        # Record 2: New record (should be inserted)
        
        existing_unchanged = records[0].copy()
        existing_modified_old = records[1].copy()
        existing_modified_new = records[1].copy()
        existing_modified_new['amount'] = existing_modified_old['amount'] + 100
        new_record = records[2].copy()
        
        # Insert existing records into Refined
        cursor = snowflake_connection.cursor()
        for record in [existing_unchanged, existing_modified_old]:
            row_hash = hashlib.md5(json.dumps({
                'customer_id': record['customer_id'],
                'order_date': str(record['order_date']),
                'amount': float(record['amount'])
            }, sort_keys=True).encode()).hexdigest()
            
            cursor.execute(f"""
                INSERT INTO {full_refined_table_name} (
                    customer_id, order_date, amount,
                    _insert_ts, _record_hash, _is_current, _load_batch_id
                ) VALUES (
                    %(customer_id)s, %(order_date)s, %(amount)s,
                    %(insert_ts)s, %(record_hash)s, TRUE, 'initial_batch'
                )
            """, {
                'customer_id': record['customer_id'],
                'order_date': record['order_date'],
                'amount': record['amount'],
                'insert_ts': datetime.now() - timedelta(days=1),
                'record_hash': row_hash
            })
        snowflake_connection.commit()
        cursor.close()
        
        # Insert RAW batch (unchanged, modified, new)
        raw_batch = [existing_unchanged, existing_modified_new, new_record]
        insert_raw_records(snowflake_connection, full_raw_table_name, raw_batch, run_id)
        
        # Get initial counts
        cursor = snowflake_connection.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM {full_refined_table_name}")
        initial_count = cursor.fetchone()[0]
        cursor.close()
        
        # Simulate INCREMENTAL MERGE (simplified - no deduplication needed for this test)
        cursor = snowflake_connection.cursor()
        cursor.execute(f"""
            MERGE INTO {full_refined_table_name} AS tgt
            USING (
                SELECT * FROM {full_raw_table_name} WHERE _dbt_run_id = '{run_id}'
            ) AS src
            ON tgt.customer_id = src.customer_id AND tgt.order_date = src.order_date
            WHEN MATCHED AND src._row_hash != tgt._record_hash THEN
                UPDATE SET
                    tgt.amount = src.amount,
                    tgt._update_ts = CURRENT_TIMESTAMP(),
                    tgt._record_hash = src._row_hash,
                    tgt._load_batch_id = '{run_id}'
            WHEN NOT MATCHED THEN
                INSERT (
                    customer_id, order_date, amount,
                    _load_ts, _source_file, _dbt_run_id, _row_hash,
                    _insert_ts, _record_hash, _source_raw_table,
                    _is_current, _load_batch_id
                )
                VALUES (
                    src.customer_id, src.order_date, src.amount,
                    src._load_ts, src._source_file, src._dbt_run_id, src._row_hash,
                    CURRENT_TIMESTAMP(), src._row_hash, '{full_raw_table_name}',
                    TRUE, '{run_id}'
                )
        """)
        snowflake_connection.commit()
        
        # Verify results
        cursor.execute(f"SELECT COUNT(*) FROM {full_refined_table_name}")
        final_count = cursor.fetchone()[0]
        
        # Should have one more record (new_record inserted)
        assert final_count == initial_count + 1, \
            f"Expected {initial_count + 1} records after merge, got {final_count}"
        
        # Verify new record was inserted
        cursor.execute(f"""
            SELECT COUNT(*) FROM {full_refined_table_name}
            WHERE customer_id = %(customer_id)s
              AND order_date = %(order_date)s
              AND _insert_ts IS NOT NULL
              AND _update_ts IS NULL
              AND _load_batch_id = '{run_id}'
        """, {
            'customer_id': new_record['customer_id'],
            'order_date': new_record['order_date']
        })
        new_inserted = cursor.fetchone()[0]
        assert new_inserted == 1, f"New record should be inserted, found {new_inserted}"
        
        # Verify modified record was updated
        cursor.execute(f"""
            SELECT COUNT(*) FROM {full_refined_table_name}
            WHERE customer_id = %(customer_id)s
              AND order_date = %(order_date)s
              AND amount = %(new_amount)s
              AND _update_ts IS NOT NULL
              AND _load_batch_id = '{run_id}'
        """, {
            'customer_id': existing_modified_new['customer_id'],
            'order_date': existing_modified_new['order_date'],
            'new_amount': existing_modified_new['amount']
        })
        modified_updated = cursor.fetchone()[0]
        assert modified_updated == 1, f"Modified record should be updated, found {modified_updated}"
        
        # Verify unchanged record was not updated
        cursor.execute(f"""
            SELECT COUNT(*) FROM {full_refined_table_name}
            WHERE customer_id = %(customer_id)s
              AND order_date = %(order_date)s
              AND _update_ts IS NULL
              AND _load_batch_id = 'initial_batch'
        """, {
            'customer_id': existing_unchanged['customer_id'],
            'order_date': existing_unchanged['order_date']
        })
        unchanged_skipped = cursor.fetchone()[0]
        assert unchanged_skipped == 1, f"Unchanged record should be skipped, found {unchanged_skipped}"
        
        cursor.close()
        
    finally:
        cleanup_test_tables(snowflake_connection, f"TEST_RAW_INCR_{table_suffix[:8]}")
        cleanup_test_tables(snowflake_connection, f"TEST_REFINED_INCR_{table_suffix[:8]}")
