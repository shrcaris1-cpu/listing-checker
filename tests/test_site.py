from pathlib import Path

from build_site import APP_FILES

ROOT = Path(__file__).resolve().parent.parent


def test_site_copies_match_sources():
    for rel in APP_FILES:
        assert (ROOT / "site/app" / rel).read_bytes() == (ROOT / rel).read_bytes(), f"{rel} is stale: run python build_site.py"
