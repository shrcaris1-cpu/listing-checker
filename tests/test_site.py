from pathlib import Path

from build_site import APP_FILES

ROOT = Path(__file__).resolve().parent.parent


def test_site_copies_match_sources():
    for rel in APP_FILES:
        assert (ROOT / "site/app" / rel).read_bytes() == (ROOT / rel).read_bytes(), f"{rel} is stale: run python build_site.py"


def test_the_browser_page_mounts_every_app_file_and_every_local_module():
    page = (ROOT / "site/app/index.html").read_text()
    for rel in APP_FILES:
        assert f'"{rel}": {{ url: "./{rel}" }}' in page, rel
    modules = {p.name for p in ROOT.glob("*.py")} - {"build_site.py", "make_data.py"}
    assert modules <= set(APP_FILES)
