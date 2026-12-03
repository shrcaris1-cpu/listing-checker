from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import autoprofile
import checks
import normalize
import study_profile

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 3)  # fixed so tests do not depend on the day they run
ALL = set(checks.BREAKDOWNS)


def run(data, profile=None, breakdowns=ALL):
    df, _ = normalize.read_table(data)
    fmt = profile["format"] if profile else normalize.guess_format(df)
    mapping = profile["mapping"] if profile else normalize.guess_mapping(df, fmt)
    long = normalize.normalize(df, fmt, mapping)
    rules = profile["rules"] if profile else study_profile.default_rules(long)[0]
    return checks.run_checks(long, rules, breakdowns, TODAY)[0]


def demo(name, **kw):
    return run((ROOT / "data" / f"{name}.csv").read_bytes(), **kw)


def example(name):
    return study_profile.loads((ROOT / "profiles" / f"{name}.json").read_text())


def keys(found):
    return found[["subject", "visit", "test", "check", "value"]].values.tolist()


@pytest.mark.parametrize("name,csv_file,column", [("wide", "demo_vitals", "wide_lines"),
                                                  ("long", "demo_vitals_long", "long_lines")])
@pytest.mark.parametrize("with_profile", [False, True])
def test_every_injected_error_found_with_all_its_lines_and_nothing_else(name, csv_file, column, with_profile):
    found = demo(csv_file, profile=example(f"vitals-{name}") if with_profile else None)
    injected = pd.read_csv(ROOT / "data" / "injected_errors.csv", dtype=str, keep_default_na=False)
    expected = {(e.subject, e.visit, e.test, e.check, e[column_index]) for e in injected.itertuples(index=False)
                for column_index in [injected.columns.get_loc(column)]}
    got = {(f.subject, f.visit, f.test, f.check, f.csv_lines.replace(",", "")) for f in found.itertuples()}
    assert got == expected
    assert len(found) == len(injected) == 15


def test_wide_and_long_give_identical_findings():
    assert sorted(keys(demo("demo_vitals"))) == sorted(keys(demo("demo_vitals_long")))


def test_line_numbers_are_real_csv_lines_in_both_formats():
    for name in ("demo_vitals", "demo_vitals_long"):
        text = (ROOT / "data" / f"{name}.csv").read_text().splitlines()
        for f in demo(name).itertuples():
            for n in map(int, f.csv_lines.split(", ")):
                assert f.subject in text[n - 1] and f.visit in text[n - 1].split(",")  # line 1 = header


@pytest.mark.parametrize("data,line", [
    (b"subject,visit,sbp\nA,V1,120\n\nA,V2,999\n", "4"),                    # blank line before it
    (b'subject,visit,note,sbp\nA,V1,"two\nlines",120\nA,V2,x,999\n', "4"),  # multi-line cell before it
    (b"subject,visit,test,value\nA,V1,sbp,120\n\nA,V2,sbp,999\n", "4"),     # long
])
def test_line_numbers_survive_blank_lines_and_multiline_cells(data, line):
    assert run(data).query("check == 'out_of_range'")["csv_lines"].tolist() == [line]


def test_unticked_breakdowns_do_not_run(monkeypatch):
    ran = []
    for kind, (breakdown, function) in list(checks.CHECKS.items()):
        monkeypatch.setitem(checks.CHECKS, kind,
                            (breakdown, lambda *a, f=function, k=kind: (ran.append(k), f(*a))[1]))
    found = demo("demo_vitals", breakdowns={"range"})
    assert ran == ["range"] and set(found["check"]) == {"out_of_range"}
    ran.clear()
    assert demo("demo_vitals", breakdowns={"profile", "charts"}).empty and ran == []


@pytest.mark.parametrize("name", ["vitals-wide", "vitals-long"])
def test_profile_round_trips_exactly(name):
    text = (ROOT / "profiles" / f"{name}.json").read_text()
    profile = study_profile.loads(text)
    assert study_profile.loads(study_profile.dumps(profile)) == profile
    assert study_profile.dumps(profile) == text


def test_every_rule_type_survives_the_editor_and_the_file():
    rules = [{"type": "required", "target": "a"}, {"type": "range", "target": "a", "min": 1, "max": None},
             {"type": "range", "target": "a", "min": 35.5, "max": 41}, {"type": "unique", "columns": ["subject", "test"]},
             {"type": "date_order", "left": "d1", "right": "d2"}, {"type": "ascending"},
             {"type": "no_future", "target": "d1"}, {"type": "allowed", "target": "a", "values": ["x", "y"]},
             {"type": "comparison", "left": "a", "op": "<=", "right": "b"}]
    rows = pd.DataFrame(study_profile.rules_to_rows(rules), columns=study_profile.EDITOR_COLUMNS)
    back, problems = study_profile.rows_to_rules(rows.astype({"min": "float", "max": "float"}).to_dict("records"))
    assert (back, problems) == (rules, [])
    profile = study_profile.make("wide", {"a": "measurement"}, rules, ALL)
    assert study_profile.loads(study_profile.dumps(profile)) == profile


