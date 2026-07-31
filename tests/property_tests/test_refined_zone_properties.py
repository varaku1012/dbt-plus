"""
Property-Based Tests for Refined Zone Loading

These tests validate correctness properties for Refined zone loading including
collision handling, merge semantics, and delete detection.

Requires: pytest, hypothesis, snowflake-connector-python

Installation:
    pip install pytest hypothesis snowflake-connector-python

Run tests:
    pytest tests/property_tests/test_refined_zone_properties.py -v
"""

import pytest
from hypothesis import given, settings, strategies as st
from hypothesis import assume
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
            row_hash = hashlib.md5(json.dumps(record, sort_keys=True).encode()).hexdigest()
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


def deduplicate_raw_logic(records, unique_keys, strategy):
    """
    Simulate the deduplicate_raw macro logic.
    
    Parameters:
        records: List of record dictionaries
        unique_keys: List of column names for unique key
        strategy: 'LAST_WRITE_WINS' or 'FIRST_WRITE_WINS'
    
    Returns:
        List of deduplicated records
    """
    # Group records by unique key
    groups = {}
    for record in records:
        key = tuple(record[k] for k in unique_keys)
        if key not in groups:
            groups[key] = []
        groups[key].append(record)
    
    # Select one record per group based on strategy
    deduped = []
    for key, group in groups.items():
        if strategy == 'LAST_WRITE_WINS':
            # Keep record with maximum _load_ts
            selected = max(group, key=lambda r: r.get('load_ts', datetime.min))
        elif strategy == 'FIRST_WRITE_WINS':
            # Keep record with minimum _load_ts
            selected = min(group, key=lambda r: r.get('load_ts', datetime.max))
        else:
            raise ValueError(f"Invalid strategy: {strategy}")
        deduped.append(selected)
    
    return deduped


