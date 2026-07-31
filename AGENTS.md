# Repository Guidelines

## Project Structure & Module Organization
- Specs live in `.kiro/specs/dbt-adls-snowflake-loader/` (`requirements.md`, `design.md`, `tasks.md`). Keep them current when scope changes.
- Target dbt layout: `dbt_project.yml`, `profiles.yml`, `macros/` (control table, raw/refined loaders, metadata, audit), `models/raw/`, `models/refined/`, `seeds/` (control table seed), plus docs in `docs/` if added.
- Naming: `raw_<table>` in RAW schema, `refined_<table>` in REFINED schema; keep schemas stable so downstream models can `ref` them.

## Build, Test, and Development Commands
- `dbt debug` — validate Snowflake connection (and ADLS stage if surfaced).
- `dbt seed --select initial_control_table` — load sample control mappings (adjust seed name as committed).
- `dbt run-operation <macro>` — use the side-effect loader macro to COPY files into RAW; document run_id used.
- `dbt run --select models/refined` — build Refined models after RAW is populated.
- `dbt test` — run schema/data tests; add failures to PR summary.

## Coding Style & Naming Conventions
- SQL: uppercase keywords, snake_case identifiers, 2-space indents, avoid trailing commas. Jinja: prefer explicit `adapter.get_relation` checks over implicit existence.
- Tables/columns: include metadata columns (`_load_ts`, `_source_file`, `_dbt_run_id` in RAW; `_insert_ts`, `_update_ts`, `_record_hash`, `_source_system` in Refined).
- Macros: keep pure helpers in `macros/` with clear doc blocks; avoid heavy logic in model SQL.

## Testing Guidelines
- Add dbt schema tests on control/audit tables (not null, accepted values for load_mode/file_format, unique composite keys).
- For loaders, prefer light integration checks (rowcount > 0, freshness on `_load_ts`) and mockable unit tests for macros where feasible.
- Name tests clearly (e.g., `accepted_values_file_load_control_load_mode__load_mode__FULL__INCREMENTAL`).

## Commit & Pull Request Guidelines
- Commits: short, imperative, and scoped (e.g., `add control table schema tests`). Avoid bundling unrelated changes.
- PRs: include summary, scope of impacted models/macros, testing performed (`dbt test`, `dbt run-operation ...`), and any config/schema changes. Link to tracking issue/task.

## Security & Configuration Tips
- Store Snowflake/ADLS credentials in dbt Cloud environment variables; never commit secrets. Prefer Service Principal or storage integration over long-lived SAS; if SAS is used, rotate frequently and keep tokens path-scoped.
- Keep `profiles.yml` and any local creds git-ignored; document required roles/grants for RAW/REFINED schemas and stage access.
