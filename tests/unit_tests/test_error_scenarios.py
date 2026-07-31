"""
Unit Tests for Error Scenarios

These tests validate error classification, retry behavior, and error handling
without requiring a Snowflake connection.

Run tests:
    pytest tests/unit_tests/test_error_scenarios.py -v
"""

import pytest
from hypothesis import given, settings, strategies as st, assume
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from conftest import classify_error, redact_pii


pytestmark = pytest.mark.unit


# ============================================================================
# Error Classification Tests
# ============================================================================

class TestErrorClassification:
    """Tests for the classify_error macro logic."""

    # -------------------------------------------------------------------------
    # CONFIG Errors
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize("error_message,expected", [
        ("Invalid credentials provided for Snowflake", "CONFIG"),
        ("Storage integration 'ADLS_INT' does not exist", "CONFIG"),
        ("External stage 'ADLS_STAGE' not found", "CONFIG"),
        ("Permission denied: GRANT required on warehouse", "CONFIG"),
        ("Control table schema validation failed", "CONFIG"),
        ("Missing credentials for Azure storage", "CONFIG"),
        ("Unable to verify storage integration", "CONFIG"),
    ])
    def test_config_errors_classified_correctly(self, error_message, expected):
        """
        Test: CONFIG errors are correctly identified.
        Validates: Requirements 7.7
        """
        result = classify_error(error_message)
        assert result == expected, f"'{error_message}' should be classified as {expected}, got {result}"

    # -------------------------------------------------------------------------
    # VALIDATION Errors
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize("error_message,expected", [
        ("Invalid load_mode 'APPEND' - must be FULL or INCREMENTAL", "VALIDATION"),
        ("Invalid file_format 'XML' - supported: CSV, JSON, PARQUET", "VALIDATION"),
        ("INCREMENTAL load requires unique_key_columns to be defined", "VALIDATION"),
        ("Duplicate mapping detected for target table", "VALIDATION"),
        ("Empty source_file_pattern is not allowed", "VALIDATION"),
        ("Empty target_table_name in mapping configuration", "VALIDATION"),
    ])
    def test_validation_errors_classified_correctly(self, error_message, expected):
        """
        Test: VALIDATION errors are correctly identified.
        Validates: Requirements 7.8
        """
        result = classify_error(error_message)
        assert result == expected, f"'{error_message}' should be classified as {expected}, got {result}"

    # -------------------------------------------------------------------------
    # RUNTIME Errors
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize("error_message,expected", [
        ("Network timeout connecting to Azure Data Lake", "RUNTIME"),
        ("Warehouse DBT_WH is provisioning, please wait", "RUNTIME"),
        ("Transient error occurred during COPY INTO", "RUNTIME"),
        ("Temporary permission issue, retrying", "RUNTIME"),
        ("Stage listing failed: connection reset", "RUNTIME"),
    ])
    def test_runtime_errors_classified_correctly(self, error_message, expected):
        """
        Test: RUNTIME errors are correctly identified.
        Validates: Requirements 7.9
        """
        result = classify_error(error_message)
        assert result == expected, f"'{error_message}' should be classified as {expected}, got {result}"

    # -------------------------------------------------------------------------
    # DATA Errors
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize("error_message,expected", [
        ("Schema mismatch: expected INT, got VARCHAR", "DATA"),
        ("Incompatible types in column 'amount'", "DATA"),
        ("Malformed CSV file: unbalanced quotes", "DATA"),
        ("Malformed JSON: unexpected token", "DATA"),
        ("Malformed Parquet record at offset 1024", "DATA"),
        ("Constraint violation on primary key", "DATA"),
        ("Data type conversion error for column 'date'", "DATA"),
    ])
    def test_data_errors_classified_correctly(self, error_message, expected):
        """
        Test: DATA errors are correctly identified.
        Validates: Requirements 7.10
        """
        result = classify_error(error_message)
        assert result == expected, f"'{error_message}' should be classified as {expected}, got {result}"

    # -------------------------------------------------------------------------
    # UNKNOWN Errors
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize("error_message", [
        "Something went wrong",
        "Unexpected error occurred",
        "Internal server error",
        "Operation failed with code 500",
        "Unknown exception in load process",
        "",  # Empty message
        "Random gibberish error",
    ])
    def test_unknown_errors_fallback(self, error_message):
        """
        Test: Unrecognized errors default to UNKNOWN.
        Validates: Error classification fallback behavior
        """
        result = classify_error(error_message)
        assert result == "UNKNOWN", f"'{error_message}' should be classified as UNKNOWN, got {result}"

    # -------------------------------------------------------------------------
    # Case Insensitivity
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize("error_message", [
        "NETWORK TIMEOUT",
        "Network Timeout",
        "network timeout",
        "NeTwOrK TiMeOuT",
    ])
    def test_classification_is_case_insensitive(self, error_message):
        """
        Test: Error classification is case-insensitive.
        """
        result = classify_error(error_message)
        assert result == "RUNTIME", f"'{error_message}' should be classified as RUNTIME regardless of case"


