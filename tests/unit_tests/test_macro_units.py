"""
Unit Tests for dbt Macro Logic

These tests validate individual macro logic using Python implementations.
No Snowflake connection required.

Run tests:
    pytest tests/unit_tests/test_macro_units.py -v
"""

import pytest
from hypothesis import given, settings, strategies as st, assume
from datetime import datetime, timedelta
import hashlib
import re
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from conftest import (
    compute_etag,
    build_merge_condition,
    check_idempotency,
    classify_error,
    redact_pii,
)


pytestmark = pytest.mark.unit


# ============================================================================
# generate_run_id Tests
# ============================================================================

class TestGenerateRunId:
    """Tests for generate_run_id macro logic."""

    def test_run_id_format(self, generate_run_id):
        """Test: Run ID has expected format."""
        run_id = generate_run_id("test")
        # Format: prefix_YYYYMMDD_HHMMSS_unique
        parts = run_id.split("_")
        assert len(parts) >= 3, "Run ID should have at least 3 parts"
        assert parts[0] == "test", "Should start with prefix"

    def test_run_id_uniqueness(self, generate_run_id):
        """Test: Consecutive run IDs are unique."""
        ids = [generate_run_id("test") for _ in range(100)]
        assert len(ids) == len(set(ids)), "All run IDs should be unique"

    def test_run_id_with_different_prefixes(self, generate_run_id):
        """Test: Different prefixes produce different run IDs."""
        id1 = generate_run_id("dev")
        id2 = generate_run_id("prod")
        assert id1.startswith("dev_")
        assert id2.startswith("prod_")
        assert id1 != id2


# ============================================================================
# compute_etag Tests
# ============================================================================

class TestComputeEtag:
    """Tests for compute_etag macro logic."""

    def test_etag_is_32_char_md5(self):
        """Test: ETag is 32-character MD5 hash."""
        etag = compute_etag("file.csv", 1000, "2025-01-01")
        assert len(etag) == 32
        assert all(c in '0123456789abcdef' for c in etag)

    def test_etag_deterministic(self):
        """Test: Same inputs produce same ETag."""
        etag1 = compute_etag("file.csv", 1000, "2025-01-01 12:00:00")
        etag2 = compute_etag("file.csv", 1000, "2025-01-01 12:00:00")
        assert etag1 == etag2

    def test_etag_changes_with_filename(self):
        """Test: Different filename produces different ETag."""
        etag1 = compute_etag("file_a.csv", 1000, "2025-01-01")
        etag2 = compute_etag("file_b.csv", 1000, "2025-01-01")
        assert etag1 != etag2

    def test_etag_changes_with_size(self):
        """Test: Different size produces different ETag."""
        etag1 = compute_etag("file.csv", 1000, "2025-01-01")
        etag2 = compute_etag("file.csv", 2000, "2025-01-01")
        assert etag1 != etag2

    def test_etag_changes_with_timestamp(self):
        """Test: Different timestamp produces different ETag."""
        etag1 = compute_etag("file.csv", 1000, "2025-01-01 12:00:00")
        etag2 = compute_etag("file.csv", 1000, "2025-01-01 12:00:01")
        assert etag1 != etag2

    def test_etag_manual_computation(self):
        """Test: ETag matches manual MD5 computation."""
        filename = "test.csv"
        size = 500
        modified = "2025-01-15"

        expected = hashlib.md5(f"{filename}|{size}|{modified}".encode()).hexdigest()
        actual = compute_etag(filename, size, modified)

        assert actual == expected

    @given(
        filename=st.text(min_size=1, max_size=200),
        size=st.integers(min_value=0, max_value=10**12),
        modified=st.datetimes(
            min_value=datetime(2020, 1, 1),
            max_value=datetime(2030, 12, 31)
        ).map(str)
    )
    @settings(max_examples=100, deadline=None)
    def test_etag_always_valid_md5(self, filename, size, modified):
        """Property: ETag is always a valid MD5 hash."""
        etag = compute_etag(filename, size, modified)
        assert len(etag) == 32
        assert re.match(r'^[0-9a-f]{32}$', etag)


# ============================================================================
# build_merge_condition Tests
# ============================================================================

