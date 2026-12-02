# WP-DLC3 design: adaptive Listing Checker

Status: **approved by Caris 2026-12-03**, with: grouped findings list all affected CSV lines; unit conversion goes to the
backlog; spike the rule table, chart and profile upload/download in stlite first (all three worked); measure the largest
comfortable file and warn above it.

## 1. Goal
Work with any clinical-style CSV, wide or long, whatever its column names. The user says what the columns mean,
which rules apply and which breakdowns to see, and can save that as a study profile.
The site, the stlite `/app/` build, `build_site.py`, `deploy.sh` and "nothing is uploaded" all stay.

**Not in scope:** SAS/XPT/Excel input, merging several files (e.g. DM + VS), unit conversion, detecting rows that
should exist but don't, accounts or server storage.

## 2. Approach
| Option | Trade-off |
|---|---|
| **A. One long internal table + rules as data (chosen, as the WP asks)** | One set of checks for wide and long. Needs a mapping step. |
| B. Keep wide checks, pivot long files to wide | Smaller change, but pivoting loses duplicates and line numbers. |
| C. A validation library (e.g. pandera) | Another download in the browser; still need our own mapping, line numbers and UI. |

## 3. Data model
**Reading.** Python's `csv` module reads every cell as text and records the real line each record starts on, so line
numbers stay right with blank lines and multi-line cells (today's version gets those wrong). Header = line 1.

**Normalised table**, one row per measurement:

`line, subject, site, visit, visit_order, date, test, value, unit`

- Wide: each ticked measurement column becomes one row per CSV line (`test` = column name).
- Long: each CSV line is one row.
- A second date column (e.g. `consent_date`) is treated as a test named after the column, so "A before B" works on
  the same table.
- Only `test` and `value` are required. Without a subject, visit or site, the checks that need it are switched off
  and the screen says why.
- A **record** (what comparisons and per-subject rules work on) is one CSV line in wide data, and one
  subject + visit in long data.
- **Missing** = empty or spaces; also `NA`, `N/A`, `NaN`, `null`, except in the test column (`NA` can mean sodium).

**Visit order** (for "dates ascending"): a mapped visit-number column (e.g. `VISITNUM`), else the digits in the visit
label. Labels like `Screening` with neither: the check is skipped and the screen says so.

## 4. Format detection and mapping
- **Guess long** when there is a text column of repeating names plus a value column (by name such as `VSTESTCD`,
  `VSORRES`, `LBTESTCD`, `LBORRES`, or by content). Otherwise **wide**. The guess is shown with a toggle.
- **Roles:** subject, site, visit, visit number, visit date, other date, measurement (wide), test / value / unit
  (long), keep (profile only), ignore. Guessed from names (`USUBJID`, `SITEID`, `VISIT`, `VISITNUM`, `VSDTC`,
  `LBDTC`, `VSORRESU`, ...), then confirmed in dropdowns.
- **Known vitals** (names like `sbp`/`SYSBP`, `dbp`/`DIABP`, `HR`/`PULSE`, `temp_c`/`TEMP`, `weight_kg`/`WEIGHT`)
  get today's ranges and the DBP < SBP rule, all editable. **If the unit column says something else (°F, lb), no
  range is filled in** and a warning is shown.

## 5. Rules and breakdowns
| Rule | Settings | Finding name | Runs under breakdown |
|---|---|---|---|
| required | column or test | `missing_value` | Missing values |
| numeric range | min, max | `out_of_range`, `invalid_value` | Range checks |
| unique key | columns (default subject+visit+test) | `duplicate` | Duplicates |
| date order | A before B | `date_order`, `invalid_value` | Date checks |
| visit dates ascending | per subject | `dates_not_ascending` | Date checks |
| no future dates | date columns | `future_date` | Date checks |
| allowed values | list typed by the user | `not_allowed` | Custom rules |
| comparison | X `< <= > >= =` Y | `comparison` | Custom rules |

- `visit_before_consent` becomes `date_order`, and `dbp_ge_sbp` becomes `comparison`.
- **One finding per problem, not per row.** In long data a wrong visit date repeats on 5 rows, and a duplicated
  record duplicates 5 rows. Date and duplicate findings are grouped per subject + visit (the first offending line is
  reported). If only some tests are duplicated, the finding names them. This keeps the demo at **15 findings** in
  both formats.
- **"Identical" wide/long findings** means identical subject, visit, test, check and value. **Line numbers differ**,
  because the two files have different lines; each is tested against its own file.
- Comparisons in long data use the first row for each test in a record; extra rows are reported as duplicates.

**Breakdowns** (checkboxes, all on by default): Data profile, Missing values, Range checks, Duplicates, Date checks,
Custom rules, Per-subject view, Per-site summary, Distributions. An unticked one is never computed.

**Data profile** works on the original columns and needs no mapping: detected type, missing %, distinct count,
min/max/median, date range, top values, and **"possible outliers"** (outside 1.5 × IQR; not counted as findings).

## 6. Screens
One page, top to bottom:

```
[banner: Runs in your browser. Your file is never uploaded. ...]
SIDEBAR                     MAIN
 Data: upload CSV | demo     1. Format & mapping   guess: LONG  ( ) wide (•) long
   (wide / long / non-       |  column   | example | role ▼        |
    clinical)                |  USUBJID  | 001     | subject       |
 Study profile:              |  VSTESTCD | SYSBP   | test          |
   load (upload JSON)        2. Rules   [editable table: rule | target | min | max | other]
   save (download JSON)      3. Breakdowns   [x] Data profile [x] Missing [x] Range ...
   example: vitals-wide/long 4. Results: counts, filters, findings table, download CSV
                                then each ticked view
```
Sections 1 and 2 collapse once set. Distributions are Streamlit's built-in charts, one chosen test at a time.

## 7. Study profile file
```json
{
  "version": 1,
  "format": "long",
  "mapping": {"USUBJID": "subject", "VISIT": "visit", "VSDTC": "date",
              "VSTESTCD": "test", "VSORRES": "value", "VSORRESU": "unit"},
  "rules": [
    {"type": "range", "target": "SYSBP", "min": 70, "max": 200},
    {"type": "comparison", "left": "DIABP", "op": "<", "right": "SYSBP"},
    {"type": "unique", "columns": ["subject", "visit", "test"]}
  ],
  "breakdowns": ["profile", "missing", "range", "duplicates", "dates", "custom", "subject", "site", "charts"]
}
```
- In wide data, measurement and extra date columns are listed in `mapping` with those roles.
- Loading validates everything. A broken file or unknown `version` gives a clear message and changes nothing.
  Columns in the profile but not in the CSV are listed and skipped.
- A profile holds column names, test names and rules. It holds data values only if the user types them (allowed
  values); they are never filled in from the data.
- Two examples ship: `profiles/vitals-wide.json`, `profiles/vitals-long.json`.

## 8. Code and browser build
| File | Job |
|---|---|
| `normalize.py` | read CSV, detect format, guess mapping, build the long table |
| `autoprofile.py` | per-column data profile |
| `checks.py` (rewritten) | rules → findings; only for ticked breakdowns |
| `study_profile.py` | save, load, validate the JSON; vitals defaults |
| `app.py` | screens only |

- `checks_config.yaml` and the `pyyaml` dependency are removed: defaults live in code, changes live in the profile.
- `build_site.py` copies the new modules, demo CSVs and example profiles; a test checks that
  `site/app/index.html` mounts every one of them.
- No new packages. Charts use Altair, which stlite already downloads.
- **Risks to check first in the browser build:** the editable rule table (`st.data_editor`), charts, and profile
  upload/download.
- **Speed:** large files are unmeasured. I will time a 50,000-line file in the browser and state a practical limit.
- Landing page text, FAQ, screenshot, social image, README and LEARNING.md currently say "these ten columns";
  all get updated.

## 9. Demo data (all synthetic)
`demo_vitals.csv` (wide, as now), `demo_vitals_long.csv` (same data and same 15 errors, SDTM-style names, generated
by `make_data.py`), `demo_nonclinical.csv` (a small made-up stock list).

## 10. Tests and release
- Wide and long demo give identical findings; every injected error found, no false positives.
- Profile save → load round-trips exactly; unticked breakdowns don't run.
- Non-clinical CSV profiles cleanly.
- Messy input never crashes: empty file, header only, duplicate or blank column names, uneven rows, wrong encoding,
  all-blank columns.
- Line numbers match the CSV line, including after blank lines and multi-line cells.

Order: code and tests → local browser check → **`./deploy.sh` only when all tests pass and Caris has approved this
design** → privacy re-test on the live site (all breakdowns on, plus profile load and save).
