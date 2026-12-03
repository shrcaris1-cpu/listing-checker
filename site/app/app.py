"""Data Listing Checker: screens only. Runs locally / in your browser; nothing is sent anywhere."""
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

import autoprofile
import checks
import normalize
import study_profile
from normalize import esc, safe_csv

ROOT = Path(__file__).parent
DEMOS = {"Vitals, wide": "data/demo_vitals.csv", "Vitals, long": "data/demo_vitals_long.csv",
         "Non-clinical stock list": "data/demo_nonclinical.csv"}
EXAMPLES = {"none": None, "vitals-wide": "profiles/vitals-wide.json", "vitals-long": "profiles/vitals-long.json"}
COMFORTABLE_CELLS = 500_000  # lines x columns; measured in the browser build, see README
CHECK_BREAKDOWNS = {b for b, _ in checks.CHECKS.values()}


def digest(*parts):
    return hashlib.sha1(repr(parts).encode()).hexdigest()[:10]


@st.cache_data
def read(data):
    return normalize.read_table(data)


@st.cache_data
def to_long(data, fmt, mapping_json):
    return normalize.normalize(read(data)[0], fmt, json.loads(mapping_json))


@st.cache_data
def find(data, fmt, mapping_json, rules_json, chosen, date_format):
    return checks.run_checks(to_long(data, fmt, mapping_json), json.loads(rules_json), set(chosen),
                             date_format=date_format)


@st.cache_data
def describe(data, date_format):
    return pd.DataFrame(autoprofile.profile_columns(read(data)[0], date_format), columns=autoprofile.PROFILE_COLUMNS)


st.set_page_config(page_title="Data Listing Checker", layout="wide")
st.title("Data Listing Checker")
if sys.platform == "emscripten":  # running in the browser via stlite/Pyodide
    st.warning("Runs in your browser. Your file is never uploaded. Use synthetic or de-identified data only.")
else:
    st.warning("Synthetic or de-identified data only. Runs locally.")

with st.sidebar:
    st.header("Data")
    upload = st.file_uploader("Upload a CSV", type="csv")
    demo = st.selectbox("Demo data", list(DEMOS), disabled=upload is not None, key="demo")
    st.header("Study profile")
    profile_file = st.file_uploader("Load a profile (JSON)", type="json")
    example = st.selectbox("Or use an example", list(EXAMPLES), disabled=profile_file is not None, key="example")
    save_slot = st.empty()

data = upload.getvalue() if upload is not None else (ROOT / DEMOS[demo]).read_bytes()
try:
    df, file_warnings = read(data)
except ValueError as e:
    st.error(esc(e))
    st.stop()
for message in file_warnings:
    st.warning(esc(message))
if df.empty:
    st.error("The file has a header line but no data rows.")
    st.stop()
if df.size > COMFORTABLE_CELLS:
    st.warning(f"Large file: {len(df):,} data lines x {len(df.columns)} columns. Above about {COMFORTABLE_CELLS:,} "
               f"cells (for example {COMFORTABLE_CELLS // 10:,} lines of 10 columns) the browser version gets slow and "
               "may run out of memory. Consider checking it in parts.")

profile, profile_text = None, ""
if profile_file is not None:
    profile_text = profile_file.getvalue().decode("utf-8-sig", errors="replace")
elif EXAMPLES[example]:
    profile_text = (ROOT / EXAMPLES[example]).read_text()
if profile_text:
    try:
        profile = study_profile.loads(profile_text)
    except study_profile.ProfileError as e:
        st.error(f"Profile not loaded. {esc(e)}")
        profile_text = ""
source = digest(data, profile_text)  # new file or profile -> widgets start from their new defaults

with st.expander("1. Format and column mapping", expanded=True):
    guess = normalize.guess_format(df)
    formats = ["wide", "long"]
    fmt = st.radio("Format", formats, index=formats.index(profile["format"] if profile else guess), horizontal=True,
                   key=f"format-{source}", captions=["one column per measurement", "one row per test"])
    st.caption(f"Detected: {guess}. Change it if that is wrong.")
    roles = normalize.guess_mapping(df, fmt)
    if profile and fmt == profile["format"]:
        roles = {c: profile["mapping"].get(c, "keep") for c in df.columns}
        absent = [c for c in profile["mapping"] if c not in df.columns]
        if absent:
            st.warning(f"In the profile but not in this file (skipped): {esc(', '.join(absent))}")
    examples = [next((v for v in df[c] if str(v).strip()), "") for c in df.columns]
    table = st.data_editor(
        pd.DataFrame({"column": list(df.columns), "example": examples, "role": [roles[c] for c in df.columns]}),
        column_config={"role": st.column_config.SelectboxColumn("role", options=normalize.ROLES, required=True)},
        disabled=["column", "example"], hide_index=True, key=f"mapping-{source}-{fmt}")
    mapping = {c: r if r in normalize.ROLES else "keep" for c, r in zip(table["column"], table["role"])}
    problems = normalize.mapping_problems(fmt, mapping)
    for problem in problems:
        st.error(esc(problem))
    order = list(normalize.DATE_FORMATS)
    date_format = st.selectbox(
        "Date format", order, index=order.index(profile["date_format"] if profile else "auto"), key=f"dates-{source}",
        format_func=lambda f: "Auto: only 2025-06-17 or 17-Jun-2025" if f == "auto" else f,
        help="Applies to every date column. 2025-06-17 and 17-Jun-2025 are always read. "
             "03/04/2025 is read only when you say which part is the day.")
