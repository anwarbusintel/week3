# Public dataset run evidence

The Airflow 3.4.1 `urbancart_daily` DAG was run on the supplied public pilot dataset. The 14 scheduled runs cover business dates 1–14 December 2026, with 13 successful runs and one expected quality-gate failure.

- Business date 7 December: `check_quality` failed with `HIGH_REJECTS:S08`; the downstream mart and report tasks did not run.
- Business date 10 December: the first run loaded 8,614 rows from 11 stores, with S10 missing. After copying the late S10 file from `data/landing_late/`, the replay loaded 9,179 rows from all 12 expected stores. A further replay produced an identical report.

| Report | Stores loaded | Rows loaded | Rejected rows | Duplicates | Missing stores |
|---|---:|---:|---:|---:|---|
| [Before replay](2026-12-10-before.json) | 11 | 8,614 | 71 | 2 | S10 |
| [After replay](2026-12-10-after.json) | 12 | 9,179 | 79 | 2 | None |

The original late file is kept in `data/landing_late/` for reproducibility. The Airflow run's logical date is the following morning (11 December for business date 10 December).