class TestBuildMergeCondition:
    """Tests for build_merge_condition macro logic."""

    def test_single_key_column(self):
        """Test: Single key column produces correct condition."""
        result = build_merge_condition("id")
        assert result == 'tgt."id" = src."id"'

    def test_two_key_columns(self):
        """Test: Two key columns joined with AND."""
        result = build_merge_condition("customer_id,order_date")
        expected = 'tgt."customer_id" = src."customer_id" AND tgt."order_date" = src."order_date"'
        assert result == expected

    def test_three_key_columns(self):
        """Test: Three key columns joined with AND."""
        result = build_merge_condition("a,b,c")
        assert result.count(" AND ") == 2
        assert 'tgt."a" = src."a"' in result
        assert 'tgt."b" = src."b"' in result
        assert 'tgt."c" = src."c"' in result

    def test_whitespace_trimmed(self):
        """Test: Whitespace around column names is trimmed."""
        result = build_merge_condition("  id  ,  name  ,  date  ")
        assert '"id"' in result
        assert '"name"' in result
        assert '"date"' in result
        # No extra spaces in column names
        assert '"  id  "' not in result

    def test_custom_aliases(self):
        """Test: Custom aliases are used correctly."""
        result = build_merge_condition("id", source_alias="s", target_alias="t")
        assert result == 't."id" = s."id"'

    def test_empty_raises_error(self):
        """Test: Empty string raises ValueError."""
        with pytest.raises(ValueError):
            build_merge_condition("")

    def test_none_raises_error(self):
        """Test: None raises ValueError."""
        with pytest.raises(ValueError):
            build_merge_condition(None)

    @given(
        columns=st.lists(
            st.text(
                alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_'),
                min_size=1,
                max_size=30
            ).filter(lambda x: x.strip()),  # Ensure non-empty after strip
            min_size=1,
            max_size=10
        )
    )
    @settings(max_examples=100, deadline=None)
    def test_column_count_matches_and_count(self, columns):
        """Property: Number of ANDs is columns - 1."""
        columns_str = ",".join(columns)
        result = build_merge_condition(columns_str)
        and_count = result.count(" AND ")
        assert and_count == len(columns) - 1


# ============================================================================
# check_idempotency Tests
# ============================================================================

class TestCheckIdempotency:
    """Tests for check_idempotency macro logic."""

    def test_new_file_returns_new_load(self):
        """Test: New file returns NEW_LOAD."""
        result = check_idempotency(
            file_path="@stage/new_file.csv",
            etag_checksum="abc123",
            load_once=False,
            last_loaded_ts=None,
            force_reload=False,
            audit_log_has_success=False
        )
        assert result == "NEW_LOAD"

    def test_force_reload_always_wins(self):
        """Test: force_reload=True always returns FORCE_RELOAD."""
        # Even with existing success in audit log
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=True,
            last_loaded_ts=datetime.now(),
            force_reload=True,
            audit_log_has_success=True
        )
        assert result == "FORCE_RELOAD"

    def test_load_once_with_timestamp_skips(self):
        """Test: load_once=True with last_loaded_ts returns SKIP_LOAD_ONCE."""
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=True,
            last_loaded_ts=datetime(2025, 1, 1),
            force_reload=False,
            audit_log_has_success=False
        )
        assert result == "SKIP_LOAD_ONCE"

    def test_load_once_without_timestamp_loads(self):
        """Test: load_once=True without last_loaded_ts returns NEW_LOAD."""
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=True,
            last_loaded_ts=None,
            force_reload=False,
            audit_log_has_success=False
        )
        assert result == "NEW_LOAD"

    def test_existing_success_skips(self):
        """Test: Existing SUCCESS in audit log returns SKIP_DUPLICATE."""
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=False,
            last_loaded_ts=None,
            force_reload=False,
            audit_log_has_success=True
        )
        assert result == "SKIP_DUPLICATE"

    def test_precedence_force_reload_over_load_once(self):
        """Test: force_reload takes precedence over load_once."""
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=True,
            last_loaded_ts=datetime.now(),
            force_reload=True,
            audit_log_has_success=False
        )
        assert result == "FORCE_RELOAD"

    def test_precedence_load_once_over_audit_log(self):
        """Test: load_once takes precedence over audit log check."""
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=True,
            last_loaded_ts=datetime.now(),
            force_reload=False,
            audit_log_has_success=True
        )
        assert result == "SKIP_LOAD_ONCE"

    @given(
        force=st.booleans(),
        load_once=st.booleans(),
        has_ts=st.booleans(),
        has_success=st.booleans()
    )
    @settings(max_examples=100, deadline=None)
    def test_always_returns_valid_decision(self, force, load_once, has_ts, has_success):
        """Property: Always returns a valid decision."""
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=load_once,
            last_loaded_ts=datetime.now() if has_ts else None,
            force_reload=force,
            audit_log_has_success=has_success
        )
        valid_decisions = {"FORCE_RELOAD", "SKIP_LOAD_ONCE", "SKIP_DUPLICATE", "NEW_LOAD"}
        assert result in valid_decisions


# ============================================================================
# classify_error Tests
# ============================================================================

