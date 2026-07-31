"""
Integration Tests for End-to-End Load Flows

These tests validate the complete data loading flow from RAW to Refined zones.
Requires: Snowflake connection with proper setup.

Run tests:
    pytest tests/integration_tests/test_end_to_end_load.py -v -m integration
"""

import pytest
from datetime import datetime
import uuid


pytestmark = pytest.mark.integration


# ============================================================================
# Test Fixtures
# ============================================================================

@pytest.fixture
def test_run_id(generate_run_id):
    """Generate a unique run ID for this test."""
    return generate_run_id("integration_e2e")


@pytest.fixture
def setup_test_tables(snowflake_connection, test_schema):
    """Set up temporary test tables for integration testing."""
    cursor = snowflake_connection.cursor()
    tables_created = []

    try:
        # Create a RAW test table
        raw_table = f"{test_schema}.RAW_TEST_CUSTOMERS"
        cursor.execute(f"""
            CREATE OR REPLACE TABLE {raw_table} (
                customer_id NUMBER,
                customer_name VARCHAR(200),
                email VARCHAR(200),
                created_date DATE,
                _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                _source_file VARCHAR(1000),
                _dbt_run_id VARCHAR(200),
                _row_hash VARCHAR(64)
            )
        """)
        tables_created.append(raw_table)

        # Create a Refined test table
        refined_table = f"{test_schema}.REFINED_TEST_CUSTOMERS"
        cursor.execute(f"""
            CREATE OR REPLACE TABLE {refined_table} (
                customer_id NUMBER,
                customer_name VARCHAR(200),
                email VARCHAR(200),
                created_date DATE,
                _insert_ts TIMESTAMP_NTZ,
                _update_ts TIMESTAMP_NTZ,
                _record_hash VARCHAR(64),
                _source_raw_table VARCHAR(200),
                _is_current BOOLEAN DEFAULT TRUE,
                _load_batch_id VARCHAR(200)
            )
        """)
        tables_created.append(refined_table)

        snowflake_connection.commit()

        yield {
            'raw_table': raw_table,
            'refined_table': refined_table,
            'schema': test_schema
        }

    finally:
        # Cleanup
        for table in tables_created:
            cursor.execute(f"DROP TABLE IF EXISTS {table}")
        snowflake_connection.commit()
        cursor.close()


# ============================================================================
# End-to-End Flow Tests
# ============================================================================

