# DHIS2 maternal & child health pipeline

An end-to-end data pipeline that takes health data from the DHIS2 Web API, loads it into PostgreSQL, models and tests it with dbt, and serves a Superset dashboard. Data-quality checks run on every build, so late reporting, incomplete districts and implausible values are flagged before anyone reads the numbers.

It runs against the **public DHIS2 demo database** (Sierra Leone), so everything here can be reproduced without access to any real health system.

![Superset dashboard](docs/superset-dashboard.png)

## Architecture

```
DHIS2 Web API ──► Python ETL ──► PostgreSQL ──► dbt ──────────────► Superset
 analytics          etl/          raw.*          staging.* (views)    dashboard
 metadata           retries       meta.*         marts.*   (tables)   read-only role
 outlier detection  audit log                    53 data tests
```

| Layer | What it holds | Who writes it |
|---|---|---|
| `raw` | API data as delivered, typed, with `_run_id`, `_source`, `_loaded_at` | Python ETL |
| `meta` | Run and step audit log, schema migrations | Python ETL |
| `staging` | Renamed, cleaned and pivoted views, one per raw table | dbt |
| `marts` | Facts, dimensions, district scorecard, data-quality flags | dbt |

Superset connects with a read-only role that can see only `marts`.

## ETL standards

The same rules apply to every extract, so a new one is a config entry and a small function:

- **Config-driven.** Indicators, data sets, org-unit levels and the time window are declared in [config/pipeline.yml](config/pipeline.yml). The code holds no DHIS2 IDs.
- **One contract per extract.** Each extract in [etl/extractors.py](etl/extractors.py) returns rows plus its source and window, and declares its target table, natural key and load mode.
- **Idempotent loads.** Metadata is upserted. Facts use *replace window*: the rolling 12 months are deleted and reloaded in one transaction, so late reports and corrections in DHIS2 are picked up and re-runs never duplicate rows.
- **Fail safe.** An empty extract is refused rather than loaded, so a source outage can't wipe a table. Transient HTTP errors are retried with backoff.
- **Auditable.** Every run and every step is recorded in `meta.etl_runs` and `meta.etl_run_steps` with row counts, duration and errors. Every raw row carries the run that loaded it.
- **Versioned schema.** DDL lives in [sql/migrations](sql/migrations) and is applied once, in order.
- **Thresholds in one place.** Data-quality thresholds are dbt vars in [dbt/dbt_project.yml](dbt/dbt_project.yml).
- **Naming.** `raw.dhis2_<entity>` → `stg_dhis2__<entity>` → `dim_` / `fct_` / `mart_`.

## Data-quality checks

`marts.mart_data_quality_flags` lists every problem found, one row per flag:

| Check | Rule (default) | Found in the demo data |
|---|---|---|
| Late reporting | National monthly reporting rate below 75% | Dec 2025, Oct and Nov 2026 |
| Low completeness | District 12-month reporting rate below 70% | 4 of 13 districts |
| Coverage over 100% | District coverage above 100%, a sign the population denominator is too low | 11 district-indicator pairs |
| Outlier values | Facility value with modified z-score above 3 against its own history | Thousands; worst is 2,904 against a median of 6 |

DHIS2 returns at most 500 outliers per request. The ETL asks district by district and records when a district hit that limit, and the flag then says the count is a minimum.

## Run it

Requirements: Python 3.12 with [uv](https://docs.astral.sh/uv/), PostgreSQL 14+ on localhost, Docker (for Superset).

```bash
cp .env.example .env          # then set passwords
make setup                    # Python dependencies
make db                       # create database and roles (PostgreSQL superuser, once)
make pipeline                 # migrate, extract from DHIS2, dbt build with tests
make superset                 # Superset on http://localhost:8089
make dashboard                # create the connection, datasets, charts and dashboard
```

Other targets: `make test` (unit tests), `make lint`, `make freshness` (dbt source freshness), `make help`.

A full extract takes about 15 seconds and loads roughly 42,000 rows. `dbt build` runs 17 models and 36 tests in about 5 seconds.

## Scheduling

[orchestration/airflow/dags/dhis2_mch_pipeline.py](orchestration/airflow/dags/dhis2_mch_pipeline.py) runs the pipeline nightly: extract → `dbt build` → source freshness, with retries. Set `DHIS2_MCH_PROJECT_DIR` to the checkout on the Airflow worker.

## CI

GitHub Actions runs lint and unit tests on every push, then the whole pipeline against a throwaway PostgreSQL and the public DHIS2 demo, including every dbt test.

## Project layout

```
config/pipeline.yml          what to extract
etl/                         extract, load, migrate, run audit (python -m etl)
sql/migrations/              raw and meta schema DDL
dbt/                         staging and marts models, tests, thresholds
superset/                    Docker setup and dashboard-as-code
orchestration/airflow/       nightly DAG
scripts/bootstrap_db.sh      database and roles
tests/                       unit tests (no network or database needed)
```

## Notes on the demo data

The DHIS2 demo database is generated data, and some values are unrealistic. ANC 1 coverage is above 100% in several districts, and immunization coverage is low. The pipeline reports these as data-quality findings rather than hiding them. Values change when the demo server is refreshed.

## License

MIT
