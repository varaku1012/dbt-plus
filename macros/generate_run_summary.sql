-- ============================================================================
-- Macro: generate_run_summary
-- ============================================================================
--
-- Aggregates audit log entries for a run and writes summary to dbt_run_summary table.
-- Provides run-level metrics for monitoring and observability.
--
-- Parameters:
--   - run_id: Run identifier to summarize
--
-- Returns:
--   - Dictionary with summary metrics
--
-- Requirements: 13.1, 13.2, 13.3, 13.4, 13.5
--
-- Property: Property 24 - Run summary aggregation
-- For any completed run, the dbt_run_summary table should contain an entry
-- with counts of SUCCESS, FAILED, and SKIPPED loads, plus aggregated row metrics.
--
-- Usage:
--   {% set summary = generate_run_summary(run_id) %}
-- ============================================================================

{% macro generate_run_summary(run_id) %}

  {% if not run_id %}
    {{ exceptions.raise_compiler_error("generate_run_summary: run_id is required") }}
  {% endif %}

  {% set summary = {} %}

  {% if execute %}
    
    {{ log("Generating run summary for " ~ run_id, info=true) }}
    
    {# Query audit log for current run_id #}
    {% set summary_sql %}
      SELECT 
        '{{ run_id }}' AS run_id,
        MIN(execution_start_ts) AS run_start_ts,
        MAX(execution_end_ts) AS run_end_ts,
        DATEDIFF(SECOND, MIN(execution_start_ts), MAX(execution_end_ts)) AS execution_duration_seconds,
        COUNT(DISTINCT mapping_id) AS total_mappings,
        COUNT(*) AS total_files,
        SUM(CASE WHEN status = 'SUCCESS' THEN 1 ELSE 0 END) AS success_count,
        SUM(CASE WHEN status = 'FAILED' THEN 1 ELSE 0 END) AS failed_count,
        SUM(CASE WHEN status = 'SKIPPED' THEN 1 ELSE 0 END) AS skipped_count,
        SUM(COALESCE(rows_read, 0)) AS total_rows_read,
        SUM(COALESCE(rows_inserted, 0)) AS total_rows_inserted,
        SUM(COALESCE(rows_updated, 0)) AS total_rows_updated,
        SUM(COALESCE(rows_deleted, 0)) AS total_rows_deleted
      FROM config.dbt_audit_log
      WHERE run_id = '{{ run_id }}'
    {% endset %}
    
    {% set summary_result = run_query(summary_sql) %}
    
    {% if summary_result.rows | length > 0 %}
      {% set row = summary_result.rows[0] %}
      
      {# Build summary dictionary #}
      {% set summary = {
        'run_id': row['RUN_ID'],
        'run_start_ts': row['RUN_START_TS'],
        'run_end_ts': row['RUN_END_TS'],
        'execution_duration_seconds': row['EXECUTION_DURATION_SECONDS'],
        'total_mappings': row['TOTAL_MAPPINGS'],
        'total_files': row['TOTAL_FILES'],
        'success_count': row['SUCCESS_COUNT'],
        'failed_count': row['FAILED_COUNT'],
        'skipped_count': row['SKIPPED_COUNT'],
        'total_rows_read': row['TOTAL_ROWS_READ'],
        'total_rows_inserted': row['TOTAL_ROWS_INSERTED'],
        'total_rows_updated': row['TOTAL_ROWS_UPDATED'],
        'total_rows_deleted': row['TOTAL_ROWS_DELETED']
      } %}
      
      {# Insert into run summary table #}
      {% set insert_summary_sql %}
        INSERT INTO config.dbt_run_summary (
          run_id,
          run_start_ts,
          run_end_ts,
          execution_duration_seconds,
          total_mappings,
          success_count,
          failed_count,
          skipped_count,
          total_rows_read,
          total_rows_inserted,
          total_rows_updated,
          total_rows_deleted,
          created_ts
        )
        VALUES (
          '{{ row['RUN_ID'] }}',
          '{{ row['RUN_START_TS'] }}',
          '{{ row['RUN_END_TS'] }}',
          {{ row['EXECUTION_DURATION_SECONDS'] }},
          {{ row['TOTAL_MAPPINGS'] }},
          {{ row['SUCCESS_COUNT'] }},
          {{ row['FAILED_COUNT'] }},
          {{ row['SKIPPED_COUNT'] }},
          {{ row['TOTAL_ROWS_READ'] }},
          {{ row['TOTAL_ROWS_INSERTED'] }},
          {{ row['TOTAL_ROWS_UPDATED'] }},
          {{ row['TOTAL_ROWS_DELETED'] }},
          CURRENT_TIMESTAMP()
        )
      {% endset %}
      
      {% do run_query(insert_summary_sql) %}
      
      {# Log summary to console #}
      {{ log("", info=true) }}
      {{ log("=" * 60, info=true) }}
      {{ log("Run Summary: " ~ run_id, info=true) }}
      {{ log("=" * 60, info=true) }}
      {{ log("Start Time:        " ~ row['RUN_START_TS'], info=true) }}
      {{ log("End Time:          " ~ row['RUN_END_TS'], info=true) }}
      {{ log("Duration:          " ~ row['EXECUTION_DURATION_SECONDS'] ~ " seconds", info=true) }}
      {{ log("", info=true) }}
      {{ log("Mappings Processed: " ~ row['TOTAL_MAPPINGS'], info=true) }}
      {{ log("Files Processed:    " ~ row['TOTAL_FILES'], info=true) }}
      {{ log("", info=true) }}
      {{ log("Status Breakdown:", info=true) }}
      {{ log("  SUCCESS:  " ~ row['SUCCESS_COUNT'], info=true) }}
      {{ log("  FAILED:   " ~ row['FAILED_COUNT'], info=true) }}
      {{ log("  SKIPPED:  " ~ row['SKIPPED_COUNT'], info=true) }}
      {{ log("", info=true) }}
      {{ log("Data Metrics:", info=true) }}
      {{ log("  Rows Read:     " ~ row['TOTAL_ROWS_READ'], info=true) }}
      {{ log("  Rows Inserted: " ~ row['TOTAL_ROWS_INSERTED'], info=true) }}
      {{ log("  Rows Updated:  " ~ row['TOTAL_ROWS_UPDATED'], info=true) }}
      {{ log("  Rows Deleted:  " ~ row['TOTAL_ROWS_DELETED'], info=true) }}
      {{ log("=" * 60, info=true) }}
      {{ log("", info=true) }}
      
    {% else %}
      {{ log("No audit entries found for run_id: " ~ run_id, info=true) }}
      {% set summary = {
        'run_id': run_id,
        'total_mappings': 0,
        'total_files': 0,
        'success_count': 0,
        'failed_count': 0,
        'skipped_count': 0
      } %}
    {% endif %}
    
  {% endif %}

  {{ return(summary) }}

{% endmacro %}
