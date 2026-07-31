"""
Unit Tests for Edge Cases

These tests validate edge case handling in macro logic without requiring Snowflake.

Run tests:
    pytest tests/unit_tests/test_edge_cases.py -v
"""

import pytest
from hypothesis import given, settings, strategies as st, assume
from datetime import datetime
import hashlib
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
# ETag Computation Edge Cases
# ============================================================================

class TestETagEdgeCases:
    """Tests for compute_etag edge cases."""

    def test_empty_filename(self):
        """Test: Empty filename produces valid ETag."""
        result = compute_etag("", 100, "2025-01-01")
        assert len(result) == 32, "Should produce 32-char MD5 hash"

    def test_unicode_filename(self):
        """Test: Unicode characters in filename."""
        result = compute_etag("données_日本語_файл.csv", 100, "2025-01-01")
        assert len(result) == 32

    def test_special_characters_in_filename(self):
        """Test: Special characters don't break ETag."""
        special_chars = "file!@#$%^&*()[]{}|;:',.<>?`~.csv"
        result = compute_etag(special_chars, 100, "2025-01-01")
        assert len(result) == 32

    def test_very_long_filename(self):
        """Test: Very long filenames are handled."""
        long_name = "a" * 10000 + ".csv"
        result = compute_etag(long_name, 100, "2025-01-01")
        assert len(result) == 32

    def test_zero_file_size(self):
        """Test: Zero file size produces valid ETag."""
        result = compute_etag("file.csv", 0, "2025-01-01")
        assert len(result) == 32

    def test_negative_file_size(self):
        """Test: Negative file size (edge case) produces valid ETag."""
        result = compute_etag("file.csv", -1, "2025-01-01")
        assert len(result) == 32

    def test_large_file_size(self):
        """Test: Very large file sizes are handled."""
        result = compute_etag("file.csv", 10**15, "2025-01-01")  # 1 petabyte
        assert len(result) == 32

    @given(
        filename=st.text(min_size=0, max_size=500),
        file_size=st.integers(min_value=0, max_value=10**15),
        last_modified=st.datetimes().map(str)
    )
    @settings(max_examples=100, deadline=None)
    def test_etag_determinism_property(self, filename, file_size, last_modified):
        """Property: Same inputs always produce same ETag."""
        etag1 = compute_etag(filename, file_size, last_modified)
        etag2 = compute_etag(filename, file_size, last_modified)
        assert etag1 == etag2, "ETag must be deterministic"

    @given(
        filename1=st.text(min_size=1, max_size=100),
        filename2=st.text(min_size=1, max_size=100),
        file_size=st.integers(min_value=0, max_value=10**9),
        last_modified=st.datetimes().map(str)
    )
    @settings(max_examples=100, deadline=None)
    def test_different_filenames_different_etags(self, filename1, filename2, file_size, last_modified):
        """Property: Different filenames produce different ETags (usually)."""
        assume(filename1 != filename2)
        etag1 = compute_etag(filename1, file_size, last_modified)
        etag2 = compute_etag(filename2, file_size, last_modified)
        assert etag1 != etag2, "Different files should have different ETags"


# ============================================================================
# Build Merge Condition Edge Cases
# ============================================================================

class TestBuildMergeConditionEdgeCases:
    """Tests for build_merge_condition edge cases."""

    def test_single_column(self):
        """Test: Single column key."""
        result = build_merge_condition("customer_id")
        assert result == 'tgt."customer_id" = src."customer_id"'

    def test_multiple_columns(self):
        """Test: Multiple column composite key."""
        result = build_merge_condition("customer_id,order_date,product_id")
        expected = (
            'tgt."customer_id" = src."customer_id" AND '
            'tgt."order_date" = src."order_date" AND '
            'tgt."product_id" = src."product_id"'
        )
        assert result == expected

    def test_columns_with_spaces(self):
        """Test: Columns with surrounding whitespace."""
        result = build_merge_condition("  customer_id  ,  order_date  ")
        expected = 'tgt."customer_id" = src."customer_id" AND tgt."order_date" = src."order_date"'
        assert result == expected

    def test_custom_aliases(self):
        """Test: Custom source and target aliases."""
        result = build_merge_condition(
            "id",
            source_alias="source",
            target_alias="target"
        )
        assert result == 'target."id" = source."id"'

    def test_empty_columns_raises_error(self):
        """Test: Empty unique_key_columns raises error."""
        with pytest.raises(ValueError, match="required"):
            build_merge_condition("")

    def test_none_columns_raises_error(self):
        """Test: None unique_key_columns raises error."""
        with pytest.raises(ValueError, match="required"):
            build_merge_condition(None)

    def test_special_column_names(self):
        """Test: Column names with special characters."""
        # Snowflake allows quoted identifiers with special chars
        result = build_merge_condition("column-with-dashes,column_with_underscores")
        assert '"column-with-dashes"' in result
        assert '"column_with_underscores"' in result

    def test_numeric_column_names(self):
        """Test: Column names that look like numbers."""
        result = build_merge_condition("123,456")
        assert '"123"' in result
        assert '"456"' in result

    @given(
        columns=st.lists(
            st.text(alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_'),
                    min_size=1, max_size=30),
            min_size=1, max_size=10
        )
    )
    @settings(max_examples=100, deadline=None)
    def test_merge_condition_structure_property(self, columns):
        """Property: Merge condition has correct structure."""
        columns_str = ",".join(columns)
        result = build_merge_condition(columns_str)

        # Should have N-1 ANDs for N columns
        and_count = result.count(" AND ")
        assert and_count == len(columns) - 1

        # Each column should appear twice (tgt and src)
        for col in columns:
            assert result.count(f'"{col.strip()}"') == 2