class TestFullLoadFlow:
    """Tests for FULL load mode (truncate and replace)."""

    def test_full_load_creates_raw_records(
        self,
        snowflake_connection,
        setup_test_tables,
        test_run_id,
        db_assertions
    ):
        """
        Test: FULL load populates RAW zone with correct metadata.
        Validates: Requirements 4.1, 4.2, 9.3, 11.1
        """
        cursor = snowflake_connection.cursor()
        tables = setup_test_tables

        try:
            # Insert test data into RAW table (simulating COPY INTO)
            cursor.execute(f"""
                INSERT INTO {tables['raw_table']} (
                    customer_id, customer_name, email, created_date,
                    _source_file, _dbt_run_id, _row_hash
                )
                SELECT
                    column1, column2, column3, column4,
                    '@ADLS_STAGE/customers/file1.csv',
                    '{test_run_id}',
                    MD5(column1 || column2 || column3 || column4)
                FROM VALUES
                    (1, 'Alice Smith', 'alice@example.com', '2025-01-01'),
                    (2, 'Bob Jones', 'bob@example.com', '2025-01-02'),
                    (3, 'Carol White', 'carol@example.com', '2025-01-03')
            """)
            snowflake_connection.commit()

            # Verify RAW records
            db_assertions['assert_row_count'](cursor, tables['raw_table'], 3)
            db_assertions['assert_column_not_null'](cursor, tables['raw_table'], '_load_ts')
            db_assertions['assert_column_not_null'](cursor, tables['raw_table'], '_source_file')
            db_assertions['assert_column_not_null'](cursor, tables['raw_table'], '_dbt_run_id')
            db_assertions['assert_column_not_null'](cursor, tables['raw_table'], '_row_hash')

            # Verify run_id consistency
            cursor.execute(f"""
                SELECT COUNT(*) FROM {tables['raw_table']}
                WHERE _dbt_run_id = '{test_run_id}'
            """)
            assert cursor.fetchone()[0] == 3, "All records should have the test run_id"

        finally:
            cursor.close()

    def test_full_load_replaces_refined_data(
        self,
        snowflake_connection,
        setup_test_tables,
        test_run_id,
        db_assertions
    ):
        """
        Test: FULL load truncates and replaces Refined zone data.
        Validates: Requirements 10.2, 10.3
        """
        cursor = snowflake_connection.cursor()
        tables = setup_test_tables

        try:
            # Insert existing data in Refined (simulating previous load)
            cursor.execute(f"""
                INSERT INTO {tables['refined_table']} (
                    customer_id, customer_name, email, created_date,
                    _insert_ts, _update_ts, _record_hash, _source_raw_table,
                    _is_current, _load_batch_id
                )
                VALUES
                    (99, 'Old Customer', 'old@example.com', '2024-01-01',
                     '2024-06-01', '2024-06-01', 'oldhash', 'RAW_TEST_CUSTOMERS',
                     TRUE, 'old_run_id')
            """)
            snowflake_connection.commit()

            # Verify old data exists
            db_assertions['assert_row_count'](cursor, tables['refined_table'], 1)

            # Simulate FULL load: TRUNCATE and INSERT from RAW
            # First insert RAW data
            cursor.execute(f"""
                INSERT INTO {tables['raw_table']} (
                    customer_id, customer_name, email, created_date,
                    _source_file, _dbt_run_id, _row_hash
                )
                SELECT
                    column1, column2, column3, column4,
                    '@ADLS_STAGE/customers/file2.csv',
                    '{test_run_id}',
                    MD5(column1 || column2 || column3 || column4)
                FROM VALUES
                    (1, 'New Alice', 'newalice@example.com', '2025-01-15'),
                    (2, 'New Bob', 'newbob@example.com', '2025-01-16')
            """)

            # TRUNCATE Refined and INSERT from RAW (FULL mode)
            cursor.execute(f"TRUNCATE TABLE {tables['refined_table']}")
            cursor.execute(f"""
                INSERT INTO {tables['refined_table']} (
                    customer_id, customer_name, email, created_date,
                    _insert_ts, _update_ts, _record_hash, _source_raw_table,
                    _is_current, _load_batch_id
                )
                SELECT
                    customer_id, customer_name, email, created_date,
                    CURRENT_TIMESTAMP(),
                    CURRENT_TIMESTAMP(),
                    _row_hash,
                    '{tables['raw_table']}',
                    TRUE,
                    '{test_run_id}'
                FROM {tables['raw_table']}
                WHERE _dbt_run_id = '{test_run_id}'
            """)
            snowflake_connection.commit()

            # Verify: Old data removed, new data inserted
            db_assertions['assert_row_count'](cursor, tables['refined_table'], 2)

            # Verify old customer (99) is gone
            cursor.execute(f"""
                SELECT COUNT(*) FROM {tables['refined_table']}
                WHERE customer_id = 99
            """)
            assert cursor.fetchone()[0] == 0, "Old customer should be removed in FULL mode"

            # Verify new customers present
            cursor.execute(f"""
                SELECT customer_name FROM {tables['refined_table']}
                ORDER BY customer_id
            """)
            names = [row[0] for row in cursor.fetchall()]
            assert names == ['New Alice', 'New Bob'], "New customers should be loaded"

        finally:
            cursor.close()


