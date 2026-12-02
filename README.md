# Data Listing Checker

A local web app: upload a CSV of clinical-style listing data (vitals) and it flags data issues.

**Synthetic or de-identified data only. Runs on localhost; nothing is sent anywhere**
(Streamlit usage statistics are switched off in `.streamlit/config.toml`).

## Setup

```bash
cd ~/listing-checker
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Then open http://localhost:8501. Tick "Use demo data" or upload your own CSV.

## Expected CSV columns

`subject_id, site, visit, visit_date, consent_date, sbp, dbp, heart_rate, temp_c, weight_kg`
(dates as `YYYY-MM-DD`, visits like `V1`, `V2`).

## Checks

| check | flags |
|---|---|
| `missing_value` | any blank cell |
| `invalid_value` | a date or number that cannot be read |
| `out_of_range` | a vital outside the limits in `checks_config.yaml` |
| `duplicate_visit` | the same subject_id + visit appearing again |
| `visit_before_consent` | visit_date earlier than consent_date |
| `dates_not_ascending` | a visit dated earlier than the subject's previous visit |
| `future_date` | visit_date or consent_date after today |
| `dbp_ge_sbp` | diastolic not lower than systolic |

`csv_line` is the line number in your file as Excel shows it (header = line 1, first data row = line 2).
It assumes no blank lines or multi-line cells in the file, which would shift the count.

## Demo data and tests

```bash
python make_data.py      # regenerates data/demo_vitals.csv and data/injected_errors.csv
python -m pytest -q      # every injected error must be found; no flags on clean rows
```

## Screenshot

TODO: add a screenshot of the app.
