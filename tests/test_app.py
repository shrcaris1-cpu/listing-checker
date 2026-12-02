from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_app_runs_on_demo_data_without_error():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert at.metric[0].value == "201" and at.metric[1].value == "40" and at.metric[2].value == "15"
    assert "Synthetic or de-identified data only. Runs locally." in at.warning[0].value


def test_flagged_subject_view_and_filters_do_not_error():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.multiselect[0].set_value(["dbp_ge_sbp"]).run()
    at.multiselect[1].set_value(["S01", "S02"]).run()
    for subject in at.selectbox[0].options:  # every subject, flagged or clean
        at.selectbox[0].select(subject).run()
        assert not at.exception, subject
