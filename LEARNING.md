# Learning notes: how this project works

Written for a beginner. Open the files next to this and look at the real code.

## 1. pandas DataFrames
A **DataFrame** is a table: rows, named columns, and an index that labels each row.
`pd.read_csv("data/demo_vitals.csv")` loads the CSV into one. `df["sbp"]` is one column (a *Series*);
`df.loc[5, "dbp"]` is one cell. In this project the table read from a CSV is indexed by the **CSV line number** of each record (line 1 is the header), so findings match what you see in Excel.

A blank cell becomes `NaN` ("not a number"). It is not equal to anything, not even itself; use `isna()` to test for it.
That is also why a CSV column with a blank turns `122` into `122.0`: NaN needs a float column.

## 2. Filtering
A comparison gives a True/False column, and you can use it to pick rows:

```python
bad = df["sbp"] > 200        # True/False per row
df[bad]                      # only the True rows
df.index[bad]                # just their row labels (what checks.py collects)
```
`&` is "and", `|` is "or" (use brackets: `(a < 1) | (a > 5)`). NaN compared to anything gives False,
so a missing value is not reported as "out of range"; the missing-value check reports it instead.

## 3. groupby
`df.groupby("subject_id")` splits the table into one piece per subject and lets you do something to each piece.
`check_ascending` takes the latest date of each subject + visit (`groupby([...]).max()`), then uses `shift()` to line each visit up with the
previous one and compares the dates. `value_counts()` (findings per check in the app) is a quick count of each value.

## 4. Dates
Text like `"2025-06-17"` cannot be compared sensibly as dates until it is converted:
`pd.to_datetime(col, errors="coerce")`. `errors="coerce"` turns anything unreadable into `NaT` (the date version of NaN)
instead of crashing. A date that is *present but unreadable* is then reported as `invalid_value`, so it is not silently skipped.
The "future date" check compares against today's date. Tests pin "today" to a fixed day so they give the same answer every run.

## 5. How Streamlit works: it reruns the script
Streamlit runs `app.py` **from top to bottom every time** you click, type or upload. There is no event loop to write.
Each widget (`st.selectbox`, `st.multiselect`...) returns its current value, and the lines below use it.
Consequences:
- Anything slow should be cached: `@st.cache_data` on `find()` means the checks only re-run when the data changes, not on every click.
- `st.stop()` ends the run early (used when there is no data or columns are missing).
- Variables do not survive between runs (unless you use `st.session_state`). Widgets remember their value by `key`, so this app puts a fingerprint of the file and
  profile into each key: a new file gives fresh widgets with new defaults.

## 6. Why the checks are separate from the UI
`checks.py` knows nothing about Streamlit: you give it a DataFrame and get findings back. Reasons:
- **Testable**: pytest can call it directly in milliseconds. Testing code that is tangled with a web page is much harder.
- **Replaceable**: you could use the same checks from a command-line script or another app.
- **Readable**: `app.py` is only about showing things; `checks.py` is only about rules.
The limits are data (rules), not code: see section 14.

## 7. How the tests prove the checks work
`make_data.py` builds clean synthetic data, then **deliberately breaks** specific cells and writes down exactly which
ones in `data/injected_errors.csv` (subject, visit, test, check, and the CSV lines in each format). It uses a fixed random seed, so it is the same every time.
`tests/test_checks.py` runs all checks on that data and requires the findings to equal the injected list exactly:
- anything in the injected list but not found = a check is **missing** errors;
- anything found but not in the list = a **false positive** (a clean cell was flagged).
Both must be empty. Extra small tests cover edge cases: limits are inclusive (70 is fine, 69 is not), dbp equal to sbp is flagged,
unreadable dates/numbers are flagged.

A limit of this approach: the tests only prove the checks find the errors *we thought of and planted*.
They say nothing about real-world mistakes nobody imagined. And `tests/test_app.py` only proves the page loads and
doesn't crash; it does not check how it looks.

## 8. Putting it online without a server (WebAssembly, Pyodide, stlite)
Normally a Streamlit app needs a computer running Python all the time (a server), and every uploaded file travels to it.
This project avoids that:
- **WebAssembly (Wasm)** is a compact code format that browsers can run at near-native speed, safely sandboxed. It lets
  languages other than JavaScript run inside a web page.
- **Pyodide** is the real Python interpreter, plus libraries such as pandas, compiled to WebAssembly. A page can download it
  and run Python code locally.
- **stlite** is Streamlit rebuilt on top of Pyodide. `site/app/index.html` calls `mount({...})` and gives it our files;
  Streamlit then runs inside the visitor's browser, in a background thread (a Web Worker). Same `app.py`, no server.
Consequences: starting is slow (it downloads and boots Python; about 40 s the first time and 19 s later on a modest laptop); your file is read by code running on *your*
machine, so it is never uploaded; and some things differ from a normal server (for example `sys.platform == "emscripten"`
is how `app.py` knows it is running in the browser and shows the matching banner).
Pin the stlite version (`@1.13.0`) so a new release cannot silently change behaviour.

