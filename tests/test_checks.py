from datetime import date
from pathlib import Path

import pandas as pd

import checks

DATA = Path(__file__).resolve().parent.parent / "data"
TODAY = date(2026, 12, 2)  # fixed so the test does not depend on the day it runs


def demo_findings():
    df = pd.read_csv(DATA / "demo_vitals.csv")
    return df, checks.run_all_checks(df, today=TODAY)


def test_every_injected_error_found_and_nothing_else():
    _, found = demo_findings()
    injected = pd.read_csv(DATA / "injected_errors.csv")
    expected = set(zip(injected["csv_line"], injected["column"], injected["error_type"]))
    got = set(zip(found["csv_line"], found["column"], found["check"]))
    assert expected - got == set(), "missed injected errors"
    assert got - expected == set(), "false positives (flags on clean data)"
    assert len(found) == len(injected)  # no duplicate findings either


def test_clean_rows_have_no_findings():
    df, found = demo_findings()
    injected = pd.read_csv(DATA / "injected_errors.csv")
    clean_lines = set(df.index + 2) - set(injected["csv_line"])
    assert clean_lines and set(found["csv_line"]).isdisjoint(clean_lines)


def tiny(**over):
    row = dict(subject_id="S1", site="A", visit="V1", visit_date="2025-01-10", consent_date="2025-01-01",
               sbp=120, dbp=80, heart_rate=70, temp_c=36.8, weight_kg=70)
    row.update(over)
    return pd.DataFrame([row])


def checks_for(df):
    return set(checks.run_all_checks(df, today=TODAY)["check"])


def test_clean_tiny_row_has_no_findings():
    assert checks_for(tiny()) == set()


def test_range_limits_are_inclusive():
    assert checks_for(tiny(sbp=70, dbp=60, heart_rate=150, temp_c=41)) == set()
    assert checks_for(tiny(sbp=69, dbp=60)) == {"out_of_range"}


def test_dbp_equal_to_sbp_is_flagged():
    assert checks_for(tiny(sbp=80, dbp=80)) == {"dbp_ge_sbp"}


def test_unparseable_values_are_flagged_not_ignored():
    assert checks_for(tiny(visit_date="31/02/2025")) == {"invalid_value"}
    assert checks_for(tiny(sbp="abc")) == {"invalid_value"}