slash = [c for c, r in mapping.items() if r in ("date", "other_date") and normalize.slash_dates(df[c]).any()]
# fixed placeholders: a message that appears above a panel must not shift it, or Streamlit closes the panel
date_note, rules_note = st.empty(), st.empty()
if slash and date_format == "auto":
    date_note.warning(f"Dates written with slashes in: {esc(', '.join(slash))}. Day and month cannot be told apart safely, "
               "so they are reported as invalid. Choose the 'Date format' under '1. Format and column mapping'.")

mapping_json = json.dumps(mapping)
long = to_long(data, fmt, mapping_json) if not problems else pd.DataFrame(columns=normalize.LONG_COLUMNS)

# Rules live in session state so that they survive mapping changes. A new file or profile starts again.
defaults, rule_warnings = study_profile.default_rules(long)
available = study_profile.available_names(long, mapping)
signature = digest(fmt, mapping)
state = st.session_state.get("rules-state")
if state is None or state["source"] != source:
    rows = study_profile.rules_to_rows(profile["rules"] if profile else defaults)
    state = {"source": source, "signature": None if problems else signature, "rows": rows, "now": rows,
             "parked": [], "seen": set() if problems else available, "names": list(long["test"].unique()), "revision": 0}
    if profile and problems:
        state["seen"] = None  # decided at the first usable mapping, without adding defaults to the profile's rules
    st.session_state["rules-state"] = state
elif state["signature"] != signature and not problems:
    seen = available if state["seen"] is None else state["seen"]
    rows, parked, seen = study_profile.carry_rows(state["now"], state["parked"], seen, available, defaults)
    state.update(signature=signature, rows=rows, now=rows, parked=parked, seen=seen,
                 names=list(long["test"].unique()), revision=state["revision"] + 1)
if state["parked"]:
    gone = "; ".join(study_profile.describe_row(r) for r in state["parked"])
    rules_note.warning(f"Rules removed because their column or test is no longer mapped: {esc(gone)}. "
               "They come back if you map it again.")

with st.expander("2. Rules", expanded=False):
    for message in [] if profile else rule_warnings:
        st.warning(esc(message))
    frame = pd.DataFrame(state["rows"], columns=study_profile.EDITOR_COLUMNS)
    frame = frame.astype({"min": "float", "max": "float"})
    names = list(dict.fromkeys(state["names"] + checks.IDENTIFIERS
                               + [n for n in frame[["target", "other"]].to_numpy().ravel()
                                  if isinstance(n, str) and n]))  # newer pandas leaves blanks as NaN
    st.caption("Edit, add (bottom line) or delete rules. They are kept when you change the column mapping; a new file "
               "starts again, so save a profile to keep your work. "
               "'values' holds allowed values, or the key columns of a unique rule.")
    edited = st.data_editor(
        frame, num_rows="dynamic", hide_index=True, key=f"rules-{source}-{state['revision']}",
        column_config={
            "type": st.column_config.SelectboxColumn("type", options=list(checks.CHECKS), required=True),
            "target": st.column_config.SelectboxColumn("column / test", options=names),
            "op": st.column_config.SelectboxColumn("operator", options=list(checks.OPERATORS)),
            "other": st.column_config.SelectboxColumn("compared with / after", options=names),
            "min": st.column_config.NumberColumn("min"), "max": st.column_config.NumberColumn("max"),
            "values": st.column_config.TextColumn("values (comma separated)")})
    state["now"] = edited.to_dict("records")
    rules, rule_problems = study_profile.rows_to_rules(state["now"])
    for problem in rule_problems:
        st.warning(esc(problem))
    st.caption("date_order: 'column / test' must not be later than 'compared with / after'.")

st.subheader("3. Breakdowns")
default_on = profile["breakdowns"] if profile else list(checks.BREAKDOWNS)
boxes = st.columns(3)
chosen = [name for i, (name, label) in enumerate(checks.BREAKDOWNS.items())
          if boxes[i % 3].checkbox(label, value=name in default_on, key=f"breakdown-{name}-{source}")]

save_slot.download_button("Save profile (JSON)", study_profile.dumps(study_profile.make(fmt, mapping, rules, chosen, date_format)),
                          "study-profile.json", "application/json")

st.header("4. Results")
col = {}
for column, role in mapping.items():
    col.setdefault(role, column)
if problems:
    findings, notes = pd.DataFrame(columns=checks.FINDING_COLUMNS), []
    st.info("Fix the column mapping above to run the checks.")
else:
    findings, notes = find(data, fmt, mapping_json, json.dumps(rules), tuple(chosen), date_format)

