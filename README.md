# Data Listing Checker

Upload a CSV of clinical-style listing data (vitals) and it flags data issues.

**Live (runs in your browser): https://listing-checker.pages.dev/**

## Privacy

- Online, the app runs **entirely in your browser** (Streamlit compiled to WebAssembly with [stlite](https://github.com/whitphx/stlite)). There is no server and no upload.
- The page downloads Python tooling from public CDNs (jsDelivr, PyPI) when it loads. That is code coming to you, not your data going out.
- Tested: after uploading a file the browser made **zero** network requests. Method and evidence: [docs/privacy-check.md](docs/privacy-check.md).
- **Synthetic or de-identified data only.** Running in a browser does not make real patient data safe to use here.
- Running locally, nothing is sent anywhere either (Streamlit usage statistics are switched off in `.streamlit/config.toml`).

## Run locally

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

## Website (static, hosted on Cloudflare Pages)

`site/` is the whole website: `index.html` (landing page), `app/` (the stlite app) and the SEO files.
`site/app/` holds copies of `app.py`, `checks.py`, `checks_config.yaml` and the demo CSV, made by a script, never by hand:

```bash
python build_site.py     # run after changing any of those files; a test fails if the copies are stale
python3 -m http.server 8600 --directory site    # preview at http://localhost:8600
```

Deploy (Cloudflare Pages Direct Upload; the project is not linked to GitHub):

```bash
npx wrangler@4.170.0 login    # once; approve in the browser
./deploy.sh                   # rebuilds site/app, runs the tests, uploads site/
```

## Screenshot

![Data Listing Checker](site/img/screenshot.webp)