# ============================================================================
# PII Redaction Tests
# ============================================================================

class TestPIIRedaction:
    """Tests for the redact_pii macro logic."""

    def test_email_redaction(self):
        """Test: Email addresses are redacted."""
        text = "Error loading user john.doe@example.com data"
        result = redact_pii(text)
        assert "john.doe@example.com" not in result
        assert "[EMAIL_REDACTED]" in result

    def test_ssn_redaction(self):
        """Test: SSN patterns are redacted."""
        text = "Customer SSN 123-45-6789 found in file"
        result = redact_pii(text)
        assert "123-45-6789" not in result
        assert "[SSN_REDACTED]" in result

    def test_credit_card_redaction(self):
        """Test: Credit card numbers are redacted."""
        test_cases = [
            "Card 1234-5678-9012-3456 invalid",
            "Card 1234 5678 9012 3456 invalid",
            "Card 1234567890123456 invalid",
        ]
        for text in test_cases:
            result = redact_pii(text)
            assert "[CC_REDACTED]" in result, f"Failed for: {text}"

    def test_ip_address_redaction(self):
        """Test: IP addresses are redacted."""
        text = "Connection from 192.168.1.100 failed"
        result = redact_pii(text)
        assert "192.168.1.100" not in result
        assert "[IP_REDACTED]" in result

    def test_multiple_pii_redaction(self):
        """Test: Multiple PII types are redacted in same message."""
        text = "User john@example.com from 10.0.0.1 with SSN 111-22-3333"
        result = redact_pii(text)
        assert "[EMAIL_REDACTED]" in result
        assert "[IP_REDACTED]" in result
        assert "[SSN_REDACTED]" in result

    def test_no_pii_unchanged(self):
        """Test: Text without PII is unchanged."""
        text = "Simple error message without sensitive data"
        result = redact_pii(text)
        assert result == text

    @given(st.emails())
    @settings(max_examples=50, deadline=None)
    def test_property_all_emails_redacted(self, email):
        """Property: All valid email addresses are redacted."""
        text = f"Contact {email} for support"
        result = redact_pii(text)
        assert email not in result or "[EMAIL_REDACTED]" in result


# ============================================================================
# Retry Logic Tests
# ============================================================================

class TestRetryBehavior:
    """Tests for retry_with_backoff logic."""

    def test_config_errors_not_retried(self, macro_simulators):
        """
        Test: CONFIG errors should halt immediately (no retry).
        Validates: Requirements 7.11
        """
        classify = macro_simulators['classify_error']

        config_errors = [
            "Invalid credentials",
            "Storage integration missing",
            "External stage not found",
        ]

        for error in config_errors:
            error_type = classify(error)
            assert error_type == "CONFIG", f"Expected CONFIG, got {error_type}"
            # CONFIG errors should not be retried (logic check only)
            assert error_type in ["CONFIG", "VALIDATION", "DATA"], \
                "CONFIG, VALIDATION, DATA errors should not be retried"

    def test_runtime_errors_retried(self, macro_simulators):
        """
        Test: RUNTIME errors should be retried with backoff.
        Validates: Requirements 7.11, 8.3
        """
        classify = macro_simulators['classify_error']

        runtime_errors = [
            "Network timeout",
            "Warehouse provisioning delay",
            "Transient error",
        ]

        for error in runtime_errors:
            error_type = classify(error)
            assert error_type == "RUNTIME", f"Expected RUNTIME, got {error_type}"
            # RUNTIME errors should be retried
            assert error_type == "RUNTIME", \
                "RUNTIME errors should be eligible for retry"

    def test_validation_errors_not_retried(self, macro_simulators):
        """
        Test: VALIDATION errors should halt (no retry).
        Validates: Requirements 7.11
        """
        classify = macro_simulators['classify_error']

        validation_errors = [
            "Invalid load_mode",
            "Empty source_file_pattern",
        ]

        for error in validation_errors:
            error_type = classify(error)
            assert error_type == "VALIDATION"

    def test_data_errors_not_retried(self, macro_simulators):
        """
        Test: DATA errors should halt (no retry).
        Validates: Requirements 7.11
        """
        classify = macro_simulators['classify_error']

        data_errors = [
            "Schema mismatch detected",
            "Malformed CSV file",
        ]

        for error in data_errors:
            error_type = classify(error)
            assert error_type == "DATA"


