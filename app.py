"""Data Listing Checker: upload a vitals CSV, see data issues. Runs locally; nothing is sent anywhere."""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

import checks

DEMO = Path(__file__).parent / "data" / "demo_vitals.csv"

st.set_page_config(page_title="Data Listing Checker", layout="wide")
st.title("Data Listing Checker")
if sys.platform == "emscripten":  # running in the browser via stlite/Pyodide
    st.warning("Runs in your browser. Your file is never uploaded. Use synthetic or de-identified data only.")
else:
    st.warning("Synthetic or de-identified data only. Runs locally.")

with st.sidebar:
    upload = st.file_uploader("Upload a CSV", type="csv")
    use_demo = st.checkbox("Use demo data", value=upload is None, disabled=upload is not None)

if upload is not None:
    df = pd.read_csv(upload)
elif use_demo:
    df = pd.read_csv(DEMO)
else:
    st.info("Upload a CSV or tick “Use demo data” in the sidebar.")
    st.stop()

missing_cols = [c for c in checks.REQUIRED_COLUMNS if c not in df.columns]
if missing_cols:
    st.error(f"CSV is missing required columns: {', '.join(missing_cols)}")
    st.stop()


@st.cache_data
def run(frame):
    return checks.run_all_checks(frame)


findings = run(df)
findings.insert(1, "site", df.loc[findings["csv_line"] - 2, "site"].to_numpy())  # csv_line = index + 2

c1, c2, c3 = st.columns(3)
c1.metric("Rows", len(df))
c2.metric("Subjects", df["subject_id"].nunique())
c3.metric("Findings", len(findings))
st.caption("Findings by check")
st.dataframe(findings["check"].value_counts().rename_axis("check").reset_index(name="findings"),
             hide_index=True)

st.subheader("Findings")
f1, f2 = st.columns(2)
pick_check = f1.multiselect("Check", checks.CHECK_NAMES)
pick_site = f2.multiselect("Site", sorted(df["site"].dropna().unique()))
shown = findings
if pick_check:
    shown = shown[shown["check"].isin(pick_check)]
if pick_site:
    shown = shown[shown["site"].isin(pick_site)]
st.dataframe(shown, hide_index=True, width="stretch")
st.download_button("Download findings (CSV)", findings.to_csv(index=False), "findings.csv", "text/csv")

st.subheader("Per-subject view")
subject = st.selectbox("Subject", sorted(df["subject_id"].dropna().unique()))
rows = df[df["subject_id"] == subject]
rows = rows.set_axis(pd.Index(rows.index + 2, name="csv_line"))  # same numbering as the findings
flags = findings[findings["csv_line"].isin(rows.index)]


def highlight(frame):
    css = pd.DataFrame("", index=frame.index, columns=frame.columns)
    for _, f in flags.iterrows():
        for col in f["column"].split("+"):  # duplicate findings name "subject_id+visit"
            css.loc[f["csv_line"], col] = "background-color: #ffb3b3; color: #000"
    return css


shown_rows = rows.style.apply(highlight, axis=None).format(lambda v: f"{v:g}" if isinstance(v, float) else v, na_rep="")
st.dataframe(shown_rows, width="stretch")
st.caption(f"{len(flags)} flagged cell(s) for {subject}; highlighted in red.")