class TestIncrementalMergeFlow:
    """Tests for INCREMENTAL load mode (merge with unique keys)."""

    def test_incremental_inserts_new_records(
        self,
        snowflake_connection,
        setup_test_tables,
        test_run_id,
        db_assertions
    ):
        """
        Test: INCREMENTAL merge inserts new records (NOT MATCHED).
        Validates: Requirements 10.2, 10.3, 12.1
        """
        cursor = snowflake_connection.cursor()
        tables = setup_test_tables

        try:
            # Start with empty Refined table
            db_assertions['assert_row_count'](cursor, tables['refined_table'], 0)

            # Insert RAW data
            cursor.execute(f"""
                INSERT INTO {tables['raw_table']} (
                    customer_id, customer_name, email, created_date,
                    _source_file, _dbt_run_id, _row_hash
                )
                SELECT
                    column1, column2, column3, column4,
                    '@ADLS_STAGE/customers/batch1.csv',
                    '{test_run_id}',
                    MD5(column1 || column2 || column3 || column4)
                FROM VALUES
                    (1, 'Alice', 'alice@example.com', '2025-01-01'),
                    (2, 'Bob', 'bob@example.com', '2025-01-02')
            """)

            # Perform MERGE (INCREMENTAL mode)
            cursor.execute(f"""
                MERGE INTO {tables['refined_table']} AS tgt
                USING (
                    SELECT * FROM {tables['raw_table']}
                    WHERE _dbt_run_id = '{test_run_id}'
                ) AS src
                ON tgt.customer_id = src.customer_id
                WHEN NOT MATCHED THEN INSERT (
                    customer_id, customer_name, email, created_date,
                    _insert_ts, _update_ts, _record_hash, _source_raw_table,
                    _is_current, _load_batch_id
                ) VALUES (
                    src.customer_id, src.customer_name, src.email, src.created_date,
                    CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), src._row_hash,
                    '{tables['raw_table']}', TRUE, '{test_run_id}'
                )
            """)
            snowflake_connection.commit()

            # Verify: All records inserted as new
            db_assertions['assert_row_count'](cursor, tables['refined_table'], 2)
            db_assertions['assert_column_not_null'](cursor, tables['refined_table'], '_insert_ts')

        finally:
            cursor.close()

    def test_incremental_updates_existing_records(
        self,
        snowflake_connection,
        setup_test_tables,
        test_run_id,
        db_assertions
    ):
        """
        Test: INCREMENTAL merge updates existing records when hash differs.
        Validates: Requirements 10.2, 10.3, 12.2, 12.3
        """
        cursor = snowflake_connection.cursor()
        tables = setup_test_tables

        try:
            # Insert existing record in Refined
            cursor.execute(f"""
                INSERT INTO {tables['refined_table']} (
                    customer_id, customer_name, email, created_date,
                    _insert_ts, _update_ts, _record_hash, _source_raw_table,
                    _is_current, _load_batch_id
                )
                VALUES (
                    1, 'Alice Old', 'old@example.com', '2025-01-01',
                    '2025-01-01 10:00:00', '2025-01-01 10:00:00',
                    'old_hash_value',
                    'RAW_TEST_CUSTOMERS', TRUE, 'old_run'
                )
            """)
            snowflake_connection.commit()

            original_insert_ts = None
            cursor.execute(f"""
                SELECT _insert_ts FROM {tables['refined_table']}
                WHERE customer_id = 1
            """)
            original_insert_ts = cursor.fetchone()[0]

            # Insert updated data in RAW
            new_hash = 'new_hash_' + uuid.uuid4().hex[:8]
            cursor.execute(f"""
                INSERT INTO {tables['raw_table']} (
                    customer_id, customer_name, email, created_date,
                    _source_file, _dbt_run_id, _row_hash
                )
                VALUES (
                    1, 'Alice Updated', 'alice.updated@example.com', '2025-01-15',
                    '@ADLS_STAGE/customers/update.csv',
                    '{test_run_id}',
                    '{new_hash}'
                )
            """)

            # Perform MERGE with hash comparison
            cursor.execute(f"""
                MERGE INTO {tables['refined_table']} AS tgt
                USING (
                    SELECT * FROM {tables['raw_table']}
                    WHERE _dbt_run_id = '{test_run_id}'
                ) AS src
                ON tgt.customer_id = src.customer_id
                WHEN MATCHED AND tgt._record_hash != src._row_hash THEN UPDATE SET
                    customer_name = src.customer_name,
                    email = src.email,
                    created_date = src.created_date,
                    _update_ts = CURRENT_TIMESTAMP(),
                    _record_hash = src._row_hash,
                    _load_batch_id = '{test_run_id}'
                WHEN NOT MATCHED THEN INSERT (
                    customer_id, customer_name, email, created_date,
                    _insert_ts, _update_ts, _record_hash, _source_raw_table,
                    _is_current, _load_batch_id
                ) VALUES (
                    src.customer_id, src.customer_name, src.email, src.created_date,
                    CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), src._row_hash,
                    '{tables['raw_table']}', TRUE, '{test_run_id}'
                )
            """)
            snowflake_connection.commit()

            # Verify: Record updated, not duplicated
            db_assertions['assert_row_count'](cursor, tables['refined_table'], 1)

            # Verify: Data was updated
            cursor.execute(f"""
                SELECT customer_name, email, _insert_ts, _update_ts, _record_hash
                FROM {tables['refined_table']}
                WHERE customer_id = 1
            """)
            row = cursor.fetchone()
            assert row[0] == 'Alice Updated', "Name should be updated"
            assert row[1] == 'alice.updated@example.com', "Email should be updated"
            assert row[2] == original_insert_ts, "_insert_ts should be preserved"
            assert row[3] > original_insert_ts, "_update_ts should be updated"
            assert row[4] == new_hash, "_record_hash should be updated"

        finally:
            cursor.close()

    def test_incremental_skips_unchanged_records(
        self,
        snowflake_connection,
        setup_test_tables,
        test_run_id,
        db_assertions
    ):
        """
        Test: INCREMENTAL merge skips records when hash is unchanged.
        Validates: Requirements 12.4
        """
        cursor = snowflake_connection.cursor()
        tables = setup_test_tables

        try:
            same_hash = 'same_hash_value_123'

            # Insert existing record with specific hash
            cursor.execute(f"""
                INSERT INTO {tables['refined_table']} (
                    customer_id, customer_name, email, created_date,
                    _insert_ts, _update_ts, _record_hash, _source_raw_table,
                    _is_current, _load_batch_id
                )
                VALUES (
                    1, 'Alice', 'alice@example.com', '2025-01-01',
                    '2025-01-01 10:00:00', '2025-01-01 10:00:00',
                    '{same_hash}',
                    'RAW_TEST_CUSTOMERS', TRUE, 'original_run'
                )
            """)
            snowflake_connection.commit()

            # Insert RAW data with SAME hash (no change)
            cursor.execute(f"""
                INSERT INTO {tables['raw_table']} (
                    customer_id, customer_name, email, created_date,
                    _source_file, _dbt_run_id, _row_hash
                )
                VALUES (
                    1, 'Alice', 'alice@example.com', '2025-01-01',
                    '@ADLS_STAGE/customers/same.csv',
                    '{test_run_id}',
                    '{same_hash}'
                )
            """)

            # Perform MERGE
            cursor.execute(f"""
                MERGE INTO {tables['refined_table']} AS tgt
                USING (
                    SELECT * FROM {tables['raw_table']}
                    WHERE _dbt_run_id = '{test_run_id}'
                ) AS src
                ON tgt.customer_id = src.customer_id
                WHEN MATCHED AND tgt._record_hash != src._row_hash THEN UPDATE SET
                    customer_name = src.customer_name,
                    email = src.email,
                    _update_ts = CURRENT_TIMESTAMP(),
                    _record_hash = src._row_hash,
                    _load_batch_id = '{test_run_id}'
                WHEN NOT MATCHED THEN INSERT (
                    customer_id, customer_name, email, created_date,
                    _insert_ts, _update_ts, _record_hash, _source_raw_table,
                    _is_current, _load_batch_id
                ) VALUES (
                    src.customer_id, src.customer_name, src.email, src.created_date,
                    CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), src._row_hash,
                    '{tables['raw_table']}', TRUE, '{test_run_id}'
                )
            """)
            snowflake_connection.commit()

            # Verify: _load_batch_id still has original value (not updated)
            cursor.execute(f"""
                SELECT _load_batch_id FROM {tables['refined_table']}
                WHERE customer_id = 1
            """)
            load_batch = cursor.fetchone()[0]
            assert load_batch == 'original_run', "Record should not be updated when hash matches"

        finally:
            cursor.close()


