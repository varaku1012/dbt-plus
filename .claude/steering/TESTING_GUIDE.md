# dbt-plus Testing Guide

## Overview

The dbt-plus project uses **property-based testing** with Hypothesis framework to validate correctness properties. This approach generates hundreds of test cases automatically to find edge cases that traditional unit tests might miss.

**Testing Effectiveness:** 8.5/10
- **Strengths:** Excellent edge case coverage, comprehensive property validation
- **Gaps:** End-to-end orchestration, PII redaction, concurrent execution

## Test Coverage Matrix

### Current Coverage (56+ Property Tests)

| Domain | Test File | Properties Tested | Coverage |
|--------|-----------|-------------------|----------|
| **Idempotency** | `test_idempotency_properties.py` | 5 properties | Excellent |
| **Refined Zone** | `test_refined_zone_properties.py` | 4 properties | Excellent |
| **Full Load** | `test_full_load_replacement_properties.py` | 3 properties | Good |
| **Incremental Merge** | `test_incremental_merge_semantics_properties.py` | 4 properties | Good |
| **Multi-Column Keys** | `test_multi_column_unique_key_parsing_properties.py` | 2 properties | Good |

### Coverage by Component

| Component | Properties Validated | Test Count | Status |
|-----------|---------------------|------------|--------|
| `check_idempotency.sql` | 4-level decision cascade | 5 tests | ✅ Complete |
| `load_to_raw.sql` | Schema inference, metadata population | 3 tests | ✅ Complete |
| `load_to_refined.sql` | FULL/INCREMENTAL modes, MERGE semantics | 7 tests | ✅ Complete |
| `deduplicate_raw.sql` | LAST_WRITE_WINS, FIRST_WRITE_WINS | 2 tests | ✅ Complete |
| `build_merge_condition.sql` | Multi-column parsing, AND logic | 2 tests | ✅ Complete |
| `handle_schema_evolution.sql` | Additive changes, breaking changes | 0 tests | ⚠️ Gap |
| `validate_control_table.sql` | Schema validation, enum checks | 0 tests | ⚠️ Gap |
| `generate_run_summary.sql` | Aggregation logic | 0 tests | ⚠️ Gap |
| `load_files.sql` | End-to-end orchestration | 0 tests | ⚠️ Gap |

## Property-Based Testing with Hypothesis

### What is Property-Based Testing?

Instead of writing specific test cases with hard-coded inputs, property-based testing:
1. Defines **properties** (invariants that should always hold)
2. Generates **random test data** (hundreds of examples)
3. Verifies properties hold for all generated inputs
4. Reports **minimal failing examples** when properties violated

**Example Property:**
```python
# Property: For any file with existing SUCCESS entry,
#           subsequent load attempts should skip (unless force_reload)

@given(file_id=file_identifier_strategy)
def test_idempotent_skip(file_id):
    insert_success_entry(file_id)
    decision = check_idempotency(file_id, force_reload=False)
    assert decision == 'SKIP_DUPLICATE'
```

### Hypothesis Strategies (Test Data Generators)

**File Identifiers:**
```python
file_identifier_strategy = st.fixed_dictionaries({
    'file_path': st.text(
        alphabet='abcdefghijklmnopqrstuvwxyz0123456789_/.',
        min_size=10, max_size=100
    ).map(lambda s: f'test_data/{s}.csv'),
    'etag_checksum': st.text(
        alphabet='0123456789abcdef',
        min_size=32, max_size=32  # MD5 hex length
    )
})
```

**Control Flags:**
```python
control_flags_strategy = st.fixed_dictionaries({
    'load_once': st.booleans(),
    'last_loaded_ts': st.one_of(
        st.none(),
        st.datetimes(min_value=datetime(2025,1,1))
    ),
    'force_reload': st.booleans()
})
```

**Data Records:**
```python
order_record_strategy = st.fixed_dictionaries({
    'customer_id': st.integers(min_value=1, max_value=1000),
    'order_date': st.dates(min_value=date(2025,1,1)),
    'amount': st.decimals(min_value=0.01, max_value=10000, places=2),
    'load_ts': st.datetimes()
})
```

## Test Suite Breakdown

### 1. Idempotency Properties (test_idempotency_properties.py)

**Properties Tested:**

#### Property 1.1: New File Should Load
```python
@given(file_id=file_identifier_strategy, flags=control_flags_strategy)
def test_property_1_idempotent_file_loading_new_file(file_id, flags):
    """
    Property: For any file NOT in audit log, system should return NEW_LOAD
    (unless overridden by force_reload or load_once flags)
    """
    # Ensure no SUCCESS entry exists
    decision = check_idempotency(file_id, flags)

    if flags['force_reload']:
        assert decision == 'FORCE_RELOAD'
    elif flags['load_once'] and flags['last_loaded_ts']:
        assert decision == 'SKIP_LOAD_ONCE'
    else:
        assert decision == 'NEW_LOAD'
```

