#!/usr/bin/env bash
# Full refresh: pull data -> compute nhl.json -> rebuild site/.
# Usage: bash scripts/refresh.sh <season-start-year>   (e.g. 2026 for 2026-27)
set -euo pipefail
cd "$(dirname "$0")/.."
SEASON="${1:?season start year, e.g. 2026}"
JSON=site/data/nhl.json

# NHL league data. Fails soft: on any error keep the last published JSON.
if [ -f "$JSON" ]; then cp "$JSON" "$JSON.bak"; fi
if python pipeline/run.py "$SEASON"; then
  rm -f "$JSON.bak"
else
  echo "NHL refresh failed; keeping last published data"
  # Shows as a yellow warning on the GitHub Actions run summary
  if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::warning title=NHL refresh failed::Pipeline errored; site rebuilt from last published data. See the step log."; fi
  if [ -f "$JSON.bak" ]; then mv "$JSON.bak" "$JSON"; fi
fi

# Rebuild static pages from whatever JSON we have.
if [ -f "$JSON" ]; then
  python web/build.py
else
  echo "No data file yet; nothing to build"; exit 1
fi
