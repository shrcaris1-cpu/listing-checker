# Data Listing Checker

Profile and check any clinical-style CSV, **wide** (one column per measurement) or **long** (one row per test).

**Live (runs in your browser): https://listing-checker.shrcaris1.workers.dev/**

## Privacy

- Online, the app runs **entirely in your browser** (Streamlit compiled to WebAssembly with [stlite](https://github.com/whitphx/stlite)). There is no server and no upload.
- The Python tooling is hosted on the same site (`vendor.py` fetches and checksum-verifies it at build time), so the page asks
  no third-party server for anything. That is code coming to you, not your data going out.
- Tested: after uploading a file **nothing is sent to any server**. The only attempts are to `stlite.invalid`, a name that cannot
  resolve (used internally by the download buttons). Method and evidence: [docs/privacy-check.md](docs/privacy-check.md).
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

Then open http://localhost:8501.

## Using it

1. Pick a demo or upload a CSV (header line needed).
2. **Format and mapping:** confirm wide or long, and give each column a role
   (`subject, site, visit, visit_number, date, other_date, measurement, test, value, unit, keep, ignore`).
   `date` is the visit date. Only `measurement`, `test`/`value` and date columns are checked; `keep` columns are
   profiled only.
3. **Rules:** edit the suggested ones.

| rule | finds | breakdown |
|---|---|---|
| `required` | `missing_value` | Missing values |
| `range` | `out_of_range`, `invalid_value` | Range checks |
| `unique` | `duplicate` | Duplicates |
| `date_order` (first must not be later than second) | `date_order` | Date checks |
| `ascending` | `dates_not_ascending` | Date checks |
| `no_future` | `future_date` | Date checks |
| `allowed` | `not_allowed` | Custom rules |
| `comparison` (`< <= > >= =`) | `comparison` | Custom rules |

4. **Breakdowns:** only the ticked ones are computed.
5. **Study profile:** save the format, mapping, rules and breakdowns as JSON; load it in the sidebar.
   Examples: `profiles/vitals-wide.json`, `profiles/vitals-long.json`.

One finding per problem: rows repeating the same problem for a subject + visit are grouped, and `csv_lines` lists
every affected line (header = line 1; blank lines and multi-line cells are counted correctly).

## Limits

- Dates: `YYYY-MM-DD` (optionally with time) or `17-Jun-2025` are always read. `DD/MM/YYYY`, `MM/DD/YYYY` or `YYYY/MM/DD`
  only when chosen under **Date format** (one choice for the whole file, saved in the study profile). Anything else is
  reported as invalid, not guessed.
- Incomplete dates (`2025`, `2025-06`, `Jun-2025`, `UN-Jun-2025`, `2025---17`) are reported as `incomplete_date` by the date
  rules and the Date checks breakdown. They are never filled in or compared.
- Blank, `NA`, `N/A`, `NaN` and `null` count as missing (not in the test-name column).
- No unit conversion; an unexpected unit means no default range (see `docs/backlog.md`).
- A row that should exist but does not (for example a test never recorded in long data) is not detected.
- In long data, comparisons use the first value of each test per subject + visit.
- Size: comfortable up to about **500,000 cells** (50,000 lines of 10 columns); the app warns above that. Measured in the
  browser build on a 4 GB laptop with 10-column wide files, one run each (upload to results / one click):
  5,000 lines 4 s / 3 s; 20,000: 10 s / 6 s; 50,000: 20 s / 13 s; 100,000: 36 s / 24 s. Larger was not tried.

## Demo data and tests

```bash
python make_data.py      # wide + long vitals (same 15 planted errors), a non-clinical CSV, the error list
python -m pytest -q
```

## Website (static, hosted on Cloudflare Workers static assets)

`site/` is the whole website: `index.html` (landing page), `app/` (the stlite app), `vendor/` (the browser runtime) and the SEO files.
`site/vendor/` is not in git. `python vendor.py` downloads it, checks every file against `vendor-manifest.json` and leaves out
stlite's unused chart and map libraries (`UNUSED` in that file). Run it once before previewing locally.
`site/app/` holds copies of the Python files, demo CSVs and example profiles (the list is in `build_site.py`), made by a script, never by hand:

```bash
python build_site.py     # run after changing any of those files; a test fails if the copies are stale
python3 -m http.server 8600 --directory site    # preview at http://localhost:8600
```

### Deploying

Push to `main`. Cloudflare Workers Builds then runs `bash build.sh` (install, tests, fetch and verify the runtime, build
`site/`) and, only if that succeeds, `npx wrangler@4.170.0 deploy` using `wrangler.jsonc`. The build uses Python 3.13.3
(`PYTHON_VERSION`) with `SKIP_DEPENDENCY_INSTALL=1`.

Fallback, only if Cloudflare's build is unavailable (deploys what is on your computer; the next push replaces it):

```bash
npx wrangler@4.170.0 login    # once; approve in the browser
./deploy.sh                   # fetches site/vendor, rebuilds site/app, runs the tests, deploys the Worker
```

## Screenshot

![Data Listing Checker](site/img/screenshot.webp)
