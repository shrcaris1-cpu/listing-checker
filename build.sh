#!/usr/bin/env bash
# Cloudflare Workers Builds: build command `bash build.sh`, then deploy command `npx wrangler@4.170.0 deploy`
# Any failing step stops the build, and Cloudflare then deploys nothing.
set -euo pipefail
cd "$(dirname "$0")"
python --version
python -m pip install --quiet --disable-pip-version-check -r requirements-build.txt
python -m pytest -q          # includes: the committed copies in site/app/ are up to date
python vendor.py             # download the browser runtime, verify every file against vendor-manifest.json
python build_site.py