class TestDeleteDetection:
    """Tests for delete detection in INCREMENTAL mode."""

    def test_delete_detection_marks_missing_records(
        self,
        snowflake_connection,
        setup_test_tables,
        test_run_id,
        db_assertions
    ):
        """
        Test: Delete detection marks _is_current=FALSE for missing records.
        Validates: Requirements for enable_delete_detection flag
        """
        cursor = snowflake_connection.cursor()
        tables = setup_test_tables

        try:
            # Insert existing records in Refined
            cursor.execute(f"""
                INSERT INTO {tables['refined_table']} (
                    customer_id, customer_name, email, created_date,
                    _insert_ts, _update_ts, _record_hash, _source_raw_table,
                    _is_current, _load_batch_id
                )
                VALUES
                    (1, 'Alice', 'alice@example.com', '2025-01-01',
                     CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), 'hash1',
                     'RAW_TEST_CUSTOMERS', TRUE, 'prev_run'),
                    (2, 'Bob', 'bob@example.com', '2025-01-02',
                     CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), 'hash2',
                     'RAW_TEST_CUSTOMERS', TRUE, 'prev_run'),
                    (3, 'Carol', 'carol@example.com', '2025-01-03',
                     CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), 'hash3',
                     'RAW_TEST_CUSTOMERS', TRUE, 'prev_run')
            """)
            snowflake_connection.commit()

            # Insert RAW data with only customer 1 and 2 (customer 3 "deleted")
            cursor.execute(f"""
                INSERT INTO {tables['raw_table']} (
                    customer_id, customer_name, email, created_date,
                    _source_file, _dbt_run_id, _row_hash
                )
                SELECT
                    column1, column2, column3, column4,
                    '@ADLS_STAGE/customers/current.csv',
                    '{test_run_id}',
                    MD5(column1::VARCHAR)
                FROM VALUES
                    (1, 'Alice', 'alice@example.com', '2025-01-01'),
                    (2, 'Bob', 'bob@example.com', '2025-01-02')
            """)

            # Apply delete detection: Mark _is_current=FALSE for keys not in batch
            cursor.execute(f"""
                UPDATE {tables['refined_table']}
                SET _is_current = FALSE,
                    _update_ts = CURRENT_TIMESTAMP()
                WHERE _is_current = TRUE
                  AND customer_id NOT IN (
                      SELECT customer_id FROM {tables['raw_table']}
                      WHERE _dbt_run_id = '{test_run_id}'
                  )
            """)
            snowflake_connection.commit()

            # Verify: Customer 3 marked as not current
            cursor.execute(f"""
                SELECT customer_id, _is_current
                FROM {tables['refined_table']}
                ORDER BY customer_id
            """)
            results = cursor.fetchall()

            assert results[0] == (1, True), "Customer 1 should still be current"
            assert results[1] == (2, True), "Customer 2 should still be current"
            assert results[2] == (3, False), "Customer 3 should be marked as not current"

        finally:
            cursor.close()