## 9. Static hosting and deploying by `git push`
A **static site** is just files (HTML, CSS, images, Python source). Cloudflare Workers static assets serves the folder
`site/` from servers around the world: no code of ours runs there, which is cheap, fast and has very little to attack.

Deploying is `git push`. Cloudflare fetches the repository, runs `build.sh` (install, **tests**, fetch the runtime,
build `site/`) and publishes only if every step succeeded. `wrangler.jsonc` says what to publish. A failing test therefore
blocks a release without anyone having to remember to run it.

`site/app/` holds committed copies of the app files, made by `build_site.py`; `tests/test_site.py` fails if one is stale.

## 10. Why there is a landing page for SEO
`/app/` is a blank loading screen until JavaScript and Python have started. A search engine sees almost nothing there.
`site/index.html` is plain HTML that works with no JavaScript: a title, a description, headings, the list of checks, an FAQ, and
`schema.org` structured data that says "this is a free software application". That is what people find in search, and its big button
leads to the app. The `<title>`, `meta description`, canonical URL and Open Graph image control how it appears in results and when shared.
`sitemap.xml` lists the pages; `robots.txt` points crawlers to it. The app page is marked `noindex` because it has no content to index.

## 11. Testing a privacy claim
"Your file is never uploaded" is easy to write and hard to trust. `docs/privacy-check.md` shows how to test it: record every network request
the browser makes, upload a file, and look at what happens next. Two tricks make it convincing: a **marker** string inside the file you can
search for in every request, and a **positive control**, deliberately sending the marker to prove the recorder would have caught it.
Limits: this proves one run, in one browser, for this version. Re-test after upgrading stlite.

## 12. Wide and long: two shapes of the same data
**Wide** has one row per subject visit and one column per measurement:

| subject | visit | sbp | dbp |
|---|---|---|---|
| A | V1 | 120 | 80 |

**Long** has one row per measurement, with the name in one column and the number in another (how CDISC SDTM stores vitals):

| USUBJID | VISIT | VSTESTCD | VSORRES |
|---|---|---|---|
| A | V1 | sbp | 120 |
| A | V1 | dbp | 80 |

Wide is easy to read. Long can take any new test without a new column.

## 13. Normalising: melt and pivot
Writing every check twice would be slow and the two versions would drift. `normalize.py` turns **both** shapes into one
long table (`line, record, subject, site, visit, ..., test, value, unit`), and the checks only ever see that.

In pandas, wide to long is **melt** and long to wide is **pivot**:

```python
long = wide.melt(id_vars=["subject", "visit"], var_name="test", value_name="value")
wide = long.pivot(index=["subject", "visit"], columns="test", values="value")
```
`pivot` fails if a subject + visit + test appears twice, which is exactly what a duplicate is. And neither remembers CSV
line numbers. So `normalize.py` does the melt by hand: one small table per measurement column, each carrying `line`,
then `pd.concat` and sort. `record` says what belongs together (a line in wide data, a subject + visit in long data),
which is how "DBP < SBP" can be checked in both.

Identical results from both shapes are a strong test: `test_wide_and_long_give_identical_findings`.

## 14. Config-driven design
Before, the program *contained* the rules ("sbp must be 70-200", "the column is called visit_date"). Now the program only
knows **kinds** of rules; which ones, on which columns, with which numbers, is **data**: a list of small dictionaries,
saved as JSON in a study profile.
- A new study needs a new profile, not new code.
- The same file can be reviewed, versioned and shared. The `version` field lets a later program recognise an old file.
- The price: data from a file can be wrong or hostile, so `study_profile.loads` checks every field before use, and text
  from files is escaped before it is shown (`normalize.esc`) or written to a spreadsheet (`normalize.safe_csv`).
- `checks.CHECKS` is a table from rule type to (breakdown, function). Unticked breakdowns are simply never looked up,
  and adding a rule type means one function and one line.

## 15. Making a slow start faster
- **Measure first, in two cases.** A first visit is mostly downloading; a repeat visit downloads nothing, so what is
  left is the computer's own work. A fix for one can do nothing for the other (see `docs/performance.md`).
- **Precompiled Python.** Python turns `.py` source into `.pyc` before running it. In the browser that happened again on
  every visit; shipping `.pyc` files removed it.
- **Cache forever, safely.** If a version number is part of the address, a file at that address never changes and the
  browser may keep it for a year.
- **Checksums.** The runtime is not stored in git. `vendor.py` downloads it at build time and compares the SHA-256 of
  every file with `vendor-manifest.json`; one different byte stops the build. A checksum is a fingerprint of a file.
- **Self-hosting** means visitors' browsers talk to one server instead of several, which also makes the privacy claim simpler.

## 16. Never invent data: incomplete and ambiguous dates
A parser that is helpful can be wrong silently. pandas reads `2025-06` as 1 June 2025, so a visit "in June" could look
earlier than a consent signed on 20 June. The checker now accepts only **full** dates for comparisons, reports partial
ones as `incomplete_date`, and asks the user which order `03/04/2025` is in. Filling in missing parts (imputation) is a
decision with rules of its own, which a checking tool should leave to people.
