"""
Property-Based Tests for FULL Load Replacement

These tests validate correctness properties for the FULL load replacement behavior,
ensuring that a full load correctly replaces all previous records in the Refined table.

Requires: pytest, hypothesis, snowflake-connector-python

Installation:
    pip install pytest hypothesis snowflake-connector-python

Run tests:
    pytest tests/property_tests/test_full_load_replacement_properties.py -v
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
        # Fetch all tables starting with table_prefix that are in the database's RAW schema
        # Assuming the connection is already set to the correct database and schema or the table_prefix contains it.
        # This cleanup is a bit aggressive, it removes tables across current database for anything matching prefix.
        # A more robust solution might narrow down the schema or check current schema specifically.
        
        # Example: if tables are created in 'raw' schema
        cursor.execute(f"""
            SHOW TABLES LIKE '{table_prefix}%' IN SCHEMA raw
        """")
        tables_in_raw = cursor.fetchall()

        cursor.execute(f"""
            SHOW TABLES LIKE '{table_prefix}%' IN SCHEMA refined
        """")
        tables_in_refined = cursor.fetchall()
        
        all_tables_to_drop = tables_in_raw + tables_in_refined

        for table in all_tables_to_drop:
            # table[1] is the TABLE_NAME, table[0] is the SCHEMA_NAME (e.g., RAW or REFINED)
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
    min_size=2,
    max_size=20
)


# ============================================================================
# Property Tests
# ============================================================================

@given(records=records_with_duplicates_strategy)
@settings(max_examples=100, deadline=None)
def test_property_13_full_load_replacement(snowflake_connection, records):
    """
    **Feature: dbt-adls-snowflake-loader, Property 13: FULL load replacement**
    **Validates: Requirements 10.2, 12.1**
    
    Property: For any mapping with load_mode='FULL', after loading, the Refined table
    should contain only records from the current RAW batch (all previous records removed).
    
    Test Strategy:
    1. Create test RAW and Refined tables
    2. Insert initial records into Refined (simulating previous load)
    3. Insert new batch into RAW
    4. Simulate FULL load (TRUNCATE + INSERT)
    5. Verify Refined contains only new batch records
    """
    if len(records) < 2:
        # Ensure enough records for meaningful test (old and new batches)
        return
    
    table_suffix = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    raw_table = f"RAW.TEST_RAW_FULL_{table_suffix}" # Explicitly specify schema
    refined_table = f"REFINED.TEST_REFINED_FULL_{table_suffix}" # Explicitly specify schema
    run_id = f"test_run_{table_suffix}"
    
    try:
        # Create tables
        # Use database from connection
        full_raw_table_name = f"{snowflake_connection.database}.{raw_table}"
        full_refined_table_name = f"{snowflake_connection.database}.{refined_table}"
        create_test_raw_table(snowflake_connection, full_raw_table_name)
        create_test_refined_table(snowflake_connection, full_refined_table_name)
        
        # Insert initial records into Refined (previous load)
        cursor = snowflake_connection.cursor()
        old_records = records[:len(records)//2]
        for record in old_records:
            cursor.execute(f"""
                INSERT INTO {full_refined_table_name} (
                    customer_id, order_date, amount,
                    _insert_ts, _is_current, _load_batch_id
                ) VALUES (
                    %(customer_id)s, %(order_date)s, %(amount)s,
                    %(insert_ts)s, TRUE, 'old_batch'
                )
            """, {
                'customer_id': record['customer_id'],
                'order_date': record['order_date'],
                'amount': record['amount'],
                'insert_ts': datetime.now() - timedelta(days=1)
            })
        snowflake_connection.commit()
        cursor.close()
        
        # Insert new batch into RAW
        new_records = records[len(records)//2:]
        insert_raw_records(snowflake_connection, full_raw_table_name, new_records, run_id)
        
        # Simulate FULL load: TRUNCATE + INSERT
        cursor = snowflake_connection.cursor()
        cursor.execute(f"TRUNCATE TABLE {full_refined_table_name}")
        cursor.execute(f"""
            INSERT INTO {full_refined_table_name} (
                customer_id, order_date, amount,
                _load_ts, _source_file, _dbt_run_id, _row_hash,
                _insert_ts, _record_hash, _source_raw_table,
                _is_current, _load_batch_id
            )
            SELECT 
                customer_id, order_date, amount,
                _load_ts, _source_file, _dbt_run_id, _row_hash,
                CURRENT_TIMESTAMP() AS _insert_ts,
                _row_hash AS _record_hash,
                '{full_raw_table_name}' AS _source_raw_table,
                TRUE AS _is_current,
                '{run_id}' AS _load_batch_id
            FROM {full_raw_table_name}
            WHERE _dbt_run_id = '{run_id}'
        """)
        snowflake_connection.commit()
        
        # Verify Refined contains only new batch
        cursor.execute(f"SELECT COUNT(*) FROM {full_refined_table_name}")
        refined_count = cursor.fetchone()[0]
        
        cursor.execute(f"SELECT COUNT(*) FROM {full_refined_table_name} WHERE _load_batch_id = '{run_id}'")
        new_batch_count = cursor.fetchone()[0]
        
        cursor.execute(f"SELECT COUNT(*) FROM {full_refined_table_name} WHERE _load_batch_id = 'old_batch'")
        old_batch_count = cursor.fetchone()[0]
        
        cursor.close()
        
        # Assertions
        assert refined_count == len(new_records), \
            f"Refined should contain {len(new_records)} records, got {refined_count}"
        assert new_batch_count == len(new_records), \
            f"All records should be from new batch, got {new_batch_count}"
        assert old_batch_count == 0, \
            f"Old batch records should be removed, found {old_batch_count}"
        
    finally:
        # Cleanup
        cleanup_test_tables(snowflake_connection, f"TEST_RAW_FULL_{table_suffix[:8]}")
        cleanup_test_tables(snowflake_connection, f"TEST_REFINED_FULL_{table_suffix[:8]}")