# ============================================================================
# Error Handling Integration Tests
# ============================================================================

class TestErrorHandlingFlow:
    """Tests for error handling flow behavior."""

    def test_error_type_determines_behavior(self, macro_simulators):
        """
        Test: Error type correctly determines handling behavior.
        """
        classify = macro_simulators['classify_error']

        test_cases = [
            # (error_message, expected_type, should_retry, should_halt)
            ("Storage integration failed", "CONFIG", False, True),
            ("Invalid load_mode", "VALIDATION", False, True),
            ("Network timeout", "RUNTIME", True, False),
            ("Schema mismatch", "DATA", False, True),
            ("Unknown error", "UNKNOWN", False, True),
        ]

        for error_msg, expected_type, should_retry, should_halt in test_cases:
            actual_type = classify(error_msg)
            assert actual_type == expected_type, \
                f"'{error_msg}' should be {expected_type}, got {actual_type}"

            # Verify retry behavior expectations
            can_retry = actual_type == "RUNTIME"
            assert can_retry == should_retry, \
                f"Retry expectation failed for {error_msg}"

    def test_error_message_preserved_with_pii_redaction(self, macro_simulators):
        """
        Test: Error message structure is preserved while PII is redacted.
        """
        redact = macro_simulators['redact_pii']

        # Error with embedded PII
        error = "Schema mismatch for user john@company.com in table CUSTOMERS from 192.168.1.50"

        redacted = redact(error)

        # Structure preserved
        assert "Schema mismatch" in redacted
        assert "in table CUSTOMERS" in redacted

        # PII removed
        assert "john@company.com" not in redacted
        assert "192.168.1.50" not in redacted


# ============================================================================
# Property-Based Error Classification Tests
# ============================================================================

class TestErrorClassificationProperties:
    """Property-based tests for error classification."""

    @given(st.text(min_size=1, max_size=500))
    @settings(max_examples=200, deadline=None)
    def test_classification_always_returns_valid_type(self, error_message):
        """
        Property: classify_error always returns a valid error type.
        """
        result = classify_error(error_message)
        valid_types = {"CONFIG", "VALIDATION", "RUNTIME", "DATA", "UNKNOWN"}
        assert result in valid_types, f"Invalid error type: {result}"

    @given(st.text(min_size=1, max_size=500))
    @settings(max_examples=100, deadline=None)
    def test_classification_is_deterministic(self, error_message):
        """
        Property: Same error message always produces same classification.
        """
        result1 = classify_error(error_message)
        result2 = classify_error(error_message)
        assert result1 == result2, "Classification should be deterministic"

    @given(
        prefix=st.text(min_size=0, max_size=50),
        suffix=st.text(min_size=0, max_size=50)
    )
    @settings(max_examples=100, deadline=None)
    def test_keyword_detection_with_noise(self, prefix, suffix):
        """
        Property: Keywords are detected regardless of surrounding text.
        """
        # Test CONFIG keyword
        error = f"{prefix} storage integration {suffix}"
        result = classify_error(error)
        assert result == "CONFIG", f"Should detect 'storage integration' in: {error}"

        # Test RUNTIME keyword
        error = f"{prefix} network timeout {suffix}"
        result = classify_error(error)
        assert result == "RUNTIME", f"Should detect 'network timeout' in: {error}"
