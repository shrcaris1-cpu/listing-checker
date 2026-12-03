# Privacy check: does the browser app send your file anywhere?

Claim under test: **an uploaded CSV never leaves the user's device.**

## Current result (2026-12-03): https://listing-checker.shrcaris1.workers.dev/

The app now serves its own Python runtime and packages. **It asks no third-party server for anything.**

Method: a fresh browser profile in headless Chromium 158, with a Playwright listener on the whole browser context
(it also sees the Python worker). Landing page, hover and click "Open the checker", all nine breakdowns, the three demos,
the chart, then upload a wide CSV, load a profile, download the profile and the findings, and upload a long CSV. Each
uploaded file carried its own marker text. A test POST containing a marker (intercepted, never sent) was the positive control.

| Check | Result |
|---|---|
| Requests by host, whole session | listing-checker.shrcaris1.workers.dev 160, stlite.invalid 14, in-browser 1 |
| Requests to any third-party server | **0** |
| Requests that were not a plain GET, or had a body | **0** |
| Requests with a marker in the URL, headers or body (excluding the control) | **0** |
| Positive control | caught |
| Attempts after the first upload | 6, all to `stlite.invalid`, all failed with `ERR_NAME_NOT_RESOLVED`, no response |

`stlite.invalid` is a name that can never resolve; the download buttons ask for their in-memory files there.

What this does not show: anything about browser extensions or a later version of the app. Cloudflare, which hosts the
site, sees visitors' IP addresses and which files they fetch, as any web host does.

---

# History: earlier tests

The sections below describe **earlier versions**, which loaded code from jsDelivr and PyPI and lived at
`listing-checker.pages.dev`. That is no longer how the site works.

## Method
- Page tested: `/app/` (the stlite app), served as static files from `site/` on `http://localhost:8600` (2026-12-02).
  The same files will be re-tested on the live URL after deployment (see the end of this file).
- Browser: Chromium 158.0.8127.88, driven by Playwright. (Headless: the user agent reported `HeadlessChrome/158` in the live re-test below, with the same browser setup.)
- A Playwright listener on the **browser context** recorded every request, including those made by the Web Worker
  that runs Python. This was confirmed to work: the 116 requests during load include the worker's downloads
  from pypi.org and files.pythonhosted.org.
- Steps: load `/app/` -> wait until the demo findings show -> **upload `demo_vitals.csv`** -> wait 6 s ->
  upload a second file, `canary.csv` (the same data with one `site` value changed to the marker
  `CANARY-7731-XQ`) -> wait 6 s. The marker lets us search every request URL and body for file content.
- Positive control: after the uploads, the page itself sent `fetch(POST, body="CANARY-7731-XQ")` to confirm the listener
  would catch a request carrying file content.

## Results

**Requests made after uploading `demo_vitals.csv`: 0.**
**Requests made after uploading `canary.csv`: 0.**

| Check | Result |
|---|---|
| Metrics before upload / after demo upload / after canary upload (rows, subjects, findings) | 201, 40, 15 / 201, 40, 15 / 201, 40, 15 |
| Marker `CANARY-7731-XQ` visible in the app after upload (so the file really was processed) | yes |
| Requests in the "after upload" phases | **none** |
| Requests with a body or a non-GET method during load | **0** of 116 |
| Requests containing the marker in URL or body (excluding the positive control) | **0** |
| Positive control (POST with marker) | caught: `POST body=14 canary=true http://localhost:8600/control` |

All 116 requests happened while the page loaded, and all were GETs that download code:

| Host | GET requests | What |
|---|---|---|
| cdn.jsdelivr.net | 103 | stlite and the Pyodide (Python-in-WebAssembly) runtime and packages |
| localhost:8600 | 5 | the page and the four app files (stand-in for the real site) |
| files.pythonhosted.org | 4 | Python wheels |
| pypi.org | 2 | Python package index lookups |
| blob: (in-browser) | 1 | the worker script, created in the browser |
| stlite.invalid | 1 | `GET https://stlite.invalid/app/media/<hash>.csv`, see below |

