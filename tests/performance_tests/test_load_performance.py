"""
Performance Tests for Data Loading Operations

These tests benchmark performance characteristics and validate scalability.
Requires: Snowflake connection with proper setup.

Run tests:
    pytest tests/performance_tests/test_load_performance.py -v -m performance

Note: Performance tests are typically run separately from regular tests
due to their longer execution time and resource requirements.
"""

import pytest
import time
from datetime import datetime
import uuid
import statistics
from typing import List, Tuple


pytestmark = [pytest.mark.performance, pytest.mark.slow, pytest.mark.integration]


# ============================================================================
# Performance Test Fixtures
# ============================================================================

@pytest.fixture
def performance_schema(snowflake_connection):
    """Create a dedicated schema for performance testing."""
    schema_name = f"PERF_TEST_{uuid.uuid4().hex[:8].upper()}"
    cursor = snowflake_connection.cursor()

    try:
        cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {schema_name}")
        snowflake_connection.commit()
        yield schema_name
    finally:
        cursor.execute(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE")
        snowflake_connection.commit()
        cursor.close()


@pytest.fixture
def generate_test_data():
    """Generate test data for performance testing."""
    def _generate(num_rows: int) -> List[Tuple]:
        """Generate sample customer data rows."""
        return [
            (
                i,  # customer_id
                f"Customer_{i}",  # customer_name
                f"customer_{i}@example.com",  # email
                f"2025-01-{(i % 28) + 1:02d}",  # created_date
                f"Address Line {i}, City, State",  # address
                f"{(i % 900) + 100}-{(i % 900) + 100}-{(i % 9000) + 1000}",  # phone
                i * 1000.50,  # account_balance
                datetime.now(),  # last_activity
            )
            for i in range(1, num_rows + 1)
        ]
    return _generate


class PerformanceResult:
    """Container for performance test results."""

    def __init__(self, operation: str):
        self.operation = operation
        self.durations: List[float] = []
        self.row_counts: List[int] = []

    def add_result(self, duration: float, rows: int):
        self.durations.append(duration)
        self.row_counts.append(rows)

    @property
    def avg_duration(self) -> float:
        return statistics.mean(self.durations) if self.durations else 0

    @property
    def min_duration(self) -> float:
        return min(self.durations) if self.durations else 0

    @property
    def max_duration(self) -> float:
        return max(self.durations) if self.durations else 0

    @property
    def total_rows(self) -> int:
        return sum(self.row_counts)

    @property
    def rows_per_second(self) -> float:
        total_time = sum(self.durations)
        return self.total_rows / total_time if total_time > 0 else 0

    def report(self) -> str:
        return (
            f"\n{self.operation} Performance:\n"
            f"  Iterations: {len(self.durations)}\n"
            f"  Avg Duration: {self.avg_duration:.3f}s\n"
            f"  Min Duration: {self.min_duration:.3f}s\n"
            f"  Max Duration: {self.max_duration:.3f}s\n"
            f"  Total Rows: {self.total_rows:,}\n"
            f"  Throughput: {self.rows_per_second:,.0f} rows/sec\n"
        )


# ============================================================================
# Insert Performance Tests
# ============================================================================

class TestInsertPerformance:
    """Tests for INSERT operation performance."""

    @pytest.mark.parametrize("row_count", [1000, 10000, 100000])
    def test_bulk_insert_performance(
        self,
        snowflake_connection,
        performance_schema,
        generate_test_data,
        row_count
    ):
        """
        Test: Measure bulk INSERT performance at various scales.
        """
        cursor = snowflake_connection.cursor()
        table_name = f"{performance_schema}.PERF_CUSTOMERS_{row_count}"

        try:
            # Create test table
            cursor.execute(f"""
                CREATE TABLE {table_name} (
                    customer_id NUMBER,
                    customer_name VARCHAR(200),
                    email VARCHAR(200),
                    created_date DATE,
                    address VARCHAR(500),
                    phone VARCHAR(20),
                    account_balance NUMBER(15,2),
                    last_activity TIMESTAMP_NTZ,
                    _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP(),
                    _dbt_run_id VARCHAR(200)
                )
            """)
            snowflake_connection.commit()

            # Generate test data
            data = generate_test_data(row_count)

            # Measure INSERT performance
            start_time = time.time()

            # Use batch insert with VALUES
            batch_size = 10000
            for i in range(0, len(data), batch_size):
                batch = data[i:i + batch_size]
                placeholders = ", ".join([
                    f"({d[0]}, '{d[1]}', '{d[2]}', '{d[3]}', '{d[4]}', '{d[5]}', {d[6]}, CURRENT_TIMESTAMP(), CURRENT_TIMESTAMP(), 'perf_test')"
                    for d in batch
                ])
                cursor.execute(f"INSERT INTO {table_name} VALUES {placeholders}")

            snowflake_connection.commit()
            duration = time.time() - start_time

            # Verify row count
            cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
            actual_count = cursor.fetchone()[0]

            assert actual_count == row_count, f"Expected {row_count} rows, got {actual_count}"

            # Calculate metrics
            rows_per_sec = row_count / duration

            print(f"\nBulk INSERT ({row_count:,} rows):")
            print(f"  Duration: {duration:.3f}s")
            print(f"  Throughput: {rows_per_sec:,.0f} rows/sec")

            # Performance assertions (adjust thresholds as needed)
            assert duration < row_count / 1000, f"INSERT too slow: {duration:.3f}s for {row_count} rows"

        finally:
            cursor.execute(f"DROP TABLE IF EXISTS {table_name}")
            snowflake_connection.commit()
            cursor.close()


# ============================================================================
# MERGE Performance Tests
# ============================================================================

class TestMergePerformance:
    """Tests for MERGE operation performance."""

    def test_merge_update_performance(
        self,
        snowflake_connection,
        performance_schema,
        generate_test_data
    ):
        """
        Test: Measure MERGE UPDATE performance (existing records).
        """
        cursor = snowflake_connection.cursor()
        target_table = f"{performance_schema}.MERGE_TARGET"
        source_table = f"{performance_schema}.MERGE_SOURCE"
        row_count = 50000

        try:
            # Create and populate target table
            cursor.execute(f"""
                CREATE TABLE {target_table} (
                    customer_id NUMBER PRIMARY KEY,
                    customer_name VARCHAR(200),
                    email VARCHAR(200),
                    account_balance NUMBER(15,2),
                    _record_hash VARCHAR(64),
                    _update_ts TIMESTAMP_NTZ
                )
            """)

            # Insert initial data
            cursor.execute(f"""
                INSERT INTO {target_table}
                SELECT
                    SEQ4() AS customer_id,
                    'Customer_' || SEQ4() AS customer_name,
                    'email_' || SEQ4() || '@test.com' AS email,
                    SEQ4() * 100.50 AS account_balance,
                    MD5(SEQ4()::VARCHAR) AS _record_hash,
                    CURRENT_TIMESTAMP() AS _update_ts
                FROM TABLE(GENERATOR(ROWCOUNT => {row_count}))
            """)

            # Create source table with updated data
            cursor.execute(f"""
                CREATE TABLE {source_table} (
                    customer_id NUMBER,
                    customer_name VARCHAR(200),
                    email VARCHAR(200),
                    account_balance NUMBER(15,2),
                    _row_hash VARCHAR(64)
                )
            """)

            # Insert updated records (all records changed)
            cursor.execute(f"""
                INSERT INTO {source_table}
                SELECT
                    customer_id,
                    customer_name || '_UPDATED',
                    email,
                    account_balance * 1.1,
                    MD5('updated_' || customer_id::VARCHAR)
                FROM {target_table}
            """)
            snowflake_connection.commit()

            # Measure MERGE performance
            start_time = time.time()

            cursor.execute(f"""
                MERGE INTO {target_table} AS tgt
                USING {source_table} AS src
                ON tgt.customer_id = src.customer_id
                WHEN MATCHED AND tgt._record_hash != src._row_hash THEN UPDATE SET
                    customer_name = src.customer_name,
                    account_balance = src.account_balance,
                    _record_hash = src._row_hash,
                    _update_ts = CURRENT_TIMESTAMP()
            """)
            snowflake_connection.commit()

            duration = time.time() - start_time

            # Verify updates
            cursor.execute(f"""
                SELECT COUNT(*) FROM {target_table}
                WHERE customer_name LIKE '%_UPDATED'
            """)
            updated_count = cursor.fetchone()[0]

            assert updated_count == row_count, f"Expected {row_count} updates, got {updated_count}"

            print(f"\nMERGE UPDATE ({row_count:,} rows):")
            print(f"  Duration: {duration:.3f}s")
            print(f"  Throughput: {row_count/duration:,.0f} rows/sec")

        finally:
            cursor.execute(f"DROP TABLE IF EXISTS {target_table}")
            cursor.execute(f"DROP TABLE IF EXISTS {source_table}")
            snowflake_connection.commit()
            cursor.close()

    def test_merge_insert_performance(
        self,
        snowflake_connection,
        performance_schema
    ):
        """
        Test: Measure MERGE INSERT performance (new records).
        """
        cursor = snowflake_connection.cursor()
        target_table = f"{performance_schema}.MERGE_INSERT_TARGET"
        source_table = f"{performance_schema}.MERGE_INSERT_SOURCE"
        row_count = 50000

        try:
            # Create empty target table
            cursor.execute(f"""
                CREATE TABLE {target_table} (
                    customer_id NUMBER PRIMARY KEY,
                    customer_name VARCHAR(200),
                    _insert_ts TIMESTAMP_NTZ
                )
            """)

            # Create source table with new data
            cursor.execute(f"""
                CREATE TABLE {source_table} AS
                SELECT
                    SEQ4() AS customer_id,
                    'Customer_' || SEQ4() AS customer_name
                FROM TABLE(GENERATOR(ROWCOUNT => {row_count}))
            """)
            snowflake_connection.commit()

            # Measure MERGE INSERT performance
            start_time = time.time()

            cursor.execute(f"""
                MERGE INTO {target_table} AS tgt
                USING {source_table} AS src
                ON tgt.customer_id = src.customer_id
                WHEN NOT MATCHED THEN INSERT (customer_id, customer_name, _insert_ts)
                VALUES (src.customer_id, src.customer_name, CURRENT_TIMESTAMP())
            """)
            snowflake_connection.commit()

            duration = time.time() - start_time

            # Verify inserts
            cursor.execute(f"SELECT COUNT(*) FROM {target_table}")
            inserted_count = cursor.fetchone()[0]

            assert inserted_count == row_count

            print(f"\nMERGE INSERT ({row_count:,} rows):")
            print(f"  Duration: {duration:.3f}s")
            print(f"  Throughput: {row_count/duration:,.0f} rows/sec")

        finally:
            cursor.execute(f"DROP TABLE IF EXISTS {target_table}")
            cursor.execute(f"DROP TABLE IF EXISTS {source_table}")
            snowflake_connection.commit()
            cursor.close()


# ============================================================================
# Delete Detection Performance Tests
# ============================================================================

class TestDeleteDetectionPerformance:
    """Tests for delete detection performance."""

    def test_delete_detection_large_table(
        self,
        snowflake_connection,
        performance_schema
    ):
        """
        Test: Measure delete detection performance on large tables.
        """
        cursor = snowflake_connection.cursor()
        refined_table = f"{performance_schema}.DELETE_DETECT_REFINED"
        current_batch_table = f"{performance_schema}.DELETE_DETECT_BATCH"
        total_rows = 100000
        deleted_rows = 10000  # 10% deletion rate

        try:
            # Create refined table with existing data
            cursor.execute(f"""
                CREATE TABLE {refined_table} (
                    customer_id NUMBER PRIMARY KEY,
                    customer_name VARCHAR(200),
                    _is_current BOOLEAN DEFAULT TRUE,
                    _update_ts TIMESTAMP_NTZ
                )
            """)

            cursor.execute(f"""
                INSERT INTO {refined_table}
                SELECT
                    SEQ4() AS customer_id,
                    'Customer_' || SEQ4() AS customer_name,
                    TRUE AS _is_current,
                    CURRENT_TIMESTAMP() AS _update_ts
                FROM TABLE(GENERATOR(ROWCOUNT => {total_rows}))
            """)

            # Create current batch (missing some records = "deleted")
            cursor.execute(f"""
                CREATE TABLE {current_batch_table} AS
                SELECT customer_id, customer_name
                FROM {refined_table}
                WHERE customer_id > {deleted_rows}
            """)
            snowflake_connection.commit()

            # Measure delete detection performance
            start_time = time.time()

            cursor.execute(f"""
                UPDATE {refined_table}
                SET _is_current = FALSE,
                    _update_ts = CURRENT_TIMESTAMP()
                WHERE _is_current = TRUE
                  AND customer_id NOT IN (
                      SELECT customer_id FROM {current_batch_table}
                  )
            """)
            snowflake_connection.commit()

            duration = time.time() - start_time

            # Verify deletions
            cursor.execute(f"""
                SELECT COUNT(*) FROM {refined_table}
                WHERE _is_current = FALSE
            """)
            soft_deleted = cursor.fetchone()[0]

            assert soft_deleted == deleted_rows, f"Expected {deleted_rows} soft deletes, got {soft_deleted}"

            print(f"\nDelete Detection ({total_rows:,} rows, {deleted_rows:,} deletions):")
            print(f"  Duration: {duration:.3f}s")
            print(f"  Scan Rate: {total_rows/duration:,.0f} rows/sec")

        finally:
            cursor.execute(f"DROP TABLE IF EXISTS {refined_table}")
            cursor.execute(f"DROP TABLE IF EXISTS {current_batch_table}")
            snowflake_connection.commit()
            cursor.close()


# ============================================================================
# Query Performance Tests
# ============================================================================

class TestQueryPerformance:
    """Tests for query performance (audit log, idempotency checks)."""

    def test_idempotency_lookup_performance(
        self,
        snowflake_connection
    ):
        """
        Test: Measure idempotency check query performance.
        """
        cursor = snowflake_connection.cursor()

        try:
            # Measure query performance against audit log
            iterations = 100
            results = PerformanceResult("Idempotency Lookup")

            for i in range(iterations):
                file_path = f"@ADLS_STAGE/data/file_{i:05d}.csv"
                etag = f"etag_{i:032d}"

                start_time = time.time()

                cursor.execute("""
                    SELECT COUNT(*) AS success_count
                    FROM config.dbt_audit_log
                    WHERE file_path = %(file_path)s
                      AND etag_checksum = %(etag)s
                      AND status = 'SUCCESS'
                """, {'file_path': file_path, 'etag': etag})

                cursor.fetchone()
                duration = time.time() - start_time

                results.add_result(duration, 1)

            print(results.report())

            # Performance assertion
            assert results.avg_duration < 0.1, f"Idempotency lookup too slow: {results.avg_duration:.3f}s avg"

        finally:
            cursor.close()

    def test_audit_log_aggregation_performance(
        self,
        snowflake_connection
    ):
        """
        Test: Measure audit log aggregation query performance.
        """
        cursor = snowflake_connection.cursor()

        try:
            # Measure aggregation query (like generate_run_summary)
            start_time = time.time()

            cursor.execute("""
                SELECT
                    run_id,
                    COUNT(*) AS total_files,
                    SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS success_count,
                    SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) AS failed_count,
                    SUM(COALESCE(rows_inserted, 0)) AS total_inserted,
                    SUM(COALESCE(rows_updated, 0)) AS total_updated,
                    MIN(execution_start_ts) AS run_start,
                    MAX(execution_end_ts) AS run_end
                FROM config.dbt_audit_log
                GROUP BY run_id
                ORDER BY run_start DESC
                LIMIT 100
            """)

            results = cursor.fetchall()
            duration = time.time() - start_time

            print(f"\nAudit Log Aggregation:")
            print(f"  Runs Found: {len(results)}")
            print(f"  Duration: {duration:.3f}s")

            assert duration < 5.0, f"Aggregation too slow: {duration:.3f}s"

        finally:
            cursor.close()


# ============================================================================
# Scalability Tests
# ============================================================================

class TestScalability:
    """Tests for system scalability."""

    @pytest.mark.parametrize("num_mappings", [5, 10, 20])
    def test_multiple_mapping_scalability(
        self,
        snowflake_connection,
        performance_schema,
        num_mappings
    ):
        """
        Test: Measure performance scaling with multiple mappings.
        """
        cursor = snowflake_connection.cursor()
        tables_created = []

        try:
            # Create multiple tables (simulating multiple mappings)
            for i in range(num_mappings):
                table_name = f"{performance_schema}.SCALE_TABLE_{i}"
                cursor.execute(f"""
                    CREATE TABLE {table_name} (
                        id NUMBER,
                        data VARCHAR(200),
                        _load_ts TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
                    )
                """)
                tables_created.append(table_name)

            snowflake_connection.commit()

            # Measure parallel insert performance
            rows_per_table = 10000
            start_time = time.time()

            for table_name in tables_created:
                cursor.execute(f"""
                    INSERT INTO {table_name}
                    SELECT
                        SEQ4() AS id,
                        'Data_' || SEQ4() AS data,
                        CURRENT_TIMESTAMP() AS _load_ts
                    FROM TABLE(GENERATOR(ROWCOUNT => {rows_per_table}))
                """)

            snowflake_connection.commit()
            duration = time.time() - start_time

            total_rows = num_mappings * rows_per_table

            print(f"\nScalability Test ({num_mappings} mappings, {rows_per_table:,} rows each):")
            print(f"  Total Rows: {total_rows:,}")
            print(f"  Duration: {duration:.3f}s")
            print(f"  Throughput: {total_rows/duration:,.0f} rows/sec")

            # Verify row counts
            for table_name in tables_created:
                cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
                count = cursor.fetchone()[0]
                assert count == rows_per_table

        finally:
            for table_name in tables_created:
                cursor.execute(f"DROP TABLE IF EXISTS {table_name}")
            snowflake_connection.commit()
            cursor.close()
