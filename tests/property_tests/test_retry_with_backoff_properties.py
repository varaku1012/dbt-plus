"""
Property-Based Tests for Retry With Backoff Macro

These tests validate the logic of the retry_with_backoff macro, simulating different
sequences of success, failure, and error types.

Requires: pytest, hypothesis

Installation:
    pip install pytest hypothesis

Run tests:
    pytest tests/property_tests/test_retry_with_backoff_properties.py -v
"""

import pytest
from hypothesis import given, settings, strategies as st
from unittest.mock import Mock, call
import time

# Mock classify_error for Python simulation
def mock_classify_error(error_message):
    error_message_lower = error_message.lower()
    if "config error" in error_message_lower:
        return "CONFIG"
    elif "validation error" in error_message_lower:
        return "VALIDATION"
    elif "runtime error" in error_message_lower or "network timeout" in error_message_lower:
        return "RUNTIME"
    elif "data error" in error_message_lower or "schema mismatch" in error_message_lower:
        return "DATA"
    return "UNKNOWN"

# Mock the dbt_utils.try_call_macro equivalent for Python simulation
# This will return a dictionary with 'success', 'result', and 'error' keys
def mock_try_call_macro(callable_func, *args, **kwargs):
    try:
        result = callable_func(*args, **kwargs)
        return {'success': True, 'result': result}
    except Exception as e:
        return {'success': False, 'error': str(e)}

# Mock dbt's log function
def mock_log(message, info=True):
    # In a real test scenario, you might capture these logs to verify output
    pass

# Mock dbt's adapter.sleep
def mock_sleep(seconds):
    # In a real test, you might assert that sleep was called with correct times
    pass

# Mock dbt's exceptions.raise_compiler_error
def mock_raise_compiler_error(message):
    raise Exception(f"Compiler Error: {message}")

# Simulate the retry_with_backoff macro's core logic in Python
def simulate_retry_with_backoff(
    callable_func,
    max_retries=3,
    initial_backoff_seconds=5,
    _classify_error=mock_classify_error,
    _log=mock_log,
    _sleep=mock_sleep,
    _raise_compiler_error=mock_raise_compiler_error
):
    current_attempt = 0
    succeeded = False
    result_value = None
    error_message = None
    error_type = None

    for i in range(max_retries + 1):
        current_attempt = i + 1
        backoff_seconds = initial_backoff_seconds * (2 ** i)

        if current_attempt > 1:
            _log(f"Retrying... Attempt {current_attempt} after {backoff_seconds} seconds.", info=True)
            _sleep(backoff_seconds)

        try_result = mock_try_call_macro(callable_func)

        if try_result['success']:
            succeeded = True
            result_value = try_result['result']
            _log(f"Operation succeeded on attempt {current_attempt}", info=True)
            break
        else:
            error_message = try_result['error']
            error_type = _classify_error(error_message)

            _log(f"Operation failed on attempt {current_attempt} with error: {error_message}", info=True)
            _log(f"Error type classified as: {error_type}", info=True)

            if error_type == 'CONFIG':
                _raise_compiler_error(f"CONFIG error: {error_message}")
            elif error_type == 'RUNTIME' and current_attempt <= max_retries:
                _log(f"Identified as RUNTIME error. Retrying...", info=True)
            else:
                _log(f"Operation failed, no more retries or error type does not warrant retry.", info=True)
                break
    
    if not succeeded:
        _log(f"Operation ultimately failed after {max_retries} retries.", info=True)
        return {'success': False, 'error': error_message, 'error_type': error_type}
    else:
        return {'success': True, 'result': result_value}


# =============================================================================
# Hypothesis Strategies
# ============================================================================

# Strategy for generating sequences of callable outcomes
@st.composite
def callable_outcome_sequences(draw, min_attempts=1, max_attempts=5):
    # A callable can either succeed directly, or fail and then potentially succeed
    # For simplicity, let's define an outcome as {'type': 'success', 'value': 'some_result'}
    # or {'type': 'failure', 'error_message': 'some_error_message', 'error_type': 'RUNTIME/CONFIG/DATA/VALIDATION/UNKNOWN'}

    error_messages = st.text(min_size=5, max_size=50, alphabet=st.characters(blacklist_characters='\n'))
    error_types = st.sampled_from(["RUNTIME", "CONFIG", "DATA", "VALIDATION", "UNKNOWN"])
    results = st.text(min_size=1, max_size=20)

    # Strategy for a single attempt's outcome
    single_outcome_strategy = st.one_of(
        st.builds(lambda r: {'type': 'success', 'result': r}, results),
        st.builds(lambda em, et: {'type': 'failure', 'error_message': em, 'error_type': et}, error_messages, error_types)
    )

    # Strategy for a sequence of outcomes. The first success stops the sequence.
    outcomes = draw(st.lists(single_outcome_strategy, min_size=min_attempts, max_size=max_attempts))

    # Ensure the sequence eventually terminates (either success or max failures)
    # If the last outcome is a failure, and it's a RUNTIME error, we might expect a retry.
    # We will simulate callable_func to reflect this sequence.
    return outcomes


# =============================================================================
# Property Tests
# ============================================================================

