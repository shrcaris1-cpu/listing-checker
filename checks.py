"""Data checks for a vitals listing. Pure pandas: no Streamlit, so tests can call it directly.

Every check takes a DataFrame and returns a list of findings (dicts with FINDING_COLUMNS).
'csv_line' is the line number in the CSV file as Excel shows it (header = line 1, first data row = line 2).
"""
from datetime import date
from pathlib import Path

import pandas as pd
import yaml

REQUIRED_COLUMNS = ["subject_id", "site", "visit", "visit_date", "consent_date",
                    "sbp", "dbp", "heart_rate", "temp_c", "weight_kg"]
DATE_COLUMNS = ["visit_date", "consent_date"]
FINDING_COLUMNS = ["csv_line", "subject_id", "visit", "column", "check", "value", "message"]
CHECK_NAMES = ["missing_value", "invalid_value", "out_of_range", "duplicate_visit",
               "visit_before_consent", "dates_not_ascending", "future_date", "dbp_ge_sbp"]


def load_config(path=None):
    path = Path(path) if path else Path(__file__).with_name("checks_config.yaml")
    return yaml.safe_load(path.read_text())


def _finding(df, row, column, check, message):
    v = df.at[row, column] if column in df.columns else ""
    return {"csv_line": int(row) + 2, "subject_id": df.at[row, "subject_id"], "visit": df.at[row, "visit"],
            "column": column, "check": check, "value": "" if pd.isna(v) else str(v), "message": message}


def _dates(df, col):
    return pd.to_datetime(df[col], errors="coerce")


def _nums(df, col):
    return pd.to_numeric(df[col], errors="coerce")


def check_missing(df):
    return [_finding(df, r, c, "missing_value", f"{c} is missing")
            for c in df.columns for r in df.index[df[c].isna() | (df[c].astype(str).str.strip() == "")]]


def check_invalid(df, config):
    """Non-blank values that are not a date / number where one is required."""
    out = []
    numeric = list(config["ranges"])
    for c in DATE_COLUMNS + numeric:
        parsed = _dates(df, c) if c in DATE_COLUMNS else _nums(df, c)
        bad = df[c].notna() & (df[c].astype(str).str.strip() != "") & parsed.isna()
        kind = "date" if c in DATE_COLUMNS else "number"
        out += [_finding(df, r, c, "invalid_value", f"{c} is not a valid {kind}") for r in df.index[bad]]
    return out


def check_ranges(df, config):
    out = []
    for c, (lo, hi) in config["ranges"].items():
        x = _nums(df, c)
        for r in df.index[(x < lo) | (x > hi)]:
            out.append(_finding(df, r, c, "out_of_range", f"{c} {x[r]:g} outside {lo}–{hi}"))
    return out


def check_duplicates(df):
    dup = df.duplicated(subset=["subject_id", "visit"], keep="first")
    return [_finding(df, r, "subject_id+visit", "duplicate_visit",
                     f"{df.at[r, 'subject_id']} {df.at[r, 'visit']} appears more than once")
            for r in df.index[dup]]


def check_visit_before_consent(df):
    bad = _dates(df, "visit_date") < _dates(df, "consent_date")
    return [_finding(df, r, "visit_date", "visit_before_consent",
                     f"visit_date {df.at[r, 'visit_date']} is before consent_date {df.at[r, 'consent_date']}")
            for r in df.index[bad]]


def check_dates_ascending(df):
    """Within a subject, ordered by visit number, a date must not be earlier than the previous visit's."""
    t = pd.DataFrame({"subject_id": df["subject_id"], "date": _dates(df, "visit_date"),
                      "n": pd.to_numeric(df["visit"].astype(str).str.extract(r"(\d+)")[0], errors="coerce")})
    t = t.dropna(subset=["date", "n"]).sort_values(["subject_id", "n"], kind="stable")
    prev = t.groupby("subject_id")["date"].shift()
    return [_finding(df, r, "visit_date", "dates_not_ascending",
                     f"visit_date {df.at[r, 'visit_date']} is earlier than the previous visit's ({prev[r].date()})")
            for r in prev.index[t["date"] < prev]]


def check_future(df, today):
    out = []
    for c in DATE_COLUMNS:
        for r in df.index[_dates(df, c) > pd.Timestamp(today)]:
            out.append(_finding(df, r, c, "future_date", f"{c} {df.at[r, c]} is in the future"))
    return out


def check_dbp_sbp(df):
    bad = _nums(df, "dbp") >= _nums(df, "sbp")
    return [_finding(df, r, "dbp", "dbp_ge_sbp", f"dbp {df.at[r, 'dbp']} is not lower than sbp {df.at[r, 'sbp']}")
            for r in df.index[bad]]


def run_all_checks(df, config=None, today=None):
    """Run every check; return findings as a DataFrame sorted by row."""
    config = config or load_config()
    today = today or date.today()
    df = df.reset_index(drop=True)
    findings = (check_missing(df) + check_invalid(df, config) + check_ranges(df, config)
                + check_duplicates(df) + check_visit_before_consent(df) + check_dates_ascending(df)
                + check_future(df, today) + check_dbp_sbp(df))
    return pd.DataFrame(findings, columns=FINDING_COLUMNS).sort_values(["csv_line", "column"], kind="stable").reset_index(drop=True)