@pytest.mark.parametrize("text", [
    "nonsense", "[]", '{"version": 2}', "[" * 100000,
    '{"version":1,"format":"tall","mapping":{},"rules":[],"breakdowns":[]}',
    '{"version":1,"format":"wide","mapping":{"a":["x"]},"rules":[],"breakdowns":[]}',
    '{"version":1,"format":"wide","mapping":{},"rules":[{"type":["x"]}],"breakdowns":[]}',
    '{"version":1,"format":"wide","mapping":{},"rules":[{"type":"range","target":"a","min":"1"}],"breakdowns":[]}',
    '{"version":1,"format":"wide","mapping":{},"rules":[{"type":"comparison","left":"a","op":{},"right":"b"}],"breakdowns":[]}',
    '{"version":1,"format":"wide","mapping":{},"rules":[],"breakdowns":[{}]}',
])
def test_bad_profiles_are_refused_not_crashed_on(text):
    with pytest.raises(study_profile.ProfileError):
        study_profile.loads(text)


def test_non_clinical_csv_profiles_and_checks():
    df, warnings = normalize.read_table((ROOT / "data" / "demo_nonclinical.csv").read_bytes())
    rows = {r["column"]: r for r in autoprofile.profile_columns(df)}
    assert not warnings and set(rows) == set(df.columns)
    assert rows["quantity"]["type"] == "number" and rows["quantity"]["possible_outliers"].startswith("1 (lines 6")
    assert rows["last_restock_date"]["type"] == "date" and rows["warehouse"]["type"] == "category"
    assert keys(demo("demo_nonclinical")) == [["", "", "unit_price", "missing_value", ""]]


@pytest.mark.parametrize("data", [
    b"a,b\n", b",,\n1,2,3\n", b"a,a,a_2\n1,2,3\n", b"a,b\n1\n1,2,3,4\n", b"x\n\xff\xfe\n", b"a,b\n,\n,\n",
    b"test,value\n,\n", b"usubjid,vstestcd,vsorres\n,,\n", b"visit_date,sbp\nnot a date,abc\n2030-13-45,inf\n",
    b"d\n2025-01-01T10:00:00+05:00\n2025-01-02\n", b"subject,visit,visit_date\nA,Screening,2025-01-01\n",
    b"csv_line,line,record,value\n1,2,3,4\n", b"sbp,dbp\n-inf,1e999\n", "α,β\n1,2\n".encode(),
])
def test_messy_files_never_crash(data):
    df, _ = normalize.read_table(data)
    autoprofile.profile_columns(df)
    for fmt in ("wide", "long"):
        mapping = normalize.guess_mapping(df, fmt)
        long = normalize.normalize(df, fmt, mapping)
        checks.run_checks(long, study_profile.default_rules(long)[0], ALL, TODAY)
    # every column forced into every role
    for role in normalize.ROLES:
        long = normalize.normalize(df, "wide", {c: role for c in df.columns})
        checks.run_checks(long, study_profile.default_rules(long)[0], ALL, TODAY)


@pytest.mark.parametrize("data", [b"", b"\n\n", b"a\x00b\n", b'a\n"' + b"x" * 200_000 + b'"\n'])
def test_unreadable_files_give_a_message(data):
    with pytest.raises(ValueError):
        normalize.read_table(data)


def test_unfamiliar_units_get_no_default_range():
    df, _ = normalize.read_table(b"subject,visit,test,value,unit\nA,V1,temp,98.6,F\n")
    long = normalize.normalize(df, "long", normalize.guess_mapping(df, "long"))
    rules, warnings = study_profile.default_rules(long)
    assert not [r for r in rules if r["type"] == "range"] and "F" in warnings[0]


def test_allowed_values_ranges_and_missing_tokens():
    data = b"subject,visit,site,sbp\nA,V1,NA,70\nB,V1,S1,69\nC,V1,S9,n/a\n"
    df, _ = normalize.read_table(data)
    long = normalize.normalize(df, "wide", normalize.guess_mapping(df, "wide"))
    rules = [{"type": "range", "target": "sbp", "min": 70, "max": None}, {"type": "required", "target": "sbp"},
             {"type": "allowed", "target": "site", "values": ["NA", "S1"]}]
    found = checks.run_checks(long, rules, ALL, TODAY)[0]
    assert keys(found) == [["B", "V1", "sbp", "out_of_range", "69"], ["C", "V1", "sbp", "missing_value", ""],
                           ["C", "V1", "site", "not_allowed", "S9"]]


