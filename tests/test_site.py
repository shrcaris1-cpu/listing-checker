import io
import json
import re
import zipfile
from pathlib import Path

import pytest

import vendor
from build_site import APP_FILES

ROOT = Path(__file__).resolve().parent.parent


def test_site_copies_match_sources():
    for rel in APP_FILES:
        assert (ROOT / "site/app" / rel).read_bytes() == (ROOT / rel).read_bytes(), f"{rel} is stale: run python build_site.py"


def test_the_browser_page_mounts_every_app_file_and_every_local_module():
    page = (ROOT / "site/app/index.html").read_text()
    for rel in APP_FILES:
        assert f'"{rel}": {{ url: "./{rel}" }}' in page, rel
    modules = {p.name for p in ROOT.glob("*.py")} - {"build_site.py", "make_data.py", "vendor.py"}
    assert modules <= set(APP_FILES)


def test_everything_is_loaded_from_our_own_site():
    page = (ROOT / "site/app/index.html").read_text()
    assert not re.findall(r"(?:https?:)?//[\w.-]+\.[a-z]{2,}", page), "the app page must not name another server"
    assert f"vendor/{vendor.TAG}/stlite/stlite.js" in page and "pyodideUrl" in page
    assert f"vendor/{vendor.TAG}/" in (ROOT / "site/index.html").read_text()  # the landing page prefetch
    assert "immutable" in (ROOT / "site/_headers").read_text() and (ROOT / "site/404.html").exists()


def test_vendor_refuses_a_changed_download(tmp_path, monkeypatch):
    monkeypatch.setattr(vendor, "CACHE", tmp_path)
    monkeypatch.setattr(vendor.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"tampered"))
    with pytest.raises(SystemExit):
        vendor.fetch("https://example.invalid/x.whl", vendor.sha256(b"original"))
    assert not (tmp_path / "x.whl").exists()


def test_vendor_recompression_keeps_the_content():
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr("a.txt", "hello " * 1000)
    small = vendor.deflate(raw.getvalue())
    assert len(small) < len(raw.getvalue()) / 5
    assert zipfile.ZipFile(io.BytesIO(small)).read("a.txt") == b"hello " * 1000


def test_only_the_unused_parts_of_stlite_are_dropped(monkeypatch):
    monkeypatch.setattr(vendor, "UNUSED", ["Plotly"])
    files = {
        "stlite.js": 'import"./main-1.js";',
        "main-1.js": 'import("./Plotly-1.js");import("./Table-1.js");import("./Wrapper-1.js")',
        "Table-1.js": 'import"./shared-1.js";',
        "Plotly-1.js": 'import"./shared-1.js";import"./only-plotly-1.js";',
        "Wrapper-1.js": 'import{a}from"./Plotly-1.js";',
        "shared-1.js": "", "only-plotly-1.js": "",
    }
    assert vendor.unused_files(files) == {"Plotly-1.js", "Wrapper-1.js", "only-plotly-1.js"}
    monkeypatch.setattr(vendor, "UNUSED", ["Gone"])
    with pytest.raises(SystemExit):
        vendor.unused_files(files)


def test_the_runtime_is_fetched_only_when_the_button_is_pointed_at():
    page = (ROOT / "site/index.html").read_text()
    assert '"pointerenter", "pointerdown", "focus"' in page and 'addEventListener("load"' not in page


@pytest.mark.parametrize("built", [{"a": "1", "b": "changed"}, {"a": "1"}, {"a": "1", "b": "2", "extra": "3"}])
def test_a_build_that_differs_from_the_manifest_is_refused(built):
    vendor.check_built({"a": "1", "b": "2"}, {"a": "1", "b": "2"})
    with pytest.raises(SystemExit):
        vendor.check_built(built, {"a": "1", "b": "2"})


def test_the_worker_serves_the_site_folder_and_its_404_page():
    config = json.loads((ROOT / "wrangler.jsonc").read_text())
    assert config["name"] == "listing-checker" and config["workers_dev"] and not config["preview_urls"]
    assert config["assets"] == {"directory": "site", "not_found_handling": "404-page"}


def test_the_site_points_search_engines_at_its_own_address():
    home = "https://listing-checker.shrcaris1.workers.dev/"
    page = (ROOT / "site/index.html").read_text()
    assert f'<link rel="canonical" href="{home}">' in page
    assert f"<loc>{home}</loc>" in (ROOT / "site/sitemap.xml").read_text()
    assert f"Sitemap: {home}sitemap.xml" in (ROOT / "site/robots.txt").read_text()
    for file in (ROOT / "site").rglob("*"):
        if file.suffix in (".html", ".xml", ".txt") and "vendor" not in file.parts:
            assert "pages.dev" not in file.read_text(), file


def test_the_fallback_script_cannot_overwrite_the_redirect_project():
    commands = [l for l in (ROOT / "deploy.sh").read_text().splitlines() if not l.startswith("#")]
    assert not any("pages" in l for l in commands) and any(l.endswith("wrangler@4.170.0 deploy") for l in commands)
