# DHIS2 health data pipeline

An end-to-end data pipeline over the **whole** DHIS2 database: every indicator, data set and numeric data element. It extracts them from the DHIS2 Web API into PostgreSQL, models and tests them with dbt, and serves a six-tab Superset dashboard with filters. Data-quality checks run on every build, so late reporting, silent data sets, implausible coverage and outlier values are flagged before anyone reads the numbers.

It runs against the **public DHIS2 demo database** (Sierra Leone), so everything here can be reproduced without access to a real health system.

**Live dashboard:** [84-8-143-189.sslip.io/superset/dashboard/dhis2-health](https://84-8-143-189.sslip.io/superset/dashboard/dhis2-health/). No login needed, refreshed nightly. It runs on a free 1 GB server, so the first load after a quiet period can take up to 30 seconds.

![Overview tab](docs/dashboard-overview.png)

## What it covers

| | |
|---|---|
| Indicators | 76, mapped to 9 program areas: maternal & reproductive health, immunization, child health & nutrition, HIV/TB/PMTCT, malaria, disease & inpatient care, commodities, health system, emergency response |
| Data sets | 26, with monthly reporting completeness and timeliness |
| Data elements | 491 numeric data elements, monthly totals |
| Geography | National, 13 districts, 152 chiefdoms (1,166 facilities for outlier detection), district boundaries |
| Time | The last 24 complete months, plus 12-month aggregates for this year and last year |

A full extract loads about 360,000 rows in about 90 seconds. `dbt build` runs 28 models, 7 seeds and 53 data tests.

## Architecture

```
DHIS2 Web API ──► Python ETL ──► PostgreSQL ──► dbt ──────────────► Superset
 analytics          etl/          raw.*          staging.* (views)    6 tabs, 35 charts,
 metadata           batching      meta.*         marts.*   (tables)   6 native filters,
 boundaries         retries                      53 data tests        read-only role
 outlier detection  run audit
```

| Layer | What it holds | Who writes it |
|---|---|---|
| `raw` | API data as delivered, typed, with `_run_id`, `_source`, `_loaded_at` | Python ETL |
| `meta` | Run and step audit log, schema migrations | Python ETL |
| `staging` | Renamed, cleaned and pivoted views, one per raw table | dbt |
| `marts` | Dimensions, monthly and 12-month facts, cascades, district profiles, map, data-quality flags | dbt |

Superset connects with a read-only role that can see only `marts`.

## ETL standards

The same rules apply to every extract:

- **Config-driven scope.** [config/pipeline.yml](config/pipeline.yml) says what to pull: `all` or a list of IDs, exclusions, value types, org-unit levels, the time window and batch sizes. The code holds no DHIS2 IDs. Scope is resolved against DHIS2 metadata at run time, so a new indicator in DHIS2 is picked up on the next run.
- **One contract per extract.** Each extract in [etl/extractors.py](etl/extractors.py) returns rows plus its source and window, and declares its target table, natural key and load mode.
- **Batched requests.** Analytics calls are split by indicator, data set and data element, so no request approaches DHIS2's row limit.
- **Idempotent loads.** Metadata is a snapshot (`replace_all`), so renamed or deleted items don't linger. Facts use `replace_window`: the window's periods are deleted and reloaded in one transaction, so late reports and corrections flow through and re-runs never duplicate rows. Rows are streamed with `COPY` into a temporary table first, so a failure leaves the target untouched.
- **Fail safe.** An empty extract is refused rather than loaded, so a source outage can't wipe a table. Transient HTTP errors are retried with backoff.
- **Auditable.** Every run and step is recorded in `meta.etl_runs` and `meta.etl_run_steps` with row counts, duration and errors. Every raw row carries the run that loaded it.
- **Versioned schema.** DDL lives in [sql/migrations](sql/migrations) and is applied once, in order.
- **Mappings as seeds.** Program areas, headline indicators and care cascades are CSV seeds in [dbt/seeds](dbt/seeds), reviewed like code. Data-quality thresholds are dbt vars in [dbt/dbt_project.yml](dbt/dbt_project.yml).
- **Naming.** `raw.dhis2_<entity>` → `stg_dhis2__<entity>` → `int_` → `dim_` / `fct_` / `mart_`.

## Dashboard

| Tab | What it shows | Chart types |
|---|---|---|
| Overview | Headline indicators with trendlines, this year vs last, reporting gauge, indicators by program | big number with trendline, table, gauge, line, donut |
| Maternal & child health | ANC and immunization cascades, dropout trends, ANC 3 by district and month, chiefdom spread | funnel, line, heatmap, grouped bar, box plot |
| All programs & services | Every indicator by district, change vs last year, service volumes by program and data element, top conditions | pivot table, bar, treemap, stacked area |
| District comparison | Map, ranking vs national, ANC vs skilled birth (bubble = births), district profiles, every indicator vs national | map, bar, bubble, radar, heatmap |
| Data quality | Reporting and on-time rates, completeness by data set and month, flags, outliers | big number, heatmap, line, bar, sunburst, table |
| About the data | How it's built and how to read it | text |

**Filters:** Area (national or one district, switches every trend), Indicator (drives the trend, ranking and map), Program area, Districts to compare, Data set, and Months.

![District comparison tab](docs/dashboard-districts.png)

## Data-quality checks

`marts.mart_data_quality_flags` lists every problem found, one row per flag:

| Check | Rule (default) |
|---|---|
| Late reporting | National monthly reporting rate below 75% for an active data set |
| Low completeness | District 12-month reporting rate below 70% |
| Data set not reported | A monthly data set with no reports in 12 months; left out of completeness averages |
| Coverage over 100% | District coverage above 100%, a sign the population denominator is too low |
| Outlier values | Facility value with modified z-score above 3 against its own history |

DHIS2 returns at most 500 outliers per request. The ETL asks district by district and records when a district hit that limit, and the flag then says the count is a minimum.

![Data quality tab](docs/dashboard-quality.png)

## Run it

Requirements: Python 3.12 with [uv](https://docs.astral.sh/uv/), PostgreSQL 14+ on localhost, Docker (for Superset).

```bash
cp .env.example .env          # then set passwords
make setup                    # Python dependencies
make db                       # create database and roles (PostgreSQL superuser, once)
make pipeline                 # migrate, extract from DHIS2, dbt build with tests
make superset                 # Superset on http://localhost:8089
make dashboard                # create the connection, datasets, charts, filters and dashboard
```

Other targets: `make test` (unit tests), `make lint`, `make freshness` (dbt source freshness), `make help`.

The dashboard is defined in code ([superset/bootstrap_dashboard.py](superset/bootstrap_dashboard.py)). Re-running it updates every chart in place and removes charts that are no longer defined.

## Deploy

The same server stack ([deploy/server](deploy/server)) runs on any Ubuntu server: PostgreSQL, Superset with a public read-only dashboard over HTTPS (Caddy, Let's Encrypt), and the nightly pipeline as a systemd timer.

| Target | Cost | How |
|---|---|---|
| [Oracle Cloud Always Free](deploy/oracle) | $0 | Ampere ARM VM (up to 4 OCPU, 24 GB) or the 1 GB x86 Micro, which hosts the live dashboard; servers under 2 GB get a smaller memory profile automatically. `HOST=<ip> ./deploy/oracle/deploy.sh` ships the last commit over SSH |
| [AWS](deploy/aws) | about $45–50/month | Terraform: EC2, Elastic IP, SSM Parameter Store secrets, no SSH port, daily snapshots |

## Scheduling and CI

[orchestration/airflow/dags/dhis2_mch_pipeline.py](orchestration/airflow/dags/dhis2_mch_pipeline.py) runs the pipeline nightly: extract → `dbt build` → source freshness, with retries.

GitHub Actions runs lint and unit tests on every push, then the whole pipeline against a throwaway PostgreSQL and the public DHIS2 demo, including every dbt test.

## Project layout

```
config/pipeline.yml          what to extract
etl/                         extract, load, migrate, run audit (python -m etl)
sql/migrations/              raw and meta schema DDL
dbt/                         staging, intermediate and marts models, seeds, tests, thresholds
superset/                    Docker setup, dashboard-as-code, public read-only role
deploy/server/               server stack shared by every deployment target
deploy/oracle/               Oracle Cloud Always Free deploy script and guide
deploy/aws/                  Terraform and deploy script for AWS
orchestration/airflow/       nightly DAG
scripts/bootstrap_db.sh      database and roles
tests/                       unit tests (no network or database needed)
```

## Notes on the demo data

The DHIS2 demo database is generated data. Some values are unrealistic: ANC 1 coverage above 100% in several districts, low immunization coverage, stock balances below zero, and 7 monthly data sets that never receive reports. The pipeline reports these as data-quality findings rather than hiding them. The demo's data starts in early 2025, so the first month of the 24-month window is nearly empty. Values change when the demo server is refreshed. The demo is also editable by anyone: its country-level unit has been renamed before, so the pipeline pins that label to "Sierra Leone" (`national_name` in [dbt_project.yml](dbt/dbt_project.yml)), and the district checks only cover districts with a boundary.

## License

MIT