# ---- date format choice ----

DATED = b"subject,visit,visit_date,consent_date\n1,V1,03/04/2025,02/04/2025\n2,V1,25/04/2025,02/04/2025\n"


def dated(date_format, data=DATED):
    df, _ = normalize.read_table(data)
    mapping = normalize.guess_mapping(df, "wide")
    assert mapping["visit_date"] == "date" and mapping["consent_date"] == "other_date"  # guessed even with slashes
    long = normalize.normalize(df, "wide", mapping)
    rules = [{"type": "date_order", "left": "consent_date", "right": "visit_date"}]
    return checks.run_checks(long, rules, ALL, TODAY, date_format)[0]


def test_slash_dates_are_never_guessed():
    found = dated("auto")
    assert set(found["check"]) == {"invalid_value"} and len(found) == 4


@pytest.mark.parametrize("date_format,expected", [
    ("DD/MM/YYYY", []),  # 3 April and 25 April, both after consent on 2 April
    ("MM/DD/YYYY", [("invalid_value", "25/04/2025")]),  # there is no month 25: said, not silently swapped
])
def test_the_chosen_date_order_is_applied(date_format, expected):
    assert [(f.check, f.value) for f in dated(date_format).itertuples()] == expected


def test_month_first_and_day_first_give_different_answers():
    data = b"subject,visit,visit_date,consent_date\n1,V1,03/04/2025,04/03/2025\n"
    assert dated("DD/MM/YYYY", data).empty  # consent 4 March, visit 3 April
    assert list(dated("MM/DD/YYYY", data)["check"]) == ["date_order"]  # consent 3 April, visit 4 March


@pytest.mark.parametrize("date_format,good,bad", [
    ("auto", ["2025-06-17", "17-Jun-2025", "2025-06-17T09:30"], ["17/06/2025", "06/17/2025", "17/06/25", "2025/06/17"]),
    ("DD/MM/YYYY", ["17/06/2025", "7/6/2025", "2025-06-17"], ["06/17/2025", "17/06/25", "31/02/2025", "2025/06/17"]),
    ("MM/DD/YYYY", ["06/17/2025", "17-Jun-2025"], ["17/06/2025", "06/17/25"]),
    ("YYYY/MM/DD", ["2025/06/17", "2025-06-17"], ["17/06/2025", "2025/17/06"]),
])
def test_date_parsing_per_format(date_format, good, bad):
    parsed = normalize.dates(pd.Series(good + bad), date_format)
    assert parsed[:len(good)].notna().all() and parsed[len(good):].isna().all(), list(parsed)


def test_date_format_is_saved_in_the_profile():
    saved = study_profile.make("wide", {"a": "date"}, [], ["dates"], "MM/DD/YYYY")
    assert study_profile.loads(study_profile.dumps(saved))["date_format"] == "MM/DD/YYYY"
    old = {k: v for k, v in saved.items() if k != "date_format"}
    assert study_profile.loads(study_profile.dumps(old))["date_format"] == "auto"
    for wrong in ("DD-MM", ["auto"], None):
        with pytest.raises(study_profile.ProfileError):
            study_profile.loads(study_profile.dumps({**saved, "date_format": wrong}))


# ---- rules survive mapping changes ----

def carried(rows, parked, seen, mapping):
    df, _ = normalize.read_table((ROOT / "data" / "demo_vitals.csv").read_bytes())
    long = normalize.normalize(df, "wide", mapping)
    available = study_profile.available_names(long, mapping)
    return (*study_profile.carry_rows(rows, parked, seen if seen is not None else available, available,
                                      study_profile.default_rules(long)[0]), available)