# ============================================================================
# Idempotency Check Edge Cases
# ============================================================================

class TestIdempotencyEdgeCases:
    """Tests for check_idempotency edge cases."""

    def test_all_flags_false_new_file(self):
        """Test: New file with all flags false returns NEW_LOAD."""
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=False,
            last_loaded_ts=None,
            force_reload=False,
            audit_log_has_success=False
        )
        assert result == "NEW_LOAD"

    def test_force_reload_overrides_everything(self):
        """Test: force_reload=True always returns FORCE_RELOAD."""
        # Even with audit log success
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=True,
            last_loaded_ts=datetime.now(),
            force_reload=True,
            audit_log_has_success=True
        )
        assert result == "FORCE_RELOAD"

    def test_load_once_without_timestamp(self):
        """Test: load_once=True but no last_loaded_ts returns NEW_LOAD (not SKIP)."""
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=True,
            last_loaded_ts=None,  # Not yet loaded
            force_reload=False,
            audit_log_has_success=False
        )
        assert result == "NEW_LOAD"

    def test_load_once_with_timestamp(self):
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

    def test_audit_log_success_returns_skip_duplicate(self):
        """Test: Existing SUCCESS entry returns SKIP_DUPLICATE."""
        result = check_idempotency(
            file_path="@stage/file.csv",
            etag_checksum="abc123",
            load_once=False,
            last_loaded_ts=None,
            force_reload=False,
            audit_log_has_success=True
        )
        assert result == "SKIP_DUPLICATE"

    def test_precedence_order(self):
        """Test: Flags are checked in correct precedence order."""
        # force_reload > load_once > audit_log

        # Even with all other conditions true, force_reload wins
        assert check_idempotency(
            "f", "e", load_once=True, last_loaded_ts=datetime.now(),
            force_reload=True, audit_log_has_success=True
        ) == "FORCE_RELOAD"

        # Without force_reload, load_once wins
        assert check_idempotency(
            "f", "e", load_once=True, last_loaded_ts=datetime.now(),
            force_reload=False, audit_log_has_success=True
        ) == "SKIP_LOAD_ONCE"

        # Without load_once timestamp, audit_log wins
        assert check_idempotency(
            "f", "e", load_once=True, last_loaded_ts=None,
            force_reload=False, audit_log_has_success=True
        ) == "SKIP_DUPLICATE"


# ============================================================================
# Empty and Null Handling Edge Cases
# ============================================================================

class TestEmptyNullHandling:
    """Tests for handling empty strings, nulls, and edge values."""

    def test_classify_empty_error(self):
        """Test: Empty error message returns UNKNOWN."""
        assert classify_error("") == "UNKNOWN"

    def test_classify_whitespace_only(self):
        """Test: Whitespace-only error message returns UNKNOWN."""
        assert classify_error("   \n\t   ") == "UNKNOWN"

    def test_redact_empty_string(self):
        """Test: Empty string returns empty string."""
        assert redact_pii("") == ""

    def test_redact_none_like_string(self):
        """Test: String 'None' or 'null' handled correctly."""
        assert redact_pii("None") == "None"
        assert redact_pii("null") == "null"

    @given(st.text(min_size=0, max_size=1000))
    @settings(max_examples=100, deadline=None)
    def test_redact_pii_never_crashes(self, text):
        """Property: redact_pii never raises exceptions."""
        result = redact_pii(text)
        assert isinstance(result, str)


