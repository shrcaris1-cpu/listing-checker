"""Download the browser runtime into site/vendor/ so the app loads everything from our own site.

    python vendor.py          # download (cached), verify checksums, build site/vendor/
    python vendor.py --pin    # only after changing a version below: record new checksums

Nothing here is committed to git except vendor-manifest.json: the SHA-256 of every file downloaded and every file
built. A download or a built file that differs stops the build.
It uses Pyodide's "pyc" build: Python files already compiled, so the browser does not compile them on every visit.
"""
import hashlib
import io
import json
import re
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

STLITE = "1.13.0"
PYODIDE = "314.0.3"
TAG = f"s{STLITE}-p{PYODIDE}-r1"  # in every URL, so files can be cached forever; bump r1 if their content changes

STLITE_URL = f"https://registry.npmjs.org/@stlite/browser/-/browser-{STLITE}.tgz"
PYODIDE_URL = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/pyc/"
CORE = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
# What the app really downloads. A new dependency shows up as a failed load in the browser: add it here.
PACKAGES = [
    "altair", "anyio", "attrs", "jinja2", "jsonschema", "jsonschema-specifications", "markupsafe", "micropip",
    "narwhals", "numpy", "packaging", "pandas", "pillow", "protobuf", "pyarrow", "pyodide-http",
    "pyodide-unix-timezones", "pyrsistent", "python-dateutil", "pytz", "referencing", "rpds-py", "six", "sniffio",
    "starlette", "typing-extensions",
]
# Two dependencies Pyodide does not ship; normally fetched from PyPI at every start.
PYPI = {
    "itsdangerous": ("2.2.0", ["itsdangerous"],
                     "https://files.pythonhosted.org/packages/04/96/92447566d16df59b2a776c0fb82dbc4d9e07cd95062562af01e408583fc4/itsdangerous-2.2.0-py3-none-any.whl"),
    "python-multipart": ("0.0.34", ["multipart", "python_multipart"],
                         "https://files.pythonhosted.org/packages/f5/0e/090c52b122d8ec5fa37942c1410fea9cf04ce98bca0c84dde7f0aa11594d/python_multipart-0.0.34-py3-none-any.whl"),
}
# Parts of stlite this app never shows: chart, map and diagram libraries and an animation. Left out to keep uploads small.
# The app only uses st.bar_chart (Vega-Lite). Add one back here before using st.plotly_chart, st.map and the like.
UNUSED = ["PlotlyChart", "DeckGlJsonChart", "EChartsChart", "GraphVizChart", "MermaidChart", "Snow"]
OLD_FONTS = (".woff", ".ttf")  # every font also comes as .woff2, which is what browsers load
MAX_FILE = 25 * 1024 * 1024  # Cloudflare Pages limit

ROOT = Path(__file__).parent
CACHE = ROOT / ".vendor-cache"
MANIFEST = ROOT / "vendor-manifest.json"
OUT = ROOT / "site" / "vendor" / TAG


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def fetch(url, expected):
    """Return the file at url, from the cache if possible. Stops if its checksum is not the expected one."""
    path = CACHE / url.rsplit("/", 1)[-1]
    if path.exists() and (expected is None or sha256(path.read_bytes()) == expected):
        return path.read_bytes()
    print("downloading", path.name)
    request = urllib.request.Request(url, headers={"User-Agent": "listing-checker-build"})
    with urllib.request.urlopen(request, timeout=300) as response:
        data = response.read()
    if expected is not None and sha256(data) != expected:
        raise SystemExit(f"checksum mismatch for {url}: refusing to use it")
    CACHE.mkdir(exist_ok=True)
    path.write_bytes(data)
    return data


def deflate(data):
    """The pyc build stores files uncompressed and our host does not compress .zip/.whl, so compress them here."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            # Pyodide's stdlib zip has one stale per-entry CRC. The whole download is already checked by SHA-256.
            info.CRC = None
            content = source.read(info)
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, content, compresslevel=9)
    return out.getvalue()


def unused_files(files, entry="stlite.js"):
    """files: {name: text} of stlite's scripts. -> names that only the UNUSED parts need."""
    static = {n: {m for m in re.findall(r"""(?:\bimport|\bfrom)\s*["'`]\./([\w.-]+\.js)["'`]""", t) if m in files}
              for n, t in files.items()}
    removed = set()
    for part in UNUSED:
        found = {n for n in files if n.startswith(part + "-")}
        if not found:
            raise SystemExit(f"stlite has no file for '{part}' any more: check the UNUSED list")
        removed |= found
    while more := {n for n, imports in static.items() if n not in removed and imports & removed}:
        removed |= more  # a script that cannot load without a removed one is part of the same feature
    if entry in removed:
        raise SystemExit("an UNUSED part is needed to start stlite: check the UNUSED list")
    keep, todo = set(), [entry]
    while todo:  # follow every mention of another script, but never into a removed one
        name = todo.pop()
        if name not in keep:
            keep.add(name)
            todo += [n for n in files if n not in removed and n in files[name]]
    return set(files) - keep