#### Property 1.2: Existing File Should Skip
```python
@given(file_id=file_identifier_strategy, flags=control_flags_strategy)
def test_property_1_idempotent_file_loading_existing_success(file_id, flags):
    """
    Property: For any file WITH SUCCESS entry, subsequent attempts should
    skip (return SKIP_DUPLICATE) unless force_reload overrides
    """
    insert_success_entry(file_id)
    decision = check_idempotency(file_id, flags)

    if flags['force_reload']:
        assert decision == 'FORCE_RELOAD'
    elif flags['load_once'] and flags['last_loaded_ts']:
        assert decision == 'SKIP_LOAD_ONCE'
    else:
        assert decision == 'SKIP_DUPLICATE'
```

#### Property 1.3: Failed Files Can Retry
```python
def test_property_1_idempotent_file_loading_failed_entry(file_id, flags):
    """
    Property: For any file with only FAILED/SKIPPED entries (no SUCCESS),
    system should allow retry (return NEW_LOAD unless overridden)
    """
    insert_failed_entry(file_id)
    decision = check_idempotency(file_id, flags)

    # FAILED entries don't block retry
    if flags['force_reload']:
        assert decision == 'FORCE_RELOAD'
    elif flags['load_once'] and flags['last_loaded_ts']:
        assert decision == 'SKIP_LOAD_ONCE'
    else:
        assert decision == 'NEW_LOAD'
```

#### Property 1.4: force_reload Overrides All
```python
def test_property_1_force_reload_overrides_all(file_id):
    """
    Property: When force_reload=TRUE, system should ALWAYS return FORCE_RELOAD
    regardless of audit log state or other flags
    """
    insert_success_entry(file_id)

    test_cases = [
        {'load_once': False, 'last_loaded_ts': None},
        {'load_once': True, 'last_loaded_ts': datetime.now()},
    ]

    for flags in test_cases:
        decision = check_idempotency(file_id, flags, force_reload=True)
        assert decision == 'FORCE_RELOAD'
```

#### Property 1.5: load_once Precedence
```python
def test_property_1_load_once_precedence(file_id):
    """
    Property: When load_once=TRUE and last_loaded_ts is set,
    system should return SKIP_LOAD_ONCE regardless of audit log
    (unless force_reload overrides)
    """
    # Test with and without SUCCESS entry
    decision1 = check_idempotency(
        file_id, load_once=True, last_loaded_ts=datetime.now()
    )
    assert decision1 == 'SKIP_LOAD_ONCE'

    insert_success_entry(file_id)
    decision2 = check_idempotency(
        file_id, load_once=True, last_loaded_ts=datetime.now()
    )
    assert decision2 == 'SKIP_LOAD_ONCE'  # Still skips
```

### 2. Refined Zone Properties (test_refined_zone_properties.py)

**Properties Tested:**

#### Property 2.1: LAST_WRITE_WINS Correctness
```python
@given(records=st.lists(order_record_strategy, min_size=2, max_size=10))
def test_collision_handling_last_write_wins(records):
    """
    Property: For any RAW batch with duplicate unique keys,
    LAST_WRITE_WINS should keep the record with MAX(_load_ts)
    """
    # Introduce duplicates with different _load_ts
    records[0]['customer_id'] = 999
    records[1]['customer_id'] = 999
    records[0]['load_ts'] = datetime(2025, 1, 21, 10, 0, 0)
    records[1]['load_ts'] = datetime(2025, 1, 21, 10, 5, 0)

    result = deduplicate_raw(records, ['customer_id'], 'LAST_WRITE_WINS')

    # Should keep record with 10:05:00 timestamp
    assert result['load_ts'] == datetime(2025, 1, 21, 10, 5, 0)
```

#### Property 2.2: FIRST_WRITE_WINS Correctness
```python
def test_collision_handling_first_write_wins(records):
    """
    Property: For any RAW batch with duplicate unique keys,
    FIRST_WRITE_WINS should keep the record with MIN(_load_ts)
    """
    # Same setup as above
    result = deduplicate_raw(records, ['customer_id'], 'FIRST_WRITE_WINS')

    # Should keep record with 10:00:00 timestamp
    assert result['load_ts'] == datetime(2025, 1, 21, 10, 0, 0)
```

