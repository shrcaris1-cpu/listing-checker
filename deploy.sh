#!/usr/bin/env bash
# FALLBACK ONLY. The normal way to deploy is `git push`: Cloudflare runs build.sh, then deploys the Worker.
# Use this only if Cloudflare's build is unavailable. One-time: `npx wrangler@4.170.0 login`.
# It deploys what is on this computer (committed or not), and the next push replaces it.
# It deploys the Worker (wrangler.jsonc), never the old listing-checker.pages.dev project: that one is for the redirect.
set -euo pipefail
cd "$(dirname "$0")"

.venv/bin/python vendor.py              # browser runtime into site/vendor/ (cached, checksums verified)
.venv/bin/python build_site.py          # refresh site/app/ copies
.venv/bin/python -m pytest -q           # never ship failing tests
npx --yes wrangler@4.170.0 deploy
