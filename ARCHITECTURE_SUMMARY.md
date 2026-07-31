# dbt-plus Architecture Summary

## Executive Overview

**dbt-plus** is a metadata-driven ADLS-to-Snowflake ingestion framework with **21 SQL macros** organized into 3 layers:
- **Orchestration**: load_files (main entry point, 463 lines)
- **Zone Loading**: load_to_raw (ADLS→RAW), load_to_refined (RAW→Refined)
- **Utilities**: Helpers for deduplication, validation, schema evolution, format handling

## Key Architectural Dimensions

### 1. Orchestration Strategy
- **Entry Point**: `dbt run-operation load_files` (imperative, not declarative)
- **Flow**: Validation → Mapping Iteration → File Discovery → Idempotency Check → RAW Load → Refined Load → Summary
- **Configuration**: Single control table (config.file_load_control) drives all behavior
- **Innovation**: Metadata-driven (no code changes needed for new mappings)

### 2. Data Architecture (Three Zones)

```
ADLS (External Files)
  ↓ [Stage Listing + ETag Computation + Idempotency Check]
RAW Zone (Staging/Landing)
  - Schema inference from file (CSV/Parquet) or VARIANT (JSON)
  - Metadata: _load_ts, _source_file, _dbt_run_id, _row_hash
  - Table naming: raw_<table_name>
  ↓ [Deduplication if INCREMENTAL]
REFINED Zone (Dimensional/Facts)
  - FULL mode: TRUNCATE + INSERT
  - INCREMENTAL mode: MERGE with dedup
  - Metadata: _insert_ts, _update_ts, _record_hash, _is_current
  - Table naming: refined_<table_name>
  ↓
AUDIT & OBSERVABILITY
  - Per-file audit log (dbt_audit_log)
  - Run summary (dbt_run_summary)
  - Idempotency key: (file_path, etag_checksum, status=SUCCESS)
```

### 3. Macro Dependency Graph (Top 10 Critical)

```
load_files (ENTRY)
├─ validate_control_table (pre-flight checks)
├─ check_idempotency (4-level decision: FORCE_RELOAD > SKIP_LOAD_ONCE > SKIP_DUPLICATE > NEW_LOAD)
├─ load_to_raw
│  ├─ get_file_format (named or inline FILE_FORMAT)
│  └─ handle_schema_evolution (additive-only schema drift)
│     └─ get_file_format
├─ load_to_refined
│  ├─ deduplicate_raw (ROW_NUMBER PARTITION BY unique_keys)
│  └─ build_merge_condition (dynamic ON clause)
└─ generate_run_summary (aggregates audit log metrics)
```

**Dependency Matrix**:
| Macro | Type | Calls | Called By | Lines |
|-------|------|-------|-----------|-------|
| load_files | ORCHESTRATION | 5 | ENTRY | 463 |
| load_to_raw | ZONE_LOADER | 2 | load_files | 300 |
| load_to_refined | ZONE_LOADER | 2 | load_files | 357 |
| deduplicate_raw | UTILITY | 0 | load_to_refined | 100 |
| check_idempotency | LOGIC | 0 | load_files | 80 |
| generate_run_summary | AGGREGATION | 0 | load_files | 166 |
| validate_control_table | VALIDATOR | 0 | load_files | 134 |

### 4. Control Table Columns (20+ Configuration Options)

**Core Mapping**:
- stage_name, stage_path, source_file_pattern → stage location
- database_name, raw_schema, refined_schema, target_table_name → target
- file_format, file_format_options → parsing

**Load Strategy**:
- load_mode (FULL|INCREMENTAL)
- unique_key_columns (for INCREMENTAL MERGE)
- collision_handling_strategy (LAST_WRITE_WINS|FIRST_WRITE_WINS)
- enable_delete_detection (optional soft deletes)

**Idempotency**:
- etag_checksum, last_loaded_ts, load_once, force_reload

**Operational**:
- is_active, priority_order, group_tags, dependency_tags

### 5. Idempotency Design (ETag-Based)

**Decision Logic** (in check_idempotency):
```
1. IF force_reload=true → FORCE_RELOAD (always load)
2. ELSE IF load_once=true AND last_loaded_ts IS NOT NULL → SKIP_LOAD_ONCE
3. ELSE IF (file_path, etag_checksum, status=SUCCESS) EXISTS in audit_log → SKIP_DUPLICATE
4. ELSE → NEW_LOAD (proceed)
```

**ETag Computation**: `MD5(file_path || file_size || file_last_modified)`

**Audit Log Query** (idempotency gate):
```sql
SELECT COUNT(*) FROM config.dbt_audit_log
WHERE file_path = ? AND etag_checksum = ? AND status = 'SUCCESS'
```

### 6. Critical Paths (3 Major Flows)

**Path 1: FULL Load (New Table)**
- Validation → File Discovery → RAW Create (schema inference) → Refined Insert → Summary
- Time: ~5-10 min for 50M rows