#### Property 2.3: Delete Detection Soft Delete
```python
def test_delete_detection_soft_delete():
    """
    Property: When enable_delete_detection=TRUE, missing records should
    have _is_current=FALSE (soft delete, not physical delete)
    """
    # Setup: Refined table with 3 records
    # Load: RAW batch with only 2 records

    result = query_refined_table()

    # Record 1 & 2: _is_current=TRUE (present in RAW batch)
    assert result[0]['_is_current'] == True
    assert result[1]['_is_current'] == True

    # Record 3: _is_current=FALSE (missing from RAW batch)
    assert result[2]['_is_current'] == False

    # All 3 records still exist (no physical delete)
    assert len(result) == 3
```

#### Property 2.4: MERGE Change Detection
```python
def test_merge_change_detection_hash():
    """
    Property: When source record hash differs from target,
    system should UPDATE with _update_ts set
    """
    # Insert record in Refined with hash1
    # Load record with same key but hash2

    result = query_refined_table()

    # Should have _update_ts set (not NULL)
    assert result['_update_ts'] is not None

    # Should have new hash
    assert result['_record_hash'] == hash2
```

### 3. Full Load Properties (test_full_load_replacement_properties.py)

#### Property 3.1: TRUNCATE Before INSERT
```python
def test_full_load_truncates_table():
    """
    Property: FULL mode should remove ALL existing records
    before inserting new batch
    """
    # Setup: Refined table with 100 records
    # Load: RAW batch with 50 records

    result = query_refined_table()

    # Only 50 records (100 removed by TRUNCATE)
    assert len(result) == 50

    # All records have same _load_batch_id
    assert all(r['_load_batch_id'] == run_id for r in result)
```

### 4. Incremental Merge Properties (test_incremental_merge_semantics_properties.py)

#### Property 4.1: No Duplicate Keys After MERGE
```python
def test_incremental_no_duplicates_after_merge():
    """
    Property: After INCREMENTAL MERGE, Refined table should have
    no duplicate values for unique_key_columns
    """
    # Load multiple batches with overlapping keys

    result = query_refined_table()
    unique_keys = [(r['customer_id'], r['order_date']) for r in result]

    # No duplicates
    assert len(unique_keys) == len(set(unique_keys))
```

### 5. Multi-Column Key Properties (test_multi_column_unique_key_parsing_properties.py)

#### Property 5.1: Multi-Column Parsing
```python
@given(columns=st.lists(st.text(alphabet='abcdefghijklmnopqrstuvwxyz', min_size=5), min_size=1, max_size=5))
def test_multi_column_parsing(columns):
    """
    Property: For any comma-delimited unique_key_columns,
    system should parse all columns and use AND logic in MERGE
    """
    unique_key_columns = ','.join(columns)
    merge_condition = build_merge_condition(unique_key_columns)

    # Should contain all columns
    for col in columns:
        assert col in merge_condition

    # Should have (n-1) AND operators for n columns
    assert merge_condition.count(' AND ') == len(columns) - 1
```

## Running Tests

### Prerequisites

```bash
# Install testing dependencies
pip install pytest hypothesis snowflake-connector-python
```

### Environment Variables

```bash
export SNOWFLAKE_ACCOUNT="<YOUR_ACCOUNT>"
export SNOWFLAKE_USER="<YOUR_USER>"
export SNOWFLAKE_PASSWORD="<YOUR_PASSWORD>"
export SNOWFLAKE_WAREHOUSE="<YOUR_WAREHOUSE>"
export SNOWFLAKE_DATABASE="<YOUR_DATABASE>"
```

### Run All Tests

```bash
# Run all property tests
pytest tests/property_tests/ -v

# Run with detailed output
pytest tests/property_tests/ -v -s

# Run with coverage report
pytest tests/property_tests/ --cov=macros --cov-report=html
```

### Run Specific Test Files

```bash
# Idempotency tests only
pytest tests/property_tests/test_idempotency_properties.py -v

# Refined zone tests only
pytest tests/property_tests/test_refined_zone_properties.py -v
```

### Run Individual Tests

```bash
# Single test function
pytest tests/property_tests/test_idempotency_properties.py::test_property_1_force_reload_overrides_all -v
```

### Hypothesis Configuration

```python
@given(file_id=file_identifier_strategy)
@settings(max_examples=100, deadline=None)
def test_example(file_id):
    # Test logic
```

**Settings:**
- `max_examples=100`: Generate 100 random test cases
- `deadline=None`: Disable timeout (Snowflake operations slow)
- `suppress_health_check=[HealthCheck.too_slow]`: Allow slow tests

## Adding New Tests

### Step 1: Define Property

```python
"""
Property: For any mapping with allow_schema_evolution=TRUE,
adding new columns to source file should auto-update RAW table
"""
```

### Step 2: Create Test Strategy

