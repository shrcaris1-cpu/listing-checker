"""Copy the app's source files into site/app/ so the static site serves the SAME code as `streamlit run app.py`.

Run after changing any file in APP_FILES:  python build_site.py
(tests/test_site.py fails if the copies are out of date.)
"""
import shutil
from pathlib import Path

ROOT = Path(__file__).parent
APP_FILES = ["app.py", "checks.py", "normalize.py", "autoprofile.py", "study_profile.py",
             "data/demo_vitals.csv", "data/demo_vitals_long.csv", "data/demo_nonclinical.csv",
             "profiles/vitals-wide.json", "profiles/vitals-long.json"]


def build():
    for rel in APP_FILES:
        dest = ROOT / "site" / "app" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)


if __name__ == "__main__":
    build()
    print("copied:", ", ".join(APP_FILES))
