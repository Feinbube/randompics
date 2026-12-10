#!/bin/bash
# Deploy randompics.de from this clone. The clone holds code only; the builds and
# the production state live in RP_ROOT (default /srv/randompics, see pipeline/paths.py).
#
#   ./deploy.sh              pull main, gate, deploy
#   ./deploy.sh --no-pull    deploy what is checked out (for a rollback: git checkout <sha>)
#
# Refuses to run on a dirty tree, on a branch other than main, or when the gate fails.
set -euo pipefail
cd "$(dirname "$0")"

PY=${RP_PYTHON:-/srv/randompics/.venv/bin/python}
DOCROOT=/var/www/randompics.de

if [ "${1:-}" != "--no-pull" ]; then
  [ -z "$(git status --porcelain)" ] || { echo "ABORT: working tree is dirty"; git status --short; exit 1; }
  [ "$(git symbolic-ref --short HEAD)" = "main" ] || { echo "ABORT: not on main"; exit 1; }
  git fetch -q origin
  git merge --ff-only -q origin/main
fi

echo "== gate: unit tests"
"$PY" -m unittest discover -s tests -p 'test_*.py' -t tests -q

echo "== deploy"
"$PY" pipeline/deploy.py

# deploy.py writes deployed.json itself — the admin deploys (visibility, moves, covers)
# run deploy.py directly and must keep the record current too.

# Existing shares are snapshots: they keep their token, expiry and photo set, but the
# renderer, styles and script stamps inside them must follow the deploy. Without this
# they quietly keep running whatever viewer.js was current when they were created.
echo "== refresh the active shares"
"$PY" pipeline/share.py refresh || echo "WARN: share refresh failed — live site is unaffected"