```python
file_schema_strategy = st.fixed_dictionaries({
    'existing_columns': st.lists(st.text(), min_size=1, max_size=5),
    'new_columns': st.lists(st.text(), min_size=1, max_size=3)
})
```

### Step 3: Write Test

```python
@given(schema=file_schema_strategy)
@settings(max_examples=50, deadline=None)
def test_schema_evolution_additive(snowflake_connection, schema):
    """
    Property: Adding columns should succeed when allow_schema_evolution=TRUE
    """
    # Setup: Create RAW table with existing_columns
    create_raw_table(schema['existing_columns'])

    # Action: Simulate file with existing + new columns
    result = handle_schema_evolution(
        table_name='test_raw_table',
        file_columns=schema['existing_columns'] + schema['new_columns'],
        allow_schema_evolution=True
    )

    # Verify: New columns added
    assert result['columns_added'] == len(schema['new_columns'])

    # Verify: Table has all columns
    table_columns = get_table_columns('test_raw_table')
    assert set(table_columns) == set(schema['existing_columns'] + schema['new_columns'])
```

### Step 4: Add to Test Suite

```bash
# Save as tests/property_tests/test_schema_evolution_properties.py
pytest tests/property_tests/test_schema_evolution_properties.py -v
```

## Critical Testing Gaps

### Gap 1: End-to-End Orchestration
**Missing Coverage:**
- Complete `load_files` macro execution
- Multi-mapping processing order
- Error handling across mappings

**Recommendation:**
```python
def test_end_to_end_load_files():
    """
    Integration test: Run load_files with sample control table
    and verify audit log entries created for all mappings
    """
    # Setup control table with 5 active mappings
    # Run: dbt run-operation load_files
    # Verify: 5 audit log entries with expected statuses
```

### Gap 2: PII Redaction
**Missing Coverage:**
- PII detection in error messages
- PII masking in audit log
- Sensitive data handling

**Recommendation:**
```python
def test_pii_redaction_in_error_messages():
    """
    Property: Error messages should not contain PII from source data
    """
    # Load file with PII columns (SSN, email, etc.)
    # Trigger error (e.g., type mismatch)
    # Verify error_message doesn't contain SSN/email values
```

### Gap 3: Concurrent Execution
**Missing Coverage:**
- Parallel load attempts on same file
- Race conditions in audit log
- Lock contention on control table

**Recommendation:**
```python
def test_concurrent_load_same_file():
    """
    Property: Concurrent load attempts on same file should result in
    exactly one SUCCESS entry (idempotency under concurrency)
    """
    # Spawn 5 threads all attempting to load same file
    # Verify: Only 1 SUCCESS entry in audit log
```

### Gap 4: Schema Evolution Edge Cases
**Missing Coverage:**
- Breaking changes (type mismatch)
- Column deletions
- allow_schema_evolution=FALSE enforcement

**Recommendation:** Create `test_schema_evolution_properties.py`

### Gap 5: Control Table Validation
**Missing Coverage:**
- Enum validation (load_mode, file_format)
- INCREMENTAL without unique_key_columns
- Composite uniqueness violations

**Recommendation:** Create `test_control_table_validation_properties.py`

## For AI Agents

### DO:
- ✅ **Use property-based testing** for business logic validation
- ✅ **Generate edge cases** with Hypothesis strategies
- ✅ **Clean up test data** after each test (use fixtures)
- ✅ **Test idempotency** with concurrent execution scenarios
- ✅ **Validate error handling** with malformed inputs

### DON'T:
- ❌ **Hardcode test data** (use strategies for randomization)
- ❌ **Skip cleanup** (audit log pollution affects future tests)
- ❌ **Test implementation details** (focus on properties/contracts)
- ❌ **Ignore flaky tests** (database state issues need investigation)
- ❌ **Use production database** (always use dedicated test environment)

## Test Maintenance

### Update Tests When:
1. **Macro signatures change** → Update test helpers
2. **New properties added** → Add corresponding property tests
3. **Edge cases discovered** → Add regression tests
4. **Control table schema evolves** → Update validation tests
5. **Error classification changes** → Update error handling tests

### Test Health Checks
```bash
# Run tests weekly to catch regressions
pytest tests/property_tests/ -v

# Check for slow tests
pytest tests/property_tests/ --durations=10

# Verify test coverage
pytest tests/property_tests/ --cov=macros --cov-report=term-missing
```

## Cross-References
- **Architecture:** [ARCHITECTURE.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/ARCHITECTURE.md)
- **Business Rules:** [DOMAIN_CONTEXT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/DOMAIN_CONTEXT.md)
- **Quality Report:** [QUALITY_REPORT.md](/mnt/c/Users/rajesh vankayalapati/repos/dbt-plus/.claude/steering/QUALITY_REPORT.md)
