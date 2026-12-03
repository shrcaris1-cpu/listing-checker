# Load time of the browser app

All times: one 4 GB laptop, headless Chrome 158, real on-disk profile. **First visit** = empty profile. **Repeat** =
same profile after restarting the browser. Measured to the demo findings appearing. Few runs each, so treat
differences under about 2 s as noise. Script: `tools/measure.py`.

## Result (2026-12-03)

| | Before | After (two live runs) | Goal |
|---|---|---|---|
| First visit | 55.7 s | **41.5–44.2 s** | under 25 s: **not reached** |
| Repeat visit | 35.1 s | **18.6–19.3 s** | under 10 s: **not reached** |

"Before" was `listing-checker.pages.dev` loading from jsDelivr and PyPI. "After" is
`listing-checker.shrcaris1.workers.dev` serving everything itself.

## Where the time goes (seconds)

| Phase | First: before | First: after | Repeat: before | Repeat: after |
|---|---|---|---|---|
| Download and start Python | 10.3 | 8.5–10.2 | 5.9 | 2.2–2.5 |
| Prepare the package installer | 3.8 | 2.9–3.0 | 1.6 | 0.6 |
| Download and install packages | 18.4 | 18.5–19.8 | 7.1 | 7.1–7.3 |
| Load and boot Streamlit | 3.2 | 1.2 | 2.9 | 1.1 |
| App's first run, until results show | 20.1 | 10.0–10.4 | 17.5 | 7.8 |

## Downloads on a first visit (MB on the wire)

| What | Before | After |
|---|---|---|
| pyarrow | 9.9 | 10.0 |
| Python runtime | 6.2 | 8.3 |
| pandas | 4.2 | 5.8 |
| numpy | 2.9 | 3.5 |
| stlite page code and fonts | 2.2 | 2.3 |
| streamlit | 2.0 | 2.0 |
| pillow, altair, narwhals | 2.3 | 3.6 |
| everything else | 1.8 | 3.2 |
| **Total** | **31.5** | **38.7** |
| Servers contacted | jsDelivr, PyPI, own site | own site only |

A repeat visit downloads essentially nothing, before and after.

## What was changed, and what it gained

| Change | Effect measured |
|---|---|
| Pyodide's precompiled (`.pyc`) build | The big one: 55.7 → 35.7 s first, 35.1 → 21.6 s repeat (local test, third-party files). Importing pandas fell from 7 s to 2 s. |
| Self-hosting the same files | No third-party requests; one place to cache. Local test: 21.5 / 19.6 s, which excludes most download time. |
| Cache forever (`_headers`, version in the path) | Repeat visits download nothing. |
| Chart behind a "Show chart" switch | 1.2–2.5 s sooner to results. |
| Preload when the "Open the checker" button is pointed at | 40 files start downloading on hover. **Time saved not measured**; close to nothing on a phone tap. |
| Leaving out unused chart and map libraries | Smaller deploy (74 → 56 MB runtime). No effect on visitors, who never loaded them. |
| Loading screen with steps | No speed change; shows what is happening. |

Tried or considered, and not used:
- **Uncompressed zip files:** no faster than compressed ones (20.4 s against 19.6 s, one run), and much larger to send.
- **Service worker:** the ordinary browser cache already avoids re-downloading, so it would not speed up repeat visits.

## Why the goals were not reached
- **Repeat visit:** nothing is downloaded, so the 19 s is this laptop working: starting Python, loading about 25
  packages (pyarrow, pandas and numpy are large), then running the app. Streamlit needs those packages.
- **First visit:** 39 MB has to arrive first. The precompiled files are larger than the originals, which gives back
  some of what compiling saved.

Not tried: waiting for the user to choose data before running the demo checks. It would show the screen sooner but
change what a visitor first sees. Not measured: other computers, browsers, phones or connections.