class TestMultiColumnKeys:
    """Tests for multi-column unique key scenarios."""

    def test_merge_with_composite_key(
        self,
        snowflake_connection,
        test_schema,
        test_run_id,
        db_assertions
    ):
        """
        Test: MERGE works correctly with composite unique keys.
        Validates: Requirements 12.8
        """
        cursor = snowflake_connection.cursor()

        try:
            # Create tables with composite key (customer_id + order_date)
            raw_table = f"{test_schema}.RAW_ORDERS"
            refined_table = f"{test_schema}.REFINED_ORDERS"

            cursor.execute(f"""
                CREATE OR REPLACE TABLE {raw_table} (
                    customer_id NUMBER,
                    order_date DATE,
                    order_amount NUMBER(10,2),
                    _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                    _dbt_run_id VARCHAR(200),
                    _row_hash VARCHAR(64)
                )
            """)

            cursor.execute(f"""
                CREATE OR REPLACE TABLE {refined_table} (
                    customer_id NUMBER,
                    order_date DATE,
                    order_amount NUMBER(10,2),
                    _insert_ts TIMESTAMP_NTZ,
                    _update_ts TIMESTAMP_NTZ,
                    _record_hash VARCHAR(64),
                    _is_current BOOLEAN DEFAULT TRUE
                )
            """)

            # Insert existing data
            cursor.execute(f"""
                INSERT INTO {refined_table} (
                    customer_id, order_date, order_amount,
                    _insert_ts, _update_ts, _record_hash
                )
                VALUES
                    (1, '2025-01-01', 100.00, CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), 'hash1'),
                    (1, '2025-01-02', 200.00, CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), 'hash2')
            """)

            # Insert RAW: Update first order, add third order
            cursor.execute(f"""
                INSERT INTO {raw_table} (
                    customer_id, order_date, order_amount, _dbt_run_id, _row_hash
                )
                VALUES
                    (1, '2025-01-01', 150.00, '{test_run_id}', 'newhash1'),
                    (1, '2025-01-03', 300.00, '{test_run_id}', 'hash3')
            """)

            # MERGE with composite key
            cursor.execute(f"""
                MERGE INTO {refined_table} AS tgt
                USING (
                    SELECT * FROM {raw_table}
                    WHERE _dbt_run_id = '{test_run_id}'
                ) AS src
                ON tgt.customer_id = src.customer_id
                   AND tgt.order_date = src.order_date
                WHEN MATCHED AND tgt._record_hash != src._row_hash THEN UPDATE SET
                    order_amount = src.order_amount,
                    _update_ts = CURRENT_TIMESTAMP(),
                    _record_hash = src._row_hash
                WHEN NOT MATCHED THEN INSERT (
                    customer_id, order_date, order_amount,
                    _insert_ts, _update_ts, _record_hash
                ) VALUES (
                    src.customer_id, src.order_date, src.order_amount,
                    CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), src._row_hash
                )
            """)
            snowflake_connection.commit()

            # Verify results
            cursor.execute(f"""
                SELECT customer_id, order_date, order_amount, _record_hash
                FROM {refined_table}
                ORDER BY order_date
            """)
            results = cursor.fetchall()

            assert len(results) == 3, "Should have 3 orders"
            # First order updated
            assert results[0][2] == 150.00, "First order amount should be updated"
            assert results[0][3] == 'newhash1', "First order hash should be updated"
            # Second order unchanged
            assert results[1][2] == 200.00, "Second order should be unchanged"
            assert results[1][3] == 'hash2', "Second order hash should be unchanged"
            # Third order inserted
            assert results[2][2] == 300.00, "Third order should be inserted"

        finally:
            cursor.execute(f"DROP TABLE IF EXISTS {raw_table}")
            cursor.execute(f"DROP TABLE IF EXISTS {refined_table}")
            snowflake_connection.commit()
            cursor.close()
