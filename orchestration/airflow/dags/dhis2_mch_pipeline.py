"""Nightly DHIS2 pipeline: extract to raw, then dbt build (models + tests).

Point PROJECT_DIR at the repository checkout on the Airflow worker.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow import DAG

try:  # Airflow 3
    from airflow.providers.standard.operators.bash import BashOperator
except ImportError:  # Airflow 2
    from airflow.operators.bash import BashOperator

PROJECT_DIR = os.getenv("DHIS2_MCH_PROJECT_DIR", "/opt/dhis2-mch-pipeline")

with DAG(
    dag_id="dhis2_mch_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule="0 2 * * *",
    catchup=False,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["dhis2", "etl", "dbt"],
) as dag:
    extract = BashOperator(task_id="extract", bash_command=f"cd {PROJECT_DIR} && make migrate extract")
    transform = BashOperator(task_id="dbt_build", bash_command=f"cd {PROJECT_DIR} && make transform")
    freshness = BashOperator(task_id="source_freshness", bash_command=f"cd {PROJECT_DIR} && make freshness")

    extract >> transform >> freshness