c1, c2, c3 = st.columns(3)
c1.metric("CSV rows", len(df))
c2.metric("Subjects", long.loc[long["subject"] != "", "subject"].nunique() if "subject" in col else "–")
c3.metric("Findings", len(findings))
absent = [role for role in ("subject", "visit") if role not in col]
if absent and not problems:
    st.info(f"No column is marked as {' or '.join(absent)}, so there is no default duplicate or visit-order check.")
for note in notes:
    st.info(esc(note))

if not CHECK_BREAKDOWNS & set(chosen):
    st.caption("No check breakdown is ticked.")
elif not problems:
    st.dataframe(findings["check"].value_counts().rename_axis("check").reset_index(name="findings"), hide_index=True)
    st.subheader("Findings")
    f1, f2 = st.columns(2)
    pick_check = f1.multiselect("Check", sorted(findings["check"].unique()))
    pick_site = f2.multiselect("Site", sorted(s for s in findings["site"].unique() if s))
    shown = findings
    if pick_check:
        shown = shown[shown["check"].isin(pick_check)]
    if pick_site:
        shown = shown[shown["site"].isin(pick_site)]
    st.dataframe(shown, hide_index=True, width="stretch")
    st.download_button("Download findings (CSV)", safe_csv(findings), "findings.csv", "text/csv")

if "profile" in chosen:
    st.subheader("Data profile")
    st.dataframe(describe(data, date_format), hide_index=True, width="stretch")
    st.caption("'Possible outliers' lie more than 1.5 × the interquartile range outside the middle half. "
               "They are a hint to look, not errors, and are not counted as findings.")

if "site" in chosen:
    st.subheader("Per-site summary")
    if "site" not in col or problems:
        st.info("Mark a column as 'site' to see this.")
    else:
        lines = long.drop_duplicates("line")
        where = lines["site"].replace("", "(blank)")
        summary = pd.DataFrame({"csv_rows": where.value_counts()})
        if "subject" in col:
            summary["subjects"] = lines.groupby(where)["subject"].nunique()
        if len(findings):
            counts = pd.crosstab(findings["site"].replace("", "(blank)"), findings["check"])
            summary = summary.join(counts).fillna(0).astype(int)
        st.dataframe(summary.sort_index().rename_axis("site").reset_index(), hide_index=True)

if "subject" in chosen:
    st.subheader("Per-subject view")
    if "subject" not in col or problems:
        st.info("Mark a column as 'subject' to see this.")
    else:
        ids = df[col["subject"]].str.strip()
        subject = st.selectbox("Subject", sorted(set(ids) - {""}), key=f"subject-{digest(source, mapping)}")
        rows = df[ids == subject]
        if len(rows) > 500:
            st.caption(f"Showing the first 500 of {len(rows)} lines.")
            rows = rows.head(500)
        rows = rows.rename_axis("csv_line" if "csv_line" not in rows.columns else "csv_line_number")
        mine = findings[findings["subject"] == subject]
        id_columns = [col[r] for r in ("subject", "visit") if r in col]

        def cells(test):
            """Which original columns hold the value a finding is about."""
            if test == normalize.VISIT_DATE and "date" in col:
                return [col["date"]]
            if test in checks.IDENTIFIERS and test in col:
                return [col[test]]
            if mapping.get(test) == "other_date" or (fmt == "wide" and mapping.get(test) == "measurement"):
                return [test]
            if fmt == "long" and test and (long["test"] == test).any():
                return [col["value"]]
            return id_columns  # duplicates concern the whole record

        def highlight(shown_rows):
            css = pd.DataFrame("", index=shown_rows.index, columns=shown_rows.columns)
            for f in mine.itertuples():
                at = [n for n in map(int, f.csv_lines.split(", ")) if n in css.index]
                css.loc[at, cells(f.test)] = "background-color: #ffb3b3; color: #000"
            return css

        st.dataframe(rows.style.apply(highlight, axis=None), width="stretch")
        st.caption(f"{len(mine)} finding(s) for {esc(subject)}; the cells concerned are highlighted in red.")

if "charts" in chosen:
    st.subheader("Distributions")
    values = long[long["kind"] == "value"]
    if values.empty:
        st.info("Mark measurement columns (wide) or test and value columns (long) to see charts.")
    elif st.toggle("Show chart", key="show-chart"):  # off until asked: drawing it slows the first load
        test = st.selectbox("Column / test", list(values["test"].unique()), key=f"chart-{digest(source, mapping)}")
        present = values.loc[(values["test"] == test) & (values["value"] != ""), "value"]
        x = normalize.numbers(present)
        if present.empty:
            st.info("All values are blank.")
        else:
            if x.notna().mean() >= 0.9:
                x = x[x.abs() != float("inf")].dropna()
                if x.nunique() > 20:
                    counts = pd.cut(x, 20).value_counts(sort=False)  # keeps empty bins, so gaps stay visible
                    counts.index = [round(i.mid, 2) for i in counts.index]
                else:
                    counts = x.value_counts().sort_index()
            else:
                counts = present.value_counts().head(20)
            st.bar_chart(pd.DataFrame({"value": counts.index, "count": counts.to_numpy()}), x="value", y="count")
