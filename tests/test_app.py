from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import autoprofile
import checks
from normalize import esc, safe_csv

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def start():
    st.cache_data.clear()
    return AppTest.from_file(APP, default_timeout=60).run()


def metrics(at):
    return [m.value for m in at.metric]


def box(at, label):
    return next(c for c in at.checkbox if c.label == label)


@pytest.mark.parametrize("demo,rows", [("Vitals, wide", "201"), ("Vitals, long", "1005")])
def test_both_vitals_demos(demo, rows):
    at = start()
    at.selectbox(key="demo").select(demo).run()
    assert not at.exception and metrics(at) == [rows, "40", "15"]


@pytest.mark.parametrize("demo,example", [("Vitals, wide", "vitals-wide"), ("Vitals, long", "vitals-long"),
                                          ("Vitals, wide", "vitals-long"), ("Non-clinical stock list", "vitals-wide")])
def test_example_profiles_even_on_the_wrong_file(demo, example):
    at = start()
    at.selectbox(key="demo").select(demo).run()
    at.selectbox(key="example").select(example).run()
    assert not at.exception
    if demo.endswith(example.split("-")[1]):
        assert metrics(at)[2] == "15"


def test_switching_format_on_any_demo_does_not_crash():
    at = start()
    for demo in ("Vitals, wide", "Vitals, long", "Non-clinical stock list"):
        at.selectbox(key="demo").select(demo).run()
        for fmt in ("wide", "long"):
            at.radio[0].set_value(fmt).run()
            assert not at.exception, (demo, fmt)


def test_screen_says_why_checks_are_off_without_subject_and_visit():
    at = start()
    assert not any("is marked as" in i.value for i in at.info)
    at.selectbox(key="demo").select("Non-clinical stock list").run()
    assert any("subject or visit" in i.value for i in at.info)


def test_subject_view_numbers_rows_like_the_findings():
    at = start()
    next(s for s in at.selectbox if s.label == "Subject").select("SUBJ-002").run()
    assert not at.exception
    assert any(list(d.value.index) == [7, 8, 9, 10, 11] for d in at.dataframe)


def test_unticked_breakdowns_are_not_computed_or_shown(monkeypatch):
    at = start()

    def boom(*args):
        raise AssertionError("must not run")

    for label in checks.BREAKDOWNS.values():
        box(at, label).uncheck()
    st.cache_data.clear()
    monkeypatch.setattr(autoprofile, "profile_columns", boom)
    for kind, (breakdown, _) in list(checks.CHECKS.items()):
        monkeypatch.setitem(checks.CHECKS, kind, (breakdown, boom))
    at.run()
    assert not at.exception and metrics(at)[2] == "0"
    titles = {s.value for s in at.subheader}
    assert not titles & {"Data profile", "Per-site summary", "Per-subject view", "Distributions", "Findings"}


def test_file_content_cannot_become_markdown_or_a_formula():
    assert esc("![x](http://e)") == r"\!\[x\]\(http\://e\)"
    out = safe_csv(pd.DataFrame({"value": ["=1+1", "-5", "@x", "ok"]}))
    assert out.splitlines()[1:] == ["'=1+1", "-5", "'@x", "ok"]


@pytest.mark.parametrize("cells,warned", [(2010, False), (2009, True)])  # the demo is 201 lines x 10 columns
def test_large_file_warning(cells, warned):
    source = Path(APP).read_text().replace("COMFORTABLE_CELLS = 500_000", f"COMFORTABLE_CELLS = {cells}")
    script = f"import sys; sys.path.insert(0, {str(Path(APP).parent)!r})\n__file__ = {APP!r}\n" + source
    st.cache_data.clear()
    at = AppTest.from_string(script, default_timeout=60).run()
    assert not at.exception and any("Large file" in w.value for w in at.warning) == warned


def removed(at):
    return [w.value for w in at.warning if "Rules removed" in w.value]


def test_rules_are_carried_across_a_mapping_change_and_the_user_is_told():
    at = start()
    assert metrics(at)[2] == "15" and not removed(at)
    at.radio[0].set_value("long").run()  # wide file read as long: unusable mapping, rules left alone
    assert not at.exception and not removed(at)
    at.radio[0].set_value("wide").run()
    assert not at.exception and metrics(at)[2] == "15" and not removed(at)


def test_date_format_choice_is_offered_and_defaults_to_auto():
    at = start()
    choice = next(s for s in at.selectbox if s.label == "Date format")
    assert choice.value == "auto"
    choice.set_value("DD/MM/YYYY").run()
    assert not at.exception and metrics(at)[2] == "15"  # ISO dates are still read


def test_the_chart_is_drawn_only_when_asked():
    at = start()
    toggle = next(t for t in at.toggle if t.label == "Show chart")
    assert toggle.value is False and not at.get("vega_lite_chart")
    toggle.set_value(True).run()
    assert not at.exception and at.get("vega_lite_chart")