@given(outcome_sequence=callable_outcome_sequences())
@settings(max_examples=100, deadline=None)
def test_property_retry_with_backoff_logic(outcome_sequence):
    """
    **Feature: dbt-adls-snowflake-loader, Property: RUNTIME error retry logic**
    **Validates: Requirements 8.3, 16.4**
    
    Property: The retry_with_backoff macro should correctly handle retries for RUNTIME errors
    with exponential backoff, fail immediately for CONFIG errors, and not retry for
    VALIDATION/DATA/UNKNOWN errors.
    
    Test Strategy:
    1. Generate sequences of callable outcomes (success, various error types)
    2. Simulate the retry_with_backoff macro
    3. Assert the final outcome and retry attempts based on the sequence
    """
    mock_log_func = Mock()
    mock_sleep_func = Mock()
    mock_raise_compiler_error_func = Mock()

    # Create a callable that returns results from the sequence
    call_count = 0
    def mock_callable():
        nonlocal call_count
        if call_count >= len(outcome_sequence):
            # This should ideally not happen if outcome_sequence is well-designed
            # for a fixed number of retries, but a fallback is good.
            raise Exception("Callable called more times than sequence has outcomes.")
        
        outcome = outcome_sequence[call_count]
        call_count += 1

        if outcome['type'] == 'success':
            return outcome['result']
        else:
            # We need to raise an exception that will be caught by mock_try_call_macro
            # and whose message can be classified by mock_classify_error.
            # So, we embed the error_type into the message for mock_classify_error to pick up.
            raise Exception(f"{outcome['error_type']} Error: {outcome['error_message']}")

    # Classify error needs to be adjusted to pick up the injected error_type
    def test_classify_error(error_message):
        if "CONFIG Error:" in error_message:
            return "CONFIG"
        elif "VALIDATION Error:" in error_message:
            return "VALIDATION"
        elif "RUNTIME Error:" in error_message:
            return "RUNTIME"
        elif "DATA Error:" in error_message:
            return "DATA"
        return "UNKNOWN"


    expected_attempts = 0
    expected_success = False
    expected_result = None
    expected_error = None
    expected_error_type = None

    try:
        result = simulate_retry_with_backoff(
            mock_callable,
            max_retries=3,
            initial_backoff_seconds=5,
            _classify_error=test_classify_error,
            _log=mock_log_func,
            _sleep=mock_sleep_func,
            _raise_compiler_error=mock_raise_compiler_error_func
        )
        # If a CONFIG error was expected, and raise_compiler_error was called,
        # the simulation above will raise an exception.
        # So if we reach here, no CONFIG error led to a raise.
        expected_success = result['success']
        if expected_success:
            expected_result = result['result']
        else:
            expected_error = result['error']
            expected_error_type = result['error_type']

    except Exception as e: # Catch CONFIG errors that should raise immediately
        expected_error_message = None
        for outcome in outcome_sequence:
            if outcome['type'] == 'failure' and outcome['error_type'] == 'CONFIG':
                expected_error_message = outcome['error_message']
                break
        
        assert "Compiler Error: CONFIG error:" in str(e)
        assert expected_error_message in str(e)
        return # Test passes for CONFIG error raising


    actual_sleep_calls = mock_sleep_func.call_count
    
    # Analyze the outcome_sequence to determine expected behavior
    first_config_error_index = -1
    first_non_runtime_error_index = -1
    first_success_index = -1
    
    for idx, outcome in enumerate(outcome_sequence):
        if outcome['type'] == 'failure' and outcome['error_type'] == 'CONFIG':
            first_config_error_index = idx
            break
        if outcome['type'] == 'failure' and outcome['error_type'] != 'RUNTIME':
            first_non_runtime_error_index = idx
            break
        if outcome['type'] == 'success':
            first_success_index = idx
            break

    if first_config_error_index != -1:
        # CONFIG error should raise immediately on its attempt
        assert mock_raise_compiler_error_func.called
        assert mock_raise_compiler_error_func.call_args[0][0].startswith("CONFIG error:")
        # The test should have returned already if a CONFIG error was raised.
        # This branch ensures the prior exception handling was correct.
        pytest.fail("CONFIG error should have raised an exception and exited earlier.")

    elif first_success_index != -1:
        # Should succeed on the first attempt if it's successful
        # Or after some RUNTIME retries leading to success
        actual_attempts_made = call_count
        assert actual_attempts_made == first_success_index + 1
        assert expected_success is True
        assert expected_result == outcome_sequence[first_success_index]['result']
        # Number of sleep calls should be (attempts_made - 1)
        assert actual_sleep_calls == first_success_index

    elif first_non_runtime_error_index != -1:
        # Non-RUNTIME errors (VALIDATION, DATA, UNKNOWN) should not be retried
        actual_attempts_made = call_count
        assert actual_attempts_made == first_non_runtime_error_index + 1
        assert expected_success is False
        assert expected_error_type == outcome_sequence[first_non_runtime_error_index]['error_type']
        assert expected_error == f"{outcome_sequence[first_non_runtime_error_index]['error_type']} Error: {outcome_sequence[first_non_runtime_error_index]['error_message']}"
        assert actual_sleep_calls == 0 # No retries means no sleeps

    else: # All failures were RUNTIME errors, or sequence was all failures without specific types
        # Check if all attempts were failures
        num_runtime_failures = 0
        for outcome in outcome_sequence:
            if outcome['type'] == 'failure' and outcome['error_type'] == 'RUNTIME':
                num_runtime_failures += 1
        
        # If all outcomes were RUNTIME failures up to max_retries + 1 (total attempts)
        max_possible_attempts = max_retries + 1
        actual_attempts_made = min(len(outcome_sequence), max_possible_attempts)

        assert call_count == actual_attempts_made

        if num_runtime_failures >= max_possible_attempts or len(outcome_sequence) == max_possible_attempts:
            # Should have exhausted retries
            assert expected_success is False
            assert expected_error_type == "RUNTIME"
            # Sleep calls should be exactly max_retries (for max_retries+1 attempts)
            assert actual_sleep_calls == max_retries
        else:
            # This case means the sequence was shorter than max_possible_attempts,
            # but still ended in RUNTIME failure.
            assert expected_success is False
            assert expected_error_type == "RUNTIME"
            assert actual_sleep_calls == num_runtime_failures - (1 if num_runtime_failures > 0 else 0)
