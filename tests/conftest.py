"""
Shared pytest fixtures and configuration for dbt-plus test automation.

This conftest.py provides:
- Snowflake connection fixtures
- Mock data generators
- Test database setup/teardown
- Shared helpers for all test modules

Installation:
    pip install pytest hypothesis snowflake-connector-python faker

Run all tests:
    pytest tests/ -v
"""

import pytest
import os
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
import json


# ============================================================================
# Environment Configuration
# ============================================================================

def get_snowflake_config() -> Dict[str, str]:
    """Get Snowflake connection configuration from environment variables."""
    return {
        'account': os.getenv('SNOWFLAKE_ACCOUNT', ''),
        'user': os.getenv('SNOWFLAKE_USER', ''),
        'password': os.getenv('SNOWFLAKE_PASSWORD', ''),
        'warehouse': os.getenv('SNOWFLAKE_WAREHOUSE', 'DBT_WH'),
        'database': os.getenv('SNOWFLAKE_DATABASE', 'ANALYTICS'),
        'role': os.getenv('SNOWFLAKE_ROLE', 'DBT_ROLE'),
    }


def is_snowflake_configured() -> bool:
    """Check if Snowflake environment variables are configured."""
    config = get_snowflake_config()
    return bool(config['account'] and config['user'] and config['password'])


# ============================================================================
# Pytest Configuration
# ============================================================================

def pytest_configure(config):
    """Register custom markers."""
    config.addinivalue_line(
        "markers", "integration: mark test as integration test (requires Snowflake)"
    )
    config.addinivalue_line(
        "markers", "unit: mark test as unit test (no external dependencies)"
    )
    config.addinivalue_line(
        "markers", "performance: mark test as performance test"
    )
    config.addinivalue_line(
        "markers", "slow: mark test as slow running"
    )


def pytest_collection_modifyitems(config, items):
    """Skip integration tests if Snowflake is not configured."""
    if not is_snowflake_configured():
        skip_integration = pytest.mark.skip(
            reason="Snowflake environment variables not configured"
        )
        for item in items:
            if "integration" in item.keywords:
                item.add_marker(skip_integration)


# ============================================================================
# Snowflake Connection Fixtures
# ============================================================================

@pytest.fixture(scope="session")
def snowflake_config() -> Dict[str, str]:
    """Provide Snowflake configuration."""
    return get_snowflake_config()


@pytest.fixture(scope="session")
def snowflake_connection(snowflake_config):
    """
    Create a session-scoped Snowflake connection.
    Reused across all tests in a session for efficiency.
    """
    if not is_snowflake_configured():
        pytest.skip("Snowflake not configured")

    import snowflake.connector

    conn = snowflake.connector.connect(
        account=snowflake_config['account'],
        user=snowflake_config['user'],
        password=snowflake_config['password'],
        warehouse=snowflake_config['warehouse'],
        database=snowflake_config['database'],
        role=snowflake_config['role'],
        schema='config'
    )
    yield conn
    conn.close()


@pytest.fixture(scope="function")
def snowflake_cursor(snowflake_connection):
    """Provide a function-scoped cursor with automatic cleanup."""
    cursor = snowflake_connection.cursor()
    yield cursor
    cursor.close()


