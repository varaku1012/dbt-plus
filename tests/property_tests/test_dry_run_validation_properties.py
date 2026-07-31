"""
Property-Based Tests for Dry-Run Validation Mode

These tests validate the logic of the validate_dry_run macro, ensuring that
it correctly performs validation checks without executing data loading operations.

Requires: pytest, hypothesis

Installation:
    pip install pytest hypothesis

Run tests:
    pytest tests/property_tests/test_dry_run_validation_properties.py -v
"""

import pytest
from hypothesis import given, settings, strategies as st
from unittest.mock import Mock, call


# --- Mocking dbt Macro Dependencies ---

# Mock for dbt_project.classify_error (needed by handle_mapping_error implicitly used in validate_dry_run for errors)
def mock_classify_error(error_message):
    error_message_lower = error_message.lower()
    if "config error" in error_message_lower or "not found" in error_message_lower:
        return "CONFIG"
    elif "validation failed" in error_message_lower:
        return "VALIDATION"
    return "UNKNOWN"

# Mock for dbt_project.handle_mapping_error (called if validate_dry_run encounters an error)
def mock_handle_mapping_error(run_id, mapping_id, file_path, etag_checksum, error_message, error_code=None, error_type=None):
    _error_type = error_type if error_type else mock_classify_error(error_message)
    if _error_type == 'CONFIG':
        raise Exception(f"Compiler Error: CONFIG error detected for mapping {mapping_id}: {error_message}")
    # For this test, we just capture the fact that it was called
    return {'status': 'FAILED', 'error_type': _error_type, 'error_message': error_message}

# Mock for dbt_project.validate_control_table()
# This mock will be configurable via strategies
def mock_validate_control_table(returns_errors=False, num_errors=1):
    if returns_errors:
        return Mock(errors=[f"Error {i}" for i in range(num_errors)])
    else:
        return Mock(errors=[])

# Mock for run_query (dbt's way to execute SQL)
# This mock will be configurable for stage existence and list command results
def mock_run_query(sql_statement):
    sql_statement_lower = sql_statement.lower()

    if "select exists" in sql_statement_lower and "information_schema.stages" in sql_statement_lower:
        # Simulate stage existence check
        if "test_stage_exists" in sql_statement_lower:
            return Mock(rows=[(1,)]) # Stage exists
        elif "test_stage_not_exists" in sql_statement_lower:
            return Mock(rows=[(0,)]) # Stage does not exist
        return Mock(rows=[(1,)]) # Default to exists

    elif "list" in sql_statement_lower:
        # Simulate LIST command
        if "fail_list_command" in sql_statement_lower:
            # Simulate a list command failure (e.g., permission, path not found)
            return Mock(response="Error: Could not list files from stage.", rows=[], column_names=[])
        return Mock(response="Successfully listed files.", rows=[
            ("file1.csv", 100, "2025-01-01"),
            ("file2.csv", 200, "2025-01-02")
        ], column_names=['file_name', 'size', 'last_modified']) # Simulate successful listing
    
    # Generic mock for other queries
    return Mock(rows=[])


# Simulate `validate_dry_run` macro logic in Python
def simulate_validate_dry_run(
    stage_exists_mock=True,
    control_table_has_errors=False,
    list_command_succeeds=True,
    _validate_control_table=mock_validate_control_table,
    _run_query=mock_run_query,
    _raise_compiler_error=Mock(side_effect=lambda msg: (_ for _ in ()).throw(Exception(f"Compiler Error: {msg}"))), # Actual exception
    _log=Mock()
):
    _log("Performing dry-run validation...", info=True)

    stage_name = "test_stage_exists" if stage_exists_mock else "test_stage_not_exists"
    database_name = "test_db"
    sample_stage_path = f"@{stage_name}/test_data/"
    if not list_command_succeeds:
        sample_stage_path = f"@{stage_name}/fail_list_command/"

    # 1. Validate credentials and external stage connectivity (mocked through run_query)
    check_stage_sql = f"SELECT EXISTS ( SELECT 1 FROM {database_name}.INFORMATION_SCHEMA.STAGES WHERE STAGE_NAME = UPPER('{stage_name}') );"
    stage_exists_result = _run_query(check_stage_sql)
    stage_exists = stage_exists_result.rows[0][0]

    if not stage_exists:
        _raise_compiler_error(f"Dry-run validation failed: External stage '{stage_name}' not found in database '{database_name}'.")

    _log(f"External stage '{stage_name}' found.", info=True)

    # 2. Validate control table schema and mappings
    validation_result = _validate_control_table(returns_errors=control_table_has_errors)
    
    if validation_result.errors:
        for error in validation_result.errors:
            _log(f"Control table validation error: {error}", info=True)
        _raise_compiler_error("Dry-run validation failed: Control table contains invalid mappings.")
    else:
        _log("Control table schema and mappings validated successfully.", info=True)

    # 3. List files from stage without loading
    list_files_sql = f"LIST {sample_stage_path};"
    list_result = _run_query(list_files_sql)
    
    if list_command_succeeds:
        if list_result.response and "Error:" in list_result.response: # Check for mocked error in response
             _raise_compiler_error(f"Dry-run validation failed: Could not list files from sample stage path '{sample_stage_path}'. Error: {list_result.response}")
        else:
            _log(f"Successfully listed files from sample stage path '{sample_stage_path}'. Stage connectivity confirmed.", info=True)
    else:
        # If list_command_succeeds is False, we expect _run_query to return an error state
        if list_result.response and "Error:" in list_result.response:
            _raise_compiler_error(f"Dry-run validation failed: Could not list files from sample stage path '{sample_stage_path}'. Error: {list_result.response}")
        else:
            _raise_compiler_error(f"Dry-run validation failed: Expected list command failure for '{sample_stage_path}', but it appeared to succeed.")


    _log("Dry-run validation complete. All checks passed.", info=True)
    return {'success': True}


