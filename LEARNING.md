# Learning notes: how this project works

Written for a beginner. Open the files next to this and look at the real code.

## 1. pandas DataFrames
A **DataFrame** is a table: rows, named columns, and an index that labels each row.
`pd.read_csv("data/demo_vitals.csv")` loads the CSV into one. `df["sbp"]` is one column (a *Series*);
`df.loc[5, "dbp"]` is one cell. In this project the index (0, 1, 2...) plus 2 is the `csv_line` shown in findings, so it matches the line number in Excel (line 1 is the header).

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
`check_dates_ascending` sorts each subject's visits by number, then uses `shift()` to line each visit up with the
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
- Anything slow should be cached: `@st.cache_data` on `run()` means the checks only re-run when the data changes, not on every click.
- `st.stop()` ends the run early (used when there is no data or columns are missing).
- Variables do not survive between runs (unless you use `st.session_state`; this app doesn't need to).

## 6. Why the checks are separate from the UI
`checks.py` knows nothing about Streamlit: you give it a DataFrame and get findings back. Reasons:
- **Testable**: pytest can call it directly in milliseconds. Testing code that is tangled with a web page is much harder.
- **Replaceable**: you could use the same checks from a command-line script or another app.
- **Readable**: `app.py` is only about showing things; `checks.py` is only about rules.
The thresholds live in `checks_config.yaml`, so changing a limit does not mean editing code.

## 7. How the tests prove the checks work
`make_data.py` builds clean synthetic data, then **deliberately breaks** specific cells and writes down exactly which
ones in `data/injected_errors.csv` (csv_line, column, error type). It uses a fixed random seed, so it is the same every time.
`tests/test_checks.py` runs all checks on that data and requires the findings to equal the injected list exactly:
- anything in the injected list but not found = a check is **missing** errors;
- anything found but not in the list = a **false positive** (a clean cell was flagged).
Both must be empty. Extra small tests cover edge cases: limits are inclusive (70 is fine, 69 is not), dbp equal to sbp is flagged,
unreadable dates/numbers are flagged.

A limit of this approach: the tests only prove the checks find the errors *we thought of and planted*.
They say nothing about real-world mistakes nobody imagined. And `tests/test_app.py` only proves the page loads and
doesn't crash; it does not check how it looks.