def test_rules_survive_a_mapping_change_and_only_those_for_removed_columns_go():
    df, _ = normalize.read_table((ROOT / "data" / "demo_vitals.csv").read_bytes())
    full = normalize.guess_mapping(df, "wide")
    long = normalize.normalize(df, "wide", full)
    rows = study_profile.rules_to_rows(study_profile.default_rules(long)[0])
    sbp_range = next(r for r in rows if r["type"] == "range" and r["target"] == "sbp")
    sbp_range["min"] = 90  # an edit
    rows.remove(next(r for r in rows if r["type"] == "required" and r["target"] == "weight_kg"))  # a deletion
    rows.append({**dict.fromkeys(study_profile.EDITOR_COLUMNS), "type": "allowed", "target": "site"})  # half typed
    seen = study_profile.available_names(long, full)

    without = {**full, "heart_rate": "ignore"}
    kept, parked, seen, _ = carried(rows, [], seen, without)
    assert {study_profile.describe_row(r) for r in parked} == {"required heart_rate", "range heart_rate"}
    assert len(kept) == len(rows) - 2 and sbp_range in kept and any(r["type"] == "allowed" for r in kept)

    back, parked, seen, _ = carried(kept, parked, seen, full)
    assert not parked and sorted(map(study_profile.describe_row, back)) == sorted(map(study_profile.describe_row, rows))
    assert "required weight_kg" not in map(study_profile.describe_row, back)  # stays deleted
    assert next(r for r in back if r["type"] == "range" and r["target"] == "sbp")["min"] == 90


def test_a_newly_mapped_column_gets_its_default_rules():
    df, _ = normalize.read_table((ROOT / "data" / "demo_vitals.csv").read_bytes())
    full = normalize.guess_mapping(df, "wide")
    kept, parked, seen, available = carried([], [], None, {**full, "sbp": "keep"})
    kept, parked, *_ = carried(kept, parked, seen, full)
    assert {"required sbp", "range sbp", "comparison dbp < sbp"} <= {study_profile.describe_row(r) for r in kept}


# ---- incomplete dates ----

PARTIAL = ["2025", "2025-06", "2025-6", "Jun-2025", "06/2025", "2025-UN-17", "2025-06-UN", "UN-Jun-2025",
           "UNK-UNK-2025", "17-UNK-2025", "XX/06/2025", "2025---17", "--06-17"]
FULL = ["2025-06-17", "2025-6-7", "20250617", "2025.06.17", "2025-06-17T09:30", "2025-06-17 09:30", "17-Jun-2025"]
GARBAGE = ["2025-13", "2025-06-31", "soon", "13/2025", "S01-0001", "0001", "17-06-2025"]


@pytest.mark.parametrize("date_format", list(normalize.DATE_FORMATS))
def test_incomplete_dates_are_never_turned_into_a_day(date_format):
    values = pd.Series(PARTIAL + GARBAGE)
    assert normalize.dates(values, date_format).isna().all(), list(values[normalize.dates(values, date_format).notna()])
    assert normalize.incomplete_dates(pd.Series(PARTIAL)).all()
    assert not normalize.incomplete_dates(pd.Series(FULL + GARBAGE)).any()
    assert normalize.dates(pd.Series(FULL)).notna().all()


def test_each_incomplete_date_is_one_finding_and_is_not_compared():
    data = (b"subject,visit,visit_date,consent_date\n"
            b"1,V1,2025-06,2025-06-20\n"   # read as 1 June this would look earlier than consent
            b"1,V2,2025-07-01,2025\n"
            b"2,V1,2030,2025-01-01\n"       # not called a future date either
            b"3,V1,notadate,2025-01-01\n")
    found = run(data)
    got = sorted((f.csv_lines, f.test, f.check, f.value) for f in found.itertuples())
    assert got == [("2", "visit_date", "incomplete_date", "2025-06"), ("3", "consent_date", "incomplete_date", "2025"),
                   ("4", "visit_date", "incomplete_date", "2030"), ("5", "visit_date", "invalid_value", "notadate")]


def test_columns_with_incomplete_dates_are_still_treated_as_dates():
    df, _ = normalize.read_table(b"subject,visit,visit_date,onset_date\n1,V1,2025-06-01,2025\n2,V1,2025-06-02,2025-06\n"
                                 b"3,V1,2025-06-03,2025-06-05\n")
    assert normalize.guess_mapping(df, "wide")["onset_date"] == "other_date"
    row = next(r for r in autoprofile.profile_columns(df) if r["column"] == "visit_date")
    assert row["type"] == "date" and row["top_values"] == ""
    mixed = pd.DataFrame({"d": ["2025-06-01", "2025-06", "Jun-2025", "2025-06-09"]})
    row = autoprofile.profile_columns(mixed)[0]
    assert (row["type"], row["min"], row["max"], row["top_values"]) == ("date", "2025-06-01", "2025-06-09", "2 incomplete date(s)")


def test_id_like_values_do_not_become_a_date_column():
    ids = pd.DataFrame({"code": ["01/2025", "02/2025", "03/2025"]})  # looks partial, but no full date anywhere
    assert autoprofile.profile_columns(ids)[0]["type"] != "date"