**Path 2: INCREMENTAL Load (Existing Table)**
- Validation → File Discovery → RAW Insert → Deduplicate → MERGE → Delete Detection → Summary
- Dedup: ROW_NUMBER() PARTITION BY unique_key_columns ORDER BY _load_ts DESC/ASC
- Delete Detection (optional): Mark missing records as _is_current=FALSE

**Path 3: Error Handling & Recovery**
- RAW load fails → UPDATE audit with error_type (CONFIG|VALIDATION|RUNTIME|DATA)
- Continue processing next mapping (fail-fast per file)
- Run summary captures failure counts

### 7. Schema Evolution Constraints

**Allowed**: New columns (additive)
**Blocked**: Type mismatches, removals, renames
**Flag**: allow_schema_evolution (TRUE=permissive, FALSE=strict)
**Mechanism**: INFER_SCHEMA + ALTER TABLE ADD COLUMN

### 8. Separation of Concerns

**Layer 1: Orchestration** (load_files)
- Responsibility: Coordination, run context, audit updates
- Not responsible: Data movement, deduplication, validation
- Coupling: Calls 5 macros via loose return dictionaries

**Layer 2: Zone Loading** (load_to_raw, load_to_refined)
- load_to_raw: File→RAW mapping, schema inference, COPY INTO
- load_to_refined: RAW→Refined, load mode handling, MERGE logic
- Coupling: Calls helpers (get_file_format, deduplicate_raw, etc.)

**Layer 3: Utilities** (get_file_format, deduplicate_raw, build_merge_condition, etc.)
- Responsibility: Pure functions, string builders, validators
- Reusability: Called by multiple zones

### 9. Test Coverage (13 Property-Based Test Suites)

**Critical Properties**:
1. Idempotency (Property 1) → repeat loads skip duplicates
2. FULL load replacement (Property 13) → TRUNCATE + INSERT deterministic
3. INCREMENTAL merge (Property 14) → correct inserts/updates
4. Schema evolution (Property 9) → additive changes allowed, breaks detected
5. Delete detection (Property 12) → soft deletes work
6. ETag computation (Property 3) → deterministic checksums
7. Error classification (Property 6) → error types categorized
8. Dry-run validation (Property 8) → validate without loading

### 10. Strengths & Weaknesses

**Strengths**:
- Metadata-driven flexibility (add mappings without code)
- Two-zone architecture (immutable RAW audit trail)
- Fine-grained idempotency (ETag-based, queryable)
- Robust error handling (classification, PII redaction)
- Comprehensive observability (audit log + run summary)

**Weaknesses**:
- Macro complexity (load_files 463 lines, hard to maintain)
- Control table complexity (20+ columns overwhelming)
- Performance trade-off (double loading: RAW→Refined)
- Schema evolution limitations (additive-only, no removals)
- Limited dependency management (dependency_tags not implemented)

---

## Key Files & Line Counts

| File | Lines | Purpose | Criticality |
|------|-------|---------|-------------|
| macros/load_files.sql | 463 | Main orchestration | CRITICAL |
| macros/load_to_raw.sql | 300 | ADLS→RAW zone | CRITICAL |
| macros/load_to_refined.sql | 357 | RAW→Refined zone | CRITICAL |
| setup/06_create_control_table.sql | 333 | Control table DDL | HIGH |
| setup/07_create_audit_log.sql | 200+ | Audit log DDL | HIGH |
| macros/deduplicate_raw.sql | 100 | Dedup logic | HIGH |
| macros/validate_control_table.sql | 134 | Pre-flight checks | MEDIUM |
| macros/generate_run_summary.sql | 166 | Observability | MEDIUM |

---

## Design Decision Summary

| Decision | Chosen | Alternative | Trade-off |
|----------|--------|-------------|-----------|
| Orchestration | run-operation macros (imperative) | dbt models (declarative) | Flexibility vs. Idempotency |
| Idempotency | ETag from metadata | Payload hash | Speed vs. Completeness |
| Architecture | Two-zone (RAW+Refined) | Single-zone (direct) | Audit trail vs. Storage |
| Schema Evolution | Additive-only | Permissive or Strict | Safety vs. Flexibility |
| Deduplication | RAW batch level | Refined state level | Data loss vs. History |

---

## Maturity Assessment

**Overall Score**: 8/10 (Production-Ready)

**Strengths**: 7/10
- Clear separation of concerns
- Robust idempotency mechanism
- Comprehensive audit trail
- Fine-grained error handling

**Maintainability**: 6/10
- Large macro files (hard to test)
- Complex Jinja2 templating
- Manual error handling (no try/catch)

**Performance**: 7/10
- Two-phase loading adds overhead
- Schema evolution queries on every run
- Suitable for batch loads (not real-time)

**Scalability**: 7/10
- Supports millions of rows per file
- No partitioning strategy documented
- Large batch processing only

---

## Recommended Next Steps

1. **Refactor load_files into phases** (validation, discovery, loading, summary as separate macros)
2. **Implement dependency_tags** for multi-file coordination
3. **Add custom retry logic** for transient failures (retry_with_backoff)
4. **Document performance tuning** (warehouse sizing, partition strategy)
5. **Add schema versioning** for non-additive evolution support

