"""UrbanCart daily sales pipeline: yesterday's business date, loaded at 06:00."""
from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import DAG, Variable, get_current_context, task
from airflow.exceptions import AirflowFailException
from airflow.providers.standard.sensors.python import PythonSensor


def _business_date(logical_date):
    return pendulum.instance(logical_date).in_timezone("Asia/Tashkent").date() - timedelta(days=1)


def _landing():
    from pathlib import Path
    return Path(Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing"))


def _connection():
    from airflow.providers.postgres.hooks.postgres import PostgresHook
    return PostgresHook(postgres_conn_id="urbancart_dw").get_conn()


def _sales_ready(logical_date, **kwargs):
    from urbancart.files import sales_ready
    share = float(Variable.get("urbancart_min_store_share", default="0.8"))
    return sales_ready(_landing(), _business_date(logical_date), share)


with DAG(
    dag_id="urbancart_daily",
    schedule="0 6 * * *",
    start_date=pendulum.datetime(2026, 12, 2, tz="Asia/Tashkent"),
    end_date=pendulum.datetime(2026, 12, 15, 6, tz="Asia/Tashkent"),
    catchup=True,
    max_active_runs=1,
    default_args={"owner": "data-team", "retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["urbancart"],
) as dag:
    wait_for_sales = PythonSensor(
        task_id="wait_for_sales",
        python_callable=_sales_ready,
        mode="reschedule",
        poke_interval=600,
        timeout=10800,
    )

    @task(task_id="create_tables", do_xcom_push=False)
    def create():
        from contextlib import closing
        from urbancart.warehouse import create_tables
        with closing(_connection()) as conn:
            create_tables(conn)

    @task(task_id="load_sales")
    def load():
        from contextlib import closing
        from urbancart import files, transform, warehouse
        day = _business_date(get_current_context()["logical_date"])
        landing = _landing()
        expected = set(files.expected_stores(landing, day))
        catalog = transform.load_catalog(landing)
        batches = {
            store: transform.read_sales_file(path, day, catalog)
            for store, path in files.list_sales_files(landing, day).items()
            if store in expected
        }
        with closing(_connection()) as conn:
            warehouse.load_sales(conn, day, batches)
        return {"business_date": day.isoformat(), "stores": len(batches),
                "rows_loaded": sum(len(batch.rows) for batch in batches.values())}

    @task(task_id="check_quality", retries=0, do_xcom_push=False)
    def quality():
        from contextlib import closing
        from urbancart.warehouse import check_quality
        day = _business_date(get_current_context()["logical_date"])
        maximum = float(Variable.get("urbancart_max_reject_rate", default="0.05"))
        with closing(_connection()) as conn:
            problems = check_quality(conn, day, maximum)
        if problems:
            raise AirflowFailException("; ".join(problems))

    @task(task_id="build_daily_summary", do_xcom_push=False)
    def summarize():
        from contextlib import closing
        from urbancart.warehouse import build_daily_summary
        day = _business_date(get_current_context()["logical_date"])
        with closing(_connection()) as conn:
            build_daily_summary(conn, day)

    @task(task_id="write_report", do_xcom_push=False)
    def publish():
        import json
        from contextlib import closing
        from pathlib import Path
        from urbancart import files, report
        day = _business_date(get_current_context()["logical_date"])
        landing = _landing()
        expected = files.expected_stores(landing, day)
        found = files.list_sales_files(landing, day)
        with closing(_connection()) as conn:
            result = report.build_report(conn, day, expected, found)
        directory = Path(Variable.get("urbancart_reports_dir", default="/opt/airflow/reports"))
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / f"{day.isoformat()}.json"
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        temporary.replace(destination)

    create_tables_task = create()
    load_task = load()
    quality_task = quality()
    summary_task = summarize()
    report_task = publish()
    [wait_for_sales, create_tables_task] >> load_task >> quality_task >> summary_task >> report_task
