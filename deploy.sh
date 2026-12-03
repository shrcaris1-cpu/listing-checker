#!/usr/bin/env bash
# Deploy site/ to Cloudflare Pages by Direct Upload (no Git connection).
# One-time: `npx wrangler@4.170.0 login`. Then run ./deploy.sh after every change.
set -euo pipefail
cd "$(dirname "$0")"
W="npx --yes wrangler@4.170.0"
# --force is needed only to CREATE the project as classic Pages (not Workers); later deploys go to Pages without it.

.venv/bin/python vendor.py              # browser runtime into site/vendor/ (cached, checksums verified)
.venv/bin/python build_site.py          # refresh site/app/ copies
.venv/bin/python -m pytest -q           # never ship failing tests
projects=$($W pages project list)      # captured first: grep -q on a live pipe can fail under pipefail
grep -qw "listing-checker" <<<"$projects" \
  || $W pages project create listing-checker --production-branch main --force
$W pages deploy site --project-name listing-checker --branch main