`stlite.invalid` is a deliberately non-existent host (`.invalid` can never resolve). stlite uses it as a
placeholder address for files the app creates in memory; the Download button asks for its CSV from there when the page
first renders, before any upload. The request fails (`ERR_NAME_NOT_RESOLVED`) and leaves nothing the browser can send.
It appears in the console as "Download Button fetch error". Clicking "Download findings (CSV)" still saved a correct
`findings.csv` (15 findings + header line).

## What this shows, and what it does not
- Shows: in this run, choosing and processing a file made **no network request at all**, and no request in the whole session carried the marker.
- Shows: the page does contact third-party servers (jsDelivr, PyPI), but only to download code. Those servers
  see the visitor's IP address and which files were fetched, as with any website that uses a CDN.
- Does not show: anything about browser extensions, or a future version of stlite or the CDN files. The stlite version is pinned
  (`@stlite/browser@1.13.0`), but Pyodide packages and PyPI wheels are fetched at load time. Re-run this test when upgrading.
- Does not make real patient data safe to use. The tool is for synthetic or de-identified data only.

## Re-running it
Serve `site/` (`python3 -m http.server 8600 --directory site`), then run the same listener against `/app/`: record
`context.on('request')`, upload a file with `setInputFiles`, and list requests that happen afterwards.

## Live-site re-test (2026-12-02): https://listing-checker.pages.dev/app/

Same method, in a fresh browser context (empty cache), headless Chromium 158.0.8127.88. The positive-control POST was
intercepted by Playwright, so it was recorded but never sent.

| Check | Result |
|---|---|
| Requests after uploading `demo_vitals.csv` | **0** |
| Requests after uploading `canary.csv` | **0** |
| Rows, subjects, findings (demo / after each upload) | 201, 40, 15 every time |
| Marker visible in the app after upload | yes |
| Requests containing the marker (excluding the control) | **0** |
| Positive control | caught: `POST body=14 canary=true` |
| Load requests that were not a plain GET, or had a body | **0** of 116 |
| Load requests by host | cdn.jsdelivr.net 103, listing-checker.pages.dev 5, files.pythonhosted.org 4, pypi.org 2, stlite.invalid 1, in-browser 1 |

Start-up time to the demo findings: **41.4 s** (empty cache), 44.5 s on reload in the same context.
One run each, on a 4 GB laptop.

## Re-test after WP-DLC3 (2026-12-03), live site, headless Chromium 158

Fresh browser context, **all 9 breakdowns ticked**. Steps after the demos: upload a wide CSV, load a profile, download the
profile and the findings, then upload a long CSV. Each file carried its own marker (`CANARY-WIDE-7731`,
`CANARY-PROF-7731`, `CANARY-LONG-7731`). A deliberate POST with a marker (intercepted, never sent) was the positive control.

| Check | Result |
|---|---|
| Requests containing a marker in URL or body (excluding the control) | **0** |
| Positive control | caught: `POST body=11 canary=true` |
| Load requests that were not a plain GET, or had a body | **0** of 129 |
| Load requests by host | cdn.jsdelivr.net 105, listing-checker.pages.dev 11, stlite.invalid 6, files.pythonhosted.org 4, pypi.org 2, in-browser 1 |
| Request attempts after the first upload | **6**, all `GET https://stlite.invalid/app/media/...` (.json or .csv), no body |
| Rows / subjects / findings: wide demo, long demo | 201/40/15 and 1005/40/15 |
| Uploaded wide CSV / with marker profile / long CSV | 15 / 16 / 15 findings (the 16th is the profile's allowed-values rule) |

**Correction to the earlier "zero requests" wording:** after an upload the page *does* attempt requests, to `stlite.invalid`.
The download buttons ask for their in-memory files there when they are redrawn with new content. A second run recorded the
outcome of each attempt after an upload: every one failed with `net::ERR_NAME_NOT_RESOLVED` and **no response came from any
server**. `.invalid` is reserved and can never resolve. The path ends in a hash-like file name; with no address to connect
to it is not transmitted (a DNS resolver can see the name `stlite.invalid` being looked up, nothing more).
(Earlier runs showed 0 attempts because the uploaded file was identical to the demo already on screen.)

Also in that second run: the two example profiles gave 15 findings on their demos, the non-clinical demo 1, no errors.

Start-up with an empty cache: **54.3 s** to results and all views (one run, 4 GB laptop).
