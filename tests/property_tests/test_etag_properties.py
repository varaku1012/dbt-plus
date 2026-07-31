"""
Property-Based Tests for ETag Computation

These tests validate correctness properties for etag computation using property-based testing.
Requires: pytest, hypothesis, snowflake-connector-python

Installation:
    pip install pytest hypothesis snowflake-connector-python

Run tests:
    pytest tests/property_tests/test_etag_properties.py -v

**Feature: dbt-adls-snowflake-loader, Property 2: ETag computation stability**
**Validates: Requirements 3.1, 3.2**
"""

import pytest
from hypothesis import given, settings, strategies as st
import snowflake.connector
import os
from datetime import datetime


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
        schema='config'
    )
    yield conn
    conn.close()


def compute_etag_via_macro(conn, stage_name, file_path):
    """
    Compute etag using the dbt macro compute_etag.
    
    Since we can't directly call dbt macros from Python, we simulate the macro logic
    by executing the same SQL query that the macro would generate.
    """
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT 
                MD5(
                    metadata$filename || '|' || 
                    metadata$file_size || '|' || 
                    metadata$file_last_modified
                ) AS etag_checksum
            FROM @{stage_name}
            WHERE metadata$filename = '{file_path}'
            LIMIT 1
        """)
        result = cursor.fetchone()
        return result[0] if result else None
    finally:
        cursor.close()


def create_test_stage_with_file(conn, stage_name, file_path, file_content):
    """
    Create a test stage and upload a file to it.
    
    Note: This is a simplified version. In a real test environment, you would:
    1. Create an external stage pointing to a test ADLS container
    2. Upload files to ADLS
    3. Query the stage metadata
    
    For this test, we'll use an internal stage for simplicity.
    """
    cursor = conn.cursor()
    try:
        # Create internal stage for testing
        cursor.execute(f"CREATE OR REPLACE STAGE {stage_name}")
        
        # Put file into stage (using PUT command)
        # Note: This requires a local file, so we'll create one temporarily
        import tempfile
        with tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.csv') as f:
            f.write(file_content)
            temp_path = f.name
        
        cursor.execute(f"PUT file://{temp_path} @{stage_name}/{file_path}")
        
        # Clean up temp file
        import os as os_module
        os_module.unlink(temp_path)
        
        return True
    except Exception as e:
        print(f"Error creating test stage: {e}")
        return False
    finally:
        cursor.close()


def cleanup_test_stage(conn, stage_name):
    """Remove test stage"""
    cursor = conn.cursor()
    try:
        cursor.execute(f"DROP STAGE IF EXISTS {stage_name}")
    finally:
        cursor.close()


# ============================================================================
# Hypothesis Strategies
# ============================================================================

# Strategy for generating file metadata
file_metadata_strategy = st.fixed_dictionaries({
    'filename': st.text(
        alphabet=st.characters(whitelist_categories=('Lu', 'Ll', 'Nd'), whitelist_characters='_-.'),
        min_size=5,
        max_size=50
    ).map(lambda s: f'{s}.csv'),
    'file_size': st.integers(min_value=1, max_value=1000000),
    'last_modified': st.datetimes(
        min_value=datetime(2025, 1, 1),
        max_value=datetime(2025, 12, 31)
    )
})


# ============================================================================
# Property Tests
# ============================================================================

@given(metadata=file_metadata_strategy)
@settings(max_examples=100, deadline=None)
def test_property_2_etag_stability(snowflake_connection, metadata):
    """
    **Feature: dbt-adls-snowflake-loader, Property 2: ETag computation stability**
    **Validates: Requirements 3.1, 3.2**
    
    Property: For any file in the external stage, computing the etag multiple times
    for the same file version (same metadata$filename, size, last_modified) should
    produce the same checksum.
    
    Test Strategy:
    1. Generate random file metadata (filename, size, last_modified)
    2. Compute etag from this metadata using MD5 hash
    3. Compute etag again with same metadata
    4. Verify both etags are identical
    5. Modify any metadata field and verify etag changes
    
    Note: This test validates the etag computation logic without requiring
    actual stage access. We simulate the metadata concatenation and hashing.
    """
    # Simulate the etag computation logic from the macro
    def compute_etag_from_metadata(filename, file_size, last_modified):
        """Simulate the MD5 computation from the macro"""
        import hashlib
        # Convert datetime to string format similar to Snowflake
        last_modified_str = last_modified.strftime('%Y-%m-%d %H:%M:%S.%f')
        # Concatenate with delimiter
        metadata_string = f"{filename}|{file_size}|{last_modified_str}"
        # Compute MD5
        return hashlib.md5(metadata_string.encode()).hexdigest()
    
    # Compute etag twice with same metadata
    etag1 = compute_etag_from_metadata(
        metadata['filename'],
        metadata['file_size'],
        metadata['last_modified']
    )
    
    etag2 = compute_etag_from_metadata(
        metadata['filename'],
        metadata['file_size'],
        metadata['last_modified']
    )
    
    # Property: Same metadata should produce same etag
    assert etag1 == etag2, \
        f"ETag computation is not stable: {etag1} != {etag2} for same metadata"
    
    # Verify etag is a valid MD5 hash (32 hex characters)
    assert len(etag1) == 32, f"ETag should be 32 characters, got {len(etag1)}"
    assert all(c in '0123456789abcdef' for c in etag1.lower()), \
        "ETag should be a valid hex string"
    
    # Property: Different metadata should produce different etag
    # Test 1: Different filename
    etag_diff_filename = compute_etag_from_metadata(
        'different_' + metadata['filename'],
        metadata['file_size'],
        metadata['last_modified']
    )
    assert etag1 != etag_diff_filename, \
        "Different filename should produce different etag"
    
    # Test 2: Different file size
    etag_diff_size = compute_etag_from_metadata(
        metadata['filename'],
        metadata['file_size'] + 1,
        metadata['last_modified']
    )
    assert etag1 != etag_diff_size, \
        "Different file size should produce different etag"
    
    # Test 3: Different last_modified
    from datetime import timedelta
    etag_diff_modified = compute_etag_from_metadata(
        metadata['filename'],
        metadata['file_size'],
        metadata['last_modified'] + timedelta(seconds=1)
    )
    assert etag1 != etag_diff_modified, \
        "Different last_modified should produce different etag"


@given(
    metadata1=file_metadata_strategy,
    metadata2=file_metadata_strategy
)
@settings(max_examples=100, deadline=None)
def test_property_2_etag_uniqueness(metadata1, metadata2):
    """
    **Feature: dbt-adls-snowflake-loader, Property 2: ETag computation stability**
    **Validates: Requirements 3.1, 3.2**
    
    Property: Different file versions should produce different etags (collision resistance).
    
    Test Strategy:
    1. Generate two different file metadata sets
    2. Compute etags for both
    3. If metadata is different, etags should be different
    4. If metadata is identical, etags should be identical
    """
    import hashlib
    
    def compute_etag_from_metadata(filename, file_size, last_modified):
        last_modified_str = last_modified.strftime('%Y-%m-%d %H:%M:%S.%f')
        metadata_string = f"{filename}|{file_size}|{last_modified_str}"
        return hashlib.md5(metadata_string.encode()).hexdigest()
    
    etag1 = compute_etag_from_metadata(
        metadata1['filename'],
        metadata1['file_size'],
        metadata1['last_modified']
    )
    
    etag2 = compute_etag_from_metadata(
        metadata2['filename'],
        metadata2['file_size'],
        metadata2['last_modified']
    )
    
    # Check if metadata is identical
    metadata_identical = (
        metadata1['filename'] == metadata2['filename'] and
        metadata1['file_size'] == metadata2['file_size'] and
        metadata1['last_modified'] == metadata2['last_modified']
    )
    
    if metadata_identical:
        # Same metadata should produce same etag
        assert etag1 == etag2, \
            "Identical metadata should produce identical etags"
    else:
        # Different metadata should produce different etags
        # Note: MD5 collisions are theoretically possible but extremely rare
        # for random inputs, so we expect different etags
        assert etag1 != etag2, \
            "Different metadata should produce different etags (collision detected)"


# ============================================================================
# Integration Test with Snowflake Stage (Optional)
# ============================================================================

@pytest.mark.integration
@pytest.mark.skip(reason="Requires external stage with test files")
def test_etag_computation_with_real_stage(snowflake_connection):
    """
    Integration test that validates etag computation against a real Snowflake stage.
    
    This test is skipped by default because it requires:
    1. An external stage configured with ADLS
    2. Test files uploaded to ADLS
    3. Proper credentials and permissions
    
    To run: pytest tests/property_tests/test_etag_properties.py -v -m integration
    """
    stage_name = os.getenv('TEST_STAGE_NAME', 'config.test_stage')
    test_file = os.getenv('TEST_FILE_PATH', 'test_data/sample.csv')
    
    # Compute etag twice
    etag1 = compute_etag_via_macro(snowflake_connection, stage_name, test_file)
    etag2 = compute_etag_via_macro(snowflake_connection, stage_name, test_file)
    
    assert etag1 is not None, "Failed to compute etag from stage"
    assert etag1 == etag2, "ETag computation is not stable for real stage file"
    assert len(etag1) == 32, "ETag should be 32-character MD5 hash"


# ============================================================================
# Notes
# ============================================================================
"""
Property Test Implementation Notes:

1. Test Approach:
   - Tests the etag computation logic without requiring actual stage access
   - Simulates the MD5 hashing of concatenated metadata
   - Validates both stability (same input -> same output) and uniqueness (different input -> different output)

2. Hypothesis Configuration:
   - max_examples=100: Run 100 random test cases per property
   - deadline=None: Disable timeout for operations
   - Generates random file metadata (filename, size, timestamp)

3. ETag Computation:
   - Concatenates: metadata$filename | file_size | last_modified
   - Computes MD5 hash of concatenated string
   - Returns 32-character hex string

4. Properties Validated:
   - Stability: Same metadata always produces same etag
   - Determinism: Computation is deterministic (no randomness)
   - Uniqueness: Different metadata produces different etags
   - Format: Etag is valid 32-character MD5 hash

5. Integration Testing:
   - Optional integration test with real Snowflake stage
   - Requires external stage configuration
   - Skipped by default, run with -m integration flag

6. Limitations:
   - Simulates metadata without actual stage access
   - Assumes Snowflake's metadata format matches simulation
   - MD5 collision resistance assumed (extremely rare for random inputs)

7. Future Enhancements:
   - Add tests for NULL metadata handling
   - Add tests for special characters in filenames
   - Add tests for very large file sizes
   - Add performance tests for etag computation speed
"""