# ============================================================================
# Hypothesis Strategies
# ============================================================================

# Strategy for stage existence
stage_existence_strategy = st.booleans()

# Strategy for control table errors
control_table_errors_strategy = st.booleans()

# Strategy for list command success
list_command_success_strategy = st.booleans()


# ============================================================================
# Property Tests
# ============================================================================

@given(
    stage_exists=stage_existence_strategy,
    control_table_has_errors=control_table_errors_strategy,
    list_command_succeeds=list_command_success_strategy
)
@settings(max_examples=100, deadline=None)
def test_property_25_dry_run_validation(
    stage_exists,
    control_table_has_errors,
    list_command_succeeds
):
    """
    **Feature: dbt-adls-snowflake-loader, Property 25: Dry-run validation**
    **Validates: Requirements 8.1**
    
    Property: When invoked with dry-run mode, the system validates credentials,
    tests external stage connectivity, validates control table schema, and lists
    files without performing loads.
    
    Test Strategy:
    1. Generate various combinations of stage existence, control table errors,
       and list command success/failure.
    2. Simulate the validate_dry_run macro.
    3. Assert that the simulation either succeeds (all checks pass) or raises
       a CONFIG error (if any check fails).
    """
    mock_log_func = Mock()
    mock_run_query_func = Mock(side_effect=lambda sql: mock_run_query_for_dry_run(
        sql, stage_exists, list_command_succeeds))
    mock_validate_control_table_func = Mock(side_effect=lambda **kwargs: mock_validate_control_table(
        returns_errors=control_table_has_errors, **kwargs))
    mock_raise_compiler_error_func = Mock(side_effect=lambda msg: (_ for _ in ()).throw(Exception(f"Compiler Error: {msg}")))


    def mock_run_query_for_dry_run(sql_statement, stage_exists, list_command_succeeds):
        sql_statement_lower = sql_statement.lower()

        if "select exists" in sql_statement_lower and "information_schema.stages" in sql_statement_lower:
            if "test_stage_not_exists" in sql_statement_lower and not stage_exists:
                return Mock(rows=[(0,)])
            return Mock(rows=[(1,)]) # Default to exists

        elif "list" in sql_statement_lower:
            if not list_command_succeeds:
                # Simulate a list command failure
                return Mock(response="Error: Could not list files from stage.", rows=[], column_names=[])
            return Mock(response="Successfully listed files.", rows=[
                ("file1.csv", 100, "2025-01-01")], column_names=['file_name', 'size', 'last_modified']) # Simulate successful listing
        
        return Mock(rows=[]) # Generic mock for other queries


    expected_to_raise_config_error = (
        not stage_exists or
        control_table_has_errors or
        not list_command_succeeds
    )

    if expected_to_raise_config_error:
        with pytest.raises(Exception, match="Compiler Error: CONFIG error detected"):
            simulate_validate_dry_run(
                stage_exists_mock=stage_exists,
                control_table_has_errors=control_table_has_errors,
                list_command_succeeds=list_command_succeeds,
                _validate_control_table=mock_validate_control_table_func,
                _run_query=mock_run_query_func,
                _raise_compiler_error=mock_raise_compiler_error_func,
                _log=mock_log_func
            )
        # Ensure that the raise_compiler_error was called for the appropriate reason
        if not stage_exists:
            assert "External stage" in mock_raise_compiler_error_func.call_args[0][0]
        elif control_table_has_errors:
            assert "Control table contains invalid mappings" in mock_raise_compiler_error_func.call_args[0][0]
        elif not list_command_succeeds:
            assert "Could not list files from sample stage path" in mock_raise_compiler_error_func.call_args[0][0]
            
    else:
        result = simulate_validate_dry_run(
            stage_exists_mock=stage_exists,
            control_table_has_errors=control_table_has_errors,
            list_command_succeeds=list_command_succeeds,
            _validate_control_table=mock_validate_control_table_func,
            _run_query=mock_run_query_func,
            _raise_compiler_error=mock_raise_compiler_error_func,
            _log=mock_log_func
        )
        assert result['success'] is True
        assert not mock_raise_compiler_error_func.called
        assert mock_log_func.call_count >= 3 # At least 3 log messages for success path