# ============================================================================
# Special Character Handling
# ============================================================================

class TestSpecialCharacterHandling:
    """Tests for handling special characters in various contexts."""

    @pytest.mark.parametrize("file_path", [
        "@stage/path with spaces/file.csv",
        "@stage/path%20encoded/file.csv",
        "@stage/path/file'with'quotes.csv",
        '@stage/path/file"with"doublequotes.csv',
        "@stage/path/file`with`backticks.csv",
        "@stage/日本語/ファイル.csv",  # Japanese
        "@stage/données/fichier.csv",  # French accents
    ])
    def test_special_chars_in_file_path(self, file_path):
        """Test: Special characters in file paths don't break idempotency check."""
        result = check_idempotency(
            file_path=file_path,
            etag_checksum="abc123",
            load_once=False,
            last_loaded_ts=None,
            force_reload=False,
            audit_log_has_success=False
        )
        assert result == "NEW_LOAD"

    @pytest.mark.parametrize("column_name", [
        "column_name",
        "COLUMN_NAME",
        "Column_Name_123",
        "123_column",
        "_underscore_prefix",
    ])
    def test_valid_column_names(self, column_name):
        """Test: Various valid column name formats."""
        result = build_merge_condition(column_name)
        assert f'"{column_name}"' in result


# ============================================================================
# Boundary Value Tests
# ============================================================================

class TestBoundaryValues:
    """Tests for boundary value conditions."""

    def test_max_int_file_size(self):
        """Test: Maximum integer file size."""
        result = compute_etag("file.csv", 2**63 - 1, "2025-01-01")
        assert len(result) == 32

    def test_very_old_timestamp(self):
        """Test: Very old timestamp in file metadata."""
        result = compute_etag("file.csv", 100, "1970-01-01 00:00:00")
        assert len(result) == 32

    def test_future_timestamp(self):
        """Test: Future timestamp in file metadata."""
        result = compute_etag("file.csv", 100, "2099-12-31 23:59:59")
        assert len(result) == 32

    def test_many_columns_in_merge(self):
        """Test: Many columns in merge condition."""
        columns = ",".join([f"col_{i}" for i in range(50)])
        result = build_merge_condition(columns)
        # Should have 49 ANDs for 50 columns
        assert result.count(" AND ") == 49

    @given(st.integers(min_value=1, max_value=100))
    @settings(max_examples=50, deadline=None)
    def test_variable_column_count(self, num_columns):
        """Property: Merge condition handles variable column counts."""
        columns = ",".join([f"col_{i}" for i in range(num_columns)])
        result = build_merge_condition(columns)
        assert result.count(" AND ") == num_columns - 1


# ============================================================================
# Collision Detection Tests
# ============================================================================

class TestCollisionDetection:
    """Tests for detecting edge cases that could cause collisions or conflicts."""

    def test_different_files_same_size_timestamp(self):
        """Test: Different filenames with same size/timestamp produce different ETags."""
        etag1 = compute_etag("file_a.csv", 1000, "2025-01-01 12:00:00")
        etag2 = compute_etag("file_b.csv", 1000, "2025-01-01 12:00:00")
        assert etag1 != etag2

    def test_same_file_different_size(self):
        """Test: Same filename with different size produces different ETag."""
        etag1 = compute_etag("file.csv", 1000, "2025-01-01 12:00:00")
        etag2 = compute_etag("file.csv", 1001, "2025-01-01 12:00:00")
        assert etag1 != etag2

    def test_same_file_different_timestamp(self):
        """Test: Same filename with different timestamp produces different ETag."""
        etag1 = compute_etag("file.csv", 1000, "2025-01-01 12:00:00")
        etag2 = compute_etag("file.csv", 1000, "2025-01-01 12:00:01")
        assert etag1 != etag2

    @given(
        file1=st.tuples(st.text(min_size=1), st.integers(min_value=0), st.text(min_size=1)),
        file2=st.tuples(st.text(min_size=1), st.integers(min_value=0), st.text(min_size=1))
    )
    @settings(max_examples=200, deadline=None)
    def test_etag_collision_resistance(self, file1, file2):
        """Property: Different file metadata produces different ETags."""
        assume(file1 != file2)  # Only test if files are actually different
        etag1 = compute_etag(file1[0], file1[1], file1[2])
        etag2 = compute_etag(file2[0], file2[1], file2[2])
        assert etag1 != etag2, f"Collision detected: {file1} and {file2} have same ETag"
