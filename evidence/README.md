# Public dataset run evidence

The Airflow 3.4.1 `urbancart_daily` DAG was run on the supplied public pilot dataset. The 14 scheduled runs cover business dates 1–14 December 2026, with 13 successful runs and one expected quality-gate failure.

- Business date 7 December: `check_quality` failed with `HIGH_REJECTS:S08`; the downstream mart and report tasks did not run.
- Business date 10 December: the first run loaded 8,614 rows from 11 stores, with S10 missing. After copying the late S10 file from `data/landing_late/`, the replay loaded 9,179 rows from all 12 expected stores. A further replay produced an identical report.

| Report | Stores loaded | Rows loaded | Rejected rows | Duplicates | Missing stores |
|---|---:|---:|---:|---:|---|
| [Before replay](2026-12-10-before.json) | 11 | 8,614 | 71 | 2 | S10 |
| [After replay](2026-12-10-after.json) | 12 | 9,179 | 79 | 2 | None |

The original late file is kept in `data/landing_late/` for reproducibility. The Airflow run's logical date is the following morning (11 December for business date 10 December).

## Airflow UI screenshots

1. [DAG overview](../screenshots/01_dag_overview.png): schedule and 13 successful / 1 failed runs.
2. [Grid view](../screenshots/02_grid_view.png): 14 scheduled runs and task states.
3. [Successful run](../screenshots/03_successful_run.png): all six tasks succeeded.
4. [DAG graph](../screenshots/04_dag_graph.png): task dependencies and successful states.
5. [Quality gate failure](../screenshots/05_quality_gate_failure.png): `HIGH_REJECTS:S08` and blocked downstream tasks.
6. [Before late arrival](../screenshots/06_before_late_arrival.png): first `load_sales` attempt, 11 stores and 8,614 loaded rows.
7. [After late arrival](../screenshots/07_after_late_arrival.png): third `load_sales` attempt, 12 stores and 9,179 loaded rows.