def write(path, data):
    if len(data) > MAX_FILE:
        raise SystemExit(f"{path.name} is {len(data)} bytes, over Cloudflare's 25 MiB limit")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def check_built(built, expected):
    wrong = sorted(n for n in built.keys() | expected.keys() if built.get(n) != expected.get(n))
    if wrong:
        raise SystemExit(f"{len(wrong)} built file(s) differ from vendor-manifest.json, for example {wrong[:3]}")


def build(pin=False):
    manifest = {"downloads": {}, "built": {}} if pin else json.loads(MANIFEST.read_text())
    seen = {}

    def get(url):
        data = fetch(url, None if pin else manifest["downloads"][url])
        seen[url] = sha256(data)
        return data

    shutil.rmtree(OUT.parent, ignore_errors=True)

    with tarfile.open(fileobj=io.BytesIO(get(STLITE_URL))) as tar:
        for member in tar.getmembers():
            name = member.name.removeprefix("package/build/")
            skipped = (".map", ".d.ts", *OLD_FONTS)
            if member.isfile() and name != member.name and ".." not in name and not name.endswith(skipped):
                write(OUT / "stlite" / name, tar.extractfile(member).read())

    scripts = {p.name: p.read_text(errors="replace") for p in (OUT / "stlite").glob("*.js")}
    for name in unused_files(scripts):
        (OUT / "stlite" / name).unlink()

    core = {name: get(PYODIDE_URL + name) for name in CORE}
    lock = json.loads(core.pop("pyodide-lock.json"))
    for name, data in core.items():
        write(OUT / "pyodide" / name, deflate(data) if name.endswith(".zip") else data)

    for name in PACKAGES:
        entry = lock["packages"][name]
        data = get(PYODIDE_URL + entry["file_name"])
        if sha256(data) != entry["sha256"]:
            raise SystemExit(f"{entry['file_name']} does not match Pyodide's own lock file")
        data = deflate(data)
        entry["sha256"] = sha256(data)  # Pyodide verifies what it loads against this
        write(OUT / "pyodide" / entry["file_name"], data)

    for name, (version, imports, url) in PYPI.items():
        data = get(url)
        file_name = url.rsplit("/", 1)[-1]
        write(OUT / "pyodide" / file_name, data)
        lock["packages"][name] = {
            "name": name, "version": version, "file_name": file_name, "install_dir": "site", "sha256": sha256(data),
            "package_type": "package", "imports": imports, "depends": [], "unvendored_tests": False,
        }

    write(OUT / "pyodide" / "pyodide-lock.json", json.dumps(lock).encode())
    write(OUT / "NOTICE.txt", (
        "Unmodified third-party software, re-hosted so the app loads from one place. Zip files were recompressed.\n"
        f"stlite {STLITE} (Apache-2.0): https://github.com/whitphx/stlite\n"
        f"Pyodide {PYODIDE} (MPL-2.0): https://github.com/pyodide/pyodide\n"
        "Python packages keep their own licence files inside each .whl.\n").encode())
    # What the landing page downloads in the background so that the app starts sooner.
    stlite = OUT / "stlite"
    first_load = ["stlite.js", "stlite.css", *re.findall(r'["\']\./([\w.-]+\.js)["\']', (stlite / "stlite.js").read_text())]
    first_load = [f"stlite/{n}" for n in dict.fromkeys(first_load)]
    first_load += [p.relative_to(OUT).as_posix() for p in sorted([*stlite.glob("wheels/*.whl"), *(OUT / "pyodide").iterdir()])]
    write(OUT / "prefetch.json", json.dumps(first_load).encode())
    files = [p for p in OUT.rglob("*") if p.is_file()]
    built = {p.relative_to(OUT).as_posix(): sha256(p.read_bytes()) for p in sorted(files)}
    if pin:
        MANIFEST.write_text(json.dumps({"downloads": seen, "built": built}, indent=1) + "\n")
    else:
        try:
            check_built(built, manifest["built"])
        except SystemExit:
            shutil.rmtree(OUT.parent)  # never leave unverified files where they could be deployed
            raise
    print(f"site/vendor/{TAG}: {len(files)} files, {sum(p.stat().st_size for p in files) / 1e6:.1f} MB")


if __name__ == "__main__":
    build(pin="--pin" in sys.argv)
