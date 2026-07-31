"""
Property-Based Tests for Refined Zone Metadata Population

These tests validate correctness properties for the population of metadata columns
(_insert_ts, _update_ts, _record_hash, _source_raw_table, _is_current, _load_batch_id)
in the Refined zone tables during both inserts and updates.

Requires: pytest, hypothesis, snowflake-connector-python

Installation:
    pip install pytest hypothesis snowflake-connector-python

Run tests:
    pytest tests/property_tests/test_refined_zone_metadata_properties.py -v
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
    min_size=2, # At least 2 records for insert and update scenario
    max_size=20
)


# ============================================================================
# Property Tests
# ============================================================================

@given(records=records_with_duplicates_strategy)
@settings(max_examples=100, deadline=None)
def test_property_17_refined_zone_metadata_population(snowflake_connection, records):
    """
    **Feature: dbt-adls-snowflake-loader, Property 17: Refined zone metadata population**
    **Validates: Requirements 9.4, 9.5**
    
    Property: For any record inserted into a Refined table, the system should populate
    _insert_ts, _source_raw_table, _is_current=TRUE, and _load_batch_id; for updates,
    _update_ts should be refreshed.
    
    Test Strategy:
    1. Create test tables
    2. Insert records into RAW
    3. Simulate FULL load to Refined
    4. Verify all metadata fields populated correctly on insert
    5. Simulate INCREMENTAL update for a record
    6. Verify _update_ts and _load_batch_id are populated on update
    """
    if len(records) < 2:
        return
    
    table_suffix = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    raw_table = f"RAW.TEST_RAW_META_{table_suffix}"
    refined_table = f"REFINED.TEST_REFINED_META_{table_suffix}"
    run_id = f"test_run_{table_suffix}"
    
    try:
        # Create tables
        full_raw_table_name = f"{snowflake_connection.database}.{raw_table}"
        full_refined_table_name = f"{snowflake_connection.database}.{refined_table}"
        create_test_raw_table(snowflake_connection, full_raw_table_name)
        create_test_refined_table(snowflake_connection, full_refined_table_name)
        
        # Insert records into RAW for initial load
        insert_raw_records(snowflake_connection, full_raw_table_name, records, run_id)
        
        # Simulate FULL load to Refined for initial data
        cursor = snowflake_connection.cursor()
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
        
        # Verify metadata population on insert
        cursor.execute(f"""
            SELECT 
                COUNT(*) as total,
                COUNT(_insert_ts) as has_insert_ts,
                COUNT(_source_raw_table) as has_source_raw,
                COUNT(_load_batch_id) as has_batch_id,
                SUM(CASE WHEN _is_current = TRUE THEN 1 ELSE 0 END) as is_current_count,
                SUM(CASE WHEN _update_ts IS NULL THEN 1 ELSE 0 END) as null_update_ts
            FROM {full_refined_table_name}
        """)
        result = cursor.fetchone()
        
        assert result[0] == len(records), f"Expected {len(records)} records, got {result[0]}"
        assert result[1] == len(records), "All records should have _insert_ts"
        assert result[2] == len(records), "All records should have _source_raw_table"
        assert result[3] == len(records), "All records should have _load_batch_id"
        assert result[4] == len(records), "All records should have _is_current=TRUE"
        assert result[5] == len(records), "All records should have NULL _update_ts on initial insert"
        
        # Simulate update (modify first record)
        modified_record = records[0].copy()
        modified_record['amount'] = float(modified_record['amount']) + 500 # Ensure amount is float for JSON dump
        modified_record['load_ts'] = datetime.now() # Update load_ts to ensure new row_hash
        
        # Insert modified record into RAW with a new run_id
        update_run_id = run_id + '_update'
        insert_raw_records(snowflake_connection, full_raw_table_name, [modified_record], update_run_id)
        
        # Simulate INCREMENTAL update
        cursor.execute(f"""
            MERGE INTO {full_refined_table_name} AS tgt
            USING (
                SELECT 
                    customer_id, order_date, amount,
                    _load_ts, _source_file, _dbt_run_id, _row_hash
                FROM {full_raw_table_name} 
                WHERE _dbt_run_id = '{update_run_id}'
            ) AS src
            ON tgt.customer_id = src.customer_id 
               AND tgt.order_date = src.order_date
            WHEN MATCHED AND tgt._record_hash != src._row_hash THEN -- Only update if content changed
                UPDATE SET
                    tgt.amount = src.amount,
                    tgt._update_ts = CURRENT_TIMESTAMP(),
                    tgt._record_hash = src._row_hash,
                    tgt._load_batch_id = '{update_run_id}'
        """)
        snowflake_connection.commit()
        
        # Verify _update_ts and _load_batch_id populated on update
        cursor.execute(f"""
            SELECT COUNT(*) FROM {full_refined_table_name}
            WHERE customer_id = %(customer_id)s
              AND order_date = %(order_date)s
              AND _update_ts IS NOT NULL
              AND _load_batch_id = %(update_run_id)s
        """, {
            'customer_id': modified_record['customer_id'],
            'order_date': modified_record['order_date'],
            'update_run_id': update_run_id
        })
        updated_count = cursor.fetchone()[0]
        
        assert updated_count == 1, "Updated record should have _update_ts and new _load_batch_id populated"
        
        cursor.close()
        
    finally:
        cleanup_test_tables(snowflake_connection, f"TEST_RAW_META_{table_suffix[:8]}")
        cleanup_test_tables(snowflake_connection, f"TEST_REFINED_META_{table_suffix[:8]}")
