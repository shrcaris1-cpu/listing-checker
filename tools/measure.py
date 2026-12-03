"""Time the browser app from a cold and a warm cache, with a real on-disk Chrome profile.

    .venv/bin/pip install playwright          # dev tool only, not needed to run the app
    .venv/bin/python tools/measure.py https://listing-checker.shrcaris1.workers.dev/ [--via-landing] [--json out.json]

first  = empty profile.  repeat = same profile, browser restarted.
--via-landing opens the landing page first, waits 30 s (reading time), then clicks "Open the checker".
Times are seconds from asking for /app/ (or from the click) until the demo findings show.
"""
import argparse
import json
import shutil
import tempfile
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def visit(p, profile, base, via_landing):
    ctx = p.chromium.launch_persistent_context(profile, executable_path="/usr/bin/google-chrome", headless=True)
    requests, console, state = [], [], {"t0": time.time()}
    since = lambda: round(time.time() - state["t0"], 2)

    def finished(r):
        try:
            sizes, response = r.sizes(), r.response()
            requests.append({"url": r.url, "bytes": sizes["responseBodySize"], "end": since(),
                             "sw": bool(response and response.from_service_worker)})
        except Exception:  # blob: and similar have no sizes
            requests.append({"url": r.url, "bytes": 0, "end": since(), "sw": False})

    ctx.on("requestfinished", finished)
    ctx.on("console", lambda m: console.append((since(), m.text[:160])))
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.on("worker", lambda w: w.on("console", lambda m: console.append((since(), m.text[:160]))))
    if via_landing:
        page.goto(base)
        page.wait_for_timeout(30_000)
        state["landing_requests"] = len(requests)
        state["t0"] = time.time()
        page.get_by_role("link", name="Open the checker").first.click()
    else:
        page.goto(base + "app/")
    page.get_by_role("heading", name="Data Listing Checker").first.wait_for(timeout=300_000)
    title = since()
    page.locator("[data-testid=stMetricValue]").nth(2).wait_for(timeout=300_000)
    results = since()
    page.get_by_text("highlighted in red").wait_for(timeout=300_000)  # caption of the per-subject view
    everything = since()
    findings = page.locator("[data-testid=stMetricValue]").nth(2).inner_text()
    page.wait_for_timeout(8_000)  # let any background caching finish before closing
    ctx.close()
    hosts = {}
    for r in requests:
        host = urlsplit(r["url"]).netloc or "in-browser"
        h = hosts.setdefault(host, {"requests": 0, "MB": 0.0})
        h["requests"] += 1
        h["MB"] += r["bytes"] / 1e6
    return {"title": title, "results": results, "all_views": everything, "findings": findings,
            "hosts": {k: {"requests": v["requests"], "MB": round(v["MB"], 2)} for k, v in hosts.items()},
            "from_service_worker": sum(r["sw"] for r in requests), "requests": requests, "console": console}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--via-landing", action="store_true")
    parser.add_argument("--json")
    args = parser.parse_args()
    base = args.base.rstrip("/") + "/"
    profile = tempfile.mkdtemp(prefix="measure-")
    out = {}
    try:
        with sync_playwright() as p:
            for name in ("first", "repeat"):
                out[name] = visit(p, profile, base, args.via_landing)
                short = {k: v for k, v in out[name].items() if k not in ("requests", "console")}
                print(name, json.dumps(short), flush=True)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    if args.json:
        with open(args.json, "w") as f:
            json.dump(out, f)


if __name__ == "__main__":
    main()