@pytest.fixture(scope="module")
def test_schema(snowflake_connection):
    """
    Create a temporary test schema for integration tests.
    Cleaned up after module completes.
    """
    schema_name = f"TEST_SCHEMA_{uuid.uuid4().hex[:8].upper()}"
    cursor = snowflake_connection.cursor()

    try:
        cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {schema_name}")
        snowflake_connection.commit()
        yield schema_name
    finally:
        cursor.execute(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE")
        snowflake_connection.commit()
        cursor.close()


# ============================================================================
# Test Data Generators
# ============================================================================

@pytest.fixture
def generate_run_id():
    """Generate a unique run ID for testing."""
    def _generate(prefix: str = "test") -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        unique_id = uuid.uuid4().hex[:8]
        return f"{prefix}_{timestamp}_{unique_id}"
    return _generate


@pytest.fixture
def generate_etag():
    """Generate a valid ETag checksum (MD5 format)."""
    def _generate() -> str:
        return uuid.uuid4().hex
    return _generate


@pytest.fixture
def generate_file_path():
    """Generate a valid file path for testing."""
    def _generate(
        stage: str = "adls_stage",
        folder: str = "data",
        filename: Optional[str] = None,
        extension: str = "csv"
    ) -> str:
        if filename is None:
            filename = f"file_{uuid.uuid4().hex[:8]}"
        return f"@{stage}/{folder}/{filename}.{extension}"
    return _generate


@pytest.fixture
def sample_control_table_row():
    """Generate a sample control table row for testing."""
    def _generate(
        mapping_id: Optional[int] = None,
        load_mode: str = "FULL",
        file_format: str = "CSV",
        **overrides
    ) -> Dict[str, Any]:
        row = {
            'mapping_id': mapping_id or abs(hash(uuid.uuid4())) % 10000,
            'stage_name': 'ADLS_STAGE',
            'stage_path': '/data/incoming/',
            'source_file_pattern': '*.csv',
            'database_name': 'ANALYTICS',
            'raw_schema': 'RAW',
            'refined_schema': 'REFINED',
            'target_table_name': f'TEST_TABLE_{uuid.uuid4().hex[:6].upper()}',
            'file_format': file_format,
            'file_format_options': None,
            'load_mode': load_mode,
            'unique_key_columns': 'id' if load_mode == 'INCREMENTAL' else None,
            'collision_handling_strategy': 'LAST_WRITE_WINS',
            'allow_schema_evolution': False,
            'enable_delete_detection': False,
            'load_once': False,
            'last_loaded_ts': None,
            'etag_checksum': None,
            'force_reload': False,
            'is_active': True,
            'priority_order': 100,
            'dependency_tags': None,
            'group_tags': None,
        }
        row.update(overrides)
        return row
    return _generate


@pytest.fixture
def sample_audit_log_entry():
    """Generate a sample audit log entry for testing."""
    def _generate(
        run_id: Optional[str] = None,
        status: str = "SUCCESS",
        **overrides
    ) -> Dict[str, Any]:
        entry = {
            'run_id': run_id or f"test_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            'mapping_id': 1,
            'source_file_pattern': '*.csv',
            'file_path': f'@ADLS_STAGE/data/file_{uuid.uuid4().hex[:8]}.csv',
            'etag_checksum': uuid.uuid4().hex,
            'target_table_name': 'TEST_TABLE',
            'zone': 'RAW',
            'load_mode': 'FULL',
            'execution_start_ts': datetime.now(),
            'execution_end_ts': datetime.now() + timedelta(seconds=30),
            'execution_duration_seconds': 30,
            'rows_read': 1000,
            'rows_inserted': 1000,
            'rows_updated': 0,
            'rows_deleted': 0,
            'status': status,
            'skip_reason': None,
            'idempotency_decision': 'NEW_LOAD',
            'error_code': None,
            'error_type': None,
            'error_message': None,
        }
        entry.update(overrides)
        return entry
    return _generate


# ============================================================================
# Mock Helpers for Unit Tests
# ============================================================================

class MockSnowflakeConnection:
    """Mock Snowflake connection for unit tests that don't need real DB."""

    def __init__(self):
        self.executed_queries: List[str] = []
        self.mock_results: Dict[str, List[tuple]] = {}
        self._committed = False
        self._rolled_back = False

    def cursor(self):
        return MockSnowflakeCursor(self)

    def commit(self):
        self._committed = True

    def rollback(self):
        self._rolled_back = True

    def close(self):
        pass

    def set_mock_result(self, query_pattern: str, results: List[tuple]):
        """Set mock results for queries matching a pattern."""
        self.mock_results[query_pattern] = results


class MockSnowflakeCursor:
    """Mock Snowflake cursor for unit tests."""

    def __init__(self, connection: MockSnowflakeConnection):
        self.connection = connection
        self._results: List[tuple] = []
        self._index = 0
        self.description = None

    def execute(self, query: str, params: Optional[Dict] = None):
        self.connection.executed_queries.append(query)
        # Find matching mock result
        for pattern, results in self.connection.mock_results.items():
            if pattern.lower() in query.lower():
                self._results = results
                return
        self._results = []

    def fetchone(self) -> Optional[tuple]:
        if self._index < len(self._results):
            result = self._results[self._index]
            self._index += 1
            return result
        return None

    def fetchall(self) -> List[tuple]:
        return self._results

    def close(self):
        pass


@pytest.fixture
def mock_snowflake_connection():
    """Provide a mock Snowflake connection for unit tests."""
    return MockSnowflakeConnection()


# ============================================================================
# Macro Logic Simulators (for unit testing without Snowflake)
# ============================================================================

def classify_error(error_message: str) -> str:
    """
    Python implementation of the classify_error dbt macro.
    Used for unit testing error classification logic.
    """
    error_type = 'UNKNOWN'
    lower_error_message = error_message.lower()

    # CONFIG Errors
    if ('credentials' in lower_error_message or
        'storage integration' in lower_error_message or
        'external stage' in lower_error_message or
        ('permission' in lower_error_message and 'grant' in lower_error_message) or
        'control table schema' in lower_error_message):
        error_type = 'CONFIG'
    # VALIDATION Errors
    elif ('invalid load_mode' in lower_error_message or
          'invalid file_format' in lower_error_message or
          ('unique_key_columns' in lower_error_message and 'incremental' in lower_error_message) or
          'duplicate mapping' in lower_error_message or
          'empty source_file_pattern' in lower_error_message or
          'empty target_table_name' in lower_error_message):
        error_type = 'VALIDATION'
    # RUNTIME Errors
    elif ('network timeout' in lower_error_message or
          ('warehouse' in lower_error_message and 'provisioning' in lower_error_message) or
          'transient' in lower_error_message or
          'temporary permission' in lower_error_message or
          'stage listing failed' in lower_error_message):
        error_type = 'RUNTIME'
    # DATA Errors
    elif ('schema mismatch' in lower_error_message or
          'incompatible types' in lower_error_message or
          ('malformed' in lower_error_message and
           ('csv' in lower_error_message or 'json' in lower_error_message or 'parquet' in lower_error_message)) or
          'constraint violation' in lower_error_message or
          'data type conversion' in lower_error_message):
        error_type = 'DATA'

    return error_type


def compute_etag(filename: str, file_size: int, last_modified: str) -> str:
    """
    Python implementation of the compute_etag dbt macro.
    Computes MD5 hash from file metadata.
    """
    import hashlib
    combined = f"{filename}|{file_size}|{last_modified}"
    return hashlib.md5(combined.encode()).hexdigest()


def build_merge_condition(
    unique_key_columns: str,
    source_alias: str = 'src',
    target_alias: str = 'tgt'
) -> str:
    """
    Python implementation of the build_merge_condition dbt macro.
    Builds MERGE ON condition from comma-delimited columns.
    """
    if not unique_key_columns:
        raise ValueError("unique_key_columns is required")

    keys = [k.strip() for k in unique_key_columns.split(',')]
    conditions = [
        f'{target_alias}."{key}" = {source_alias}."{key}"'
        for key in keys
    ]
    return ' AND '.join(conditions)


def check_idempotency(
    file_path: str,
    etag_checksum: str,
    load_once: bool,
    last_loaded_ts: Optional[datetime],
    force_reload: bool,
    audit_log_has_success: bool
) -> str:
    """
    Python implementation of the check_idempotency dbt macro.
    Returns: FORCE_RELOAD, SKIP_LOAD_ONCE, SKIP_DUPLICATE, or NEW_LOAD
    """
    if force_reload:
        return 'FORCE_RELOAD'
    if load_once and last_loaded_ts is not None:
        return 'SKIP_LOAD_ONCE'
    if audit_log_has_success:
        return 'SKIP_DUPLICATE'
    return 'NEW_LOAD'


def redact_pii(text: str) -> str:
    """
    Python implementation of the redact_pii dbt macro.
    Redacts sensitive information from text.
    """
    import re

    # Email addresses
    text = re.sub(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}', '[EMAIL_REDACTED]', text)
    # SSN patterns (XXX-XX-XXXX)
    text = re.sub(r'\b\d{3}-\d{2}-\d{4}\b', '[SSN_REDACTED]', text)
    # Credit card patterns (16 digits with optional separators)
    text = re.sub(r'\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b', '[CC_REDACTED]', text)
    # IP addresses
    text = re.sub(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b', '[IP_REDACTED]', text)

    return text


# Export macro simulators for use in tests
@pytest.fixture
def macro_simulators():
    """Provide access to all macro simulators."""
    return {
        'classify_error': classify_error,
        'compute_etag': compute_etag,
        'build_merge_condition': build_merge_condition,
        'check_idempotency': check_idempotency,
        'redact_pii': redact_pii,
    }


# ============================================================================
# Database Cleanup Fixtures
# ============================================================================

@pytest.fixture(autouse=False)
def cleanup_test_data(snowflake_connection, generate_run_id):
    """
    Fixture to clean up test data after tests.
    Use by including it in test function parameters.
    """
    run_id = generate_run_id("cleanup_test")
    yield run_id

    # Cleanup after test
    cursor = snowflake_connection.cursor()
    try:
        cursor.execute(f"""
            DELETE FROM config.dbt_audit_log
            WHERE run_id LIKE 'test_%' OR run_id LIKE 'cleanup_test_%'
        """)
        cursor.execute(f"""
            DELETE FROM config.dbt_run_summary
            WHERE run_id LIKE 'test_%' OR run_id LIKE 'cleanup_test_%'
        """)
        snowflake_connection.commit()
    except Exception:
        snowflake_connection.rollback()
    finally:
        cursor.close()


# ============================================================================
# Assertion Helpers
# ============================================================================

def assert_row_count(cursor, table: str, expected: int, where: str = "1=1"):
    """Assert that a table has the expected row count."""
    cursor.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}")
    actual = cursor.fetchone()[0]
    assert actual == expected, f"Expected {expected} rows in {table}, got {actual}"


def assert_column_not_null(cursor, table: str, column: str, where: str = "1=1"):
    """Assert that a column has no NULL values."""
    cursor.execute(f"""
        SELECT COUNT(*) FROM {table}
        WHERE {where} AND {column} IS NULL
    """)
    null_count = cursor.fetchone()[0]
    assert null_count == 0, f"Found {null_count} NULL values in {table}.{column}"


def assert_unique(cursor, table: str, columns: List[str], where: str = "1=1"):
    """Assert that column combination is unique."""
    cols = ", ".join(columns)
    cursor.execute(f"""
        SELECT {cols}, COUNT(*) as cnt
        FROM {table}
        WHERE {where}
        GROUP BY {cols}
        HAVING COUNT(*) > 1
    """)
    duplicates = cursor.fetchall()
    assert len(duplicates) == 0, f"Found duplicate rows in {table} for columns {columns}: {duplicates}"


@pytest.fixture
def db_assertions():
    """Provide database assertion helpers."""
    return {
        'assert_row_count': assert_row_count,
        'assert_column_not_null': assert_column_not_null,
        'assert_unique': assert_unique,
    }