class TestClassifyError:
    """Tests for classify_error macro logic."""

    @pytest.mark.parametrize("keyword,expected_type", [
        ("credentials", "CONFIG"),
        ("storage integration", "CONFIG"),
        ("external stage", "CONFIG"),
        ("control table schema", "CONFIG"),
        ("invalid load_mode", "VALIDATION"),
        ("invalid file_format", "VALIDATION"),
        ("duplicate mapping", "VALIDATION"),
        ("empty source_file_pattern", "VALIDATION"),
        ("empty target_table_name", "VALIDATION"),
        ("network timeout", "RUNTIME"),
        ("transient", "RUNTIME"),
        ("temporary permission", "RUNTIME"),
        ("stage listing failed", "RUNTIME"),
        ("schema mismatch", "DATA"),
        ("incompatible types", "DATA"),
        ("constraint violation", "DATA"),
        ("data type conversion", "DATA"),
    ])
    def test_keyword_classification(self, keyword, expected_type):
        """Test: Keywords are classified correctly."""
        error_msg = f"Error: {keyword} detected in operation"
        result = classify_error(error_msg)
        assert result == expected_type, f"'{keyword}' should map to {expected_type}"

    def test_case_insensitivity(self):
        """Test: Classification is case-insensitive."""
        assert classify_error("NETWORK TIMEOUT") == "RUNTIME"
        assert classify_error("network timeout") == "RUNTIME"
        assert classify_error("Network Timeout") == "RUNTIME"

    def test_unknown_fallback(self):
        """Test: Unrecognized errors return UNKNOWN."""
        assert classify_error("Something unexpected happened") == "UNKNOWN"
        assert classify_error("") == "UNKNOWN"
        assert classify_error("random error message") == "UNKNOWN"

    def test_malformed_file_classification(self):
        """Test: Malformed file errors need format specifier."""
        # Just "malformed" alone is not enough
        assert classify_error("malformed data") == "UNKNOWN"
        # Needs CSV, JSON, or Parquet
        assert classify_error("malformed CSV file") == "DATA"
        assert classify_error("malformed JSON record") == "DATA"
        assert classify_error("malformed Parquet block") == "DATA"

    def test_compound_conditions(self):
        """Test: Compound conditions (AND logic) work correctly."""
        # "permission" AND "grant" required for CONFIG
        assert classify_error("permission denied") == "UNKNOWN"
        assert classify_error("grant access") == "UNKNOWN"
        assert classify_error("permission denied, grant required") == "CONFIG"

        # "warehouse" AND "provisioning" for RUNTIME
        assert classify_error("warehouse error") == "UNKNOWN"
        assert classify_error("provisioning delay") == "UNKNOWN"
        assert classify_error("warehouse is provisioning") == "RUNTIME"

        # "unique_key_columns" AND "incremental" for VALIDATION
        assert classify_error("unique_key_columns missing") == "UNKNOWN"
        assert classify_error("incremental load failed") == "UNKNOWN"
        assert classify_error("incremental load requires unique_key_columns") == "VALIDATION"


# ============================================================================
# redact_pii Tests
# ============================================================================

class TestRedactPii:
    """Tests for redact_pii macro logic."""

    def test_email_redaction(self):
        """Test: Email addresses are redacted."""
        text = "User email: john.doe@example.com failed"
        result = redact_pii(text)
        assert "john.doe@example.com" not in result
        assert "[EMAIL_REDACTED]" in result

    def test_ssn_redaction(self):
        """Test: SSN patterns are redacted."""
        text = "SSN 123-45-6789 found"
        result = redact_pii(text)
        assert "123-45-6789" not in result
        assert "[SSN_REDACTED]" in result

    def test_credit_card_redaction_with_dashes(self):
        """Test: Credit card with dashes is redacted."""
        text = "Card: 1234-5678-9012-3456"
        result = redact_pii(text)
        assert "1234-5678-9012-3456" not in result
        assert "[CC_REDACTED]" in result

    def test_credit_card_redaction_with_spaces(self):
        """Test: Credit card with spaces is redacted."""
        text = "Card: 1234 5678 9012 3456"
        result = redact_pii(text)
        assert "[CC_REDACTED]" in result

    def test_credit_card_redaction_no_separators(self):
        """Test: Credit card without separators is redacted."""
        text = "Card: 1234567890123456"
        result = redact_pii(text)
        assert "[CC_REDACTED]" in result

    def test_ip_address_redaction(self):
        """Test: IP addresses are redacted."""
        text = "Connection from 192.168.1.100 failed"
        result = redact_pii(text)
        assert "192.168.1.100" not in result
        assert "[IP_REDACTED]" in result

    def test_multiple_pii_types(self):
        """Test: Multiple PII types in same message."""
        text = "User john@test.com from 10.0.0.1 with SSN 111-22-3333"
        result = redact_pii(text)
        assert "[EMAIL_REDACTED]" in result
        assert "[IP_REDACTED]" in result
        assert "[SSN_REDACTED]" in result

    def test_non_pii_preserved(self):
        """Test: Non-PII text is preserved."""
        text = "Simple error without sensitive data"
        result = redact_pii(text)
        assert result == text

    def test_partial_matches_not_redacted(self):
        """Test: Partial matches should not be over-redacted."""
        # Numbers that look like but aren't SSNs
        text = "Error code 12345678 occurred"
        result = redact_pii(text)
        # Should not redact (not SSN format)
        assert "12345678" in result

    @given(st.emails())
    @settings(max_examples=50, deadline=None)
    def test_property_all_emails_redacted(self, email):
        """Property: All valid emails are redacted."""
        text = f"Contact {email} for help"
        result = redact_pii(text)
        # Either email is redacted or placeholder exists
        assert email not in result or "[EMAIL_REDACTED]" in result
