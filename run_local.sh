#!/bin/bash
# 5-min local updater. Pulls, fetches, checks, pushes. Never overlaps. Logs here.
set -u
cd "/Users/dtaxk/Desktop/data" || exit 1
mkdir -p .runlocal
LOCK=.runlocal/lock
if [ -e "$LOCK" ]; then echo "$(date -u +%FT%TZ) SKIP still running" >> .runlocal/run.log; exit 0; fi
touch "$LOCK"; trap 'rm -f "$LOCK"' EXIT
echo "$(date -u +%FT%TZ) START" >> .runlocal/run.log
git fetch origin >> .runlocal/run.log 2>&1
git pull --rebase --autostash origin main >> .runlocal/run.log 2>&1 || { echo "$(date -u +%FT%TZ) PULL_FAIL" >> .runlocal/run.log; exit 1; }
python3 scripts/fetch_hn.py >> .runlocal/run.log 2>&1
python3 scripts/fetch_other.py >> .runlocal/run.log 2>&1
python3 scripts/check_data.py >> .runlocal/run.log 2>&1 || { echo "$(date -u +%FT%TZ) CHECK_FAIL no push" >> .runlocal/run.log; git checkout -- DATA_QUALITY.md datasets 2>/dev/null; exit 1; }
git add datasets/*.jsonl DATA_QUALITY.md
if git diff --cached --quiet; then echo "$(date -u +%FT%TZ) NO_CHANGE" >> .runlocal/run.log; exit 0; fi
git commit -m "data: local fetch $(date -u +%FT%TZ)" >> .runlocal/run.log 2>&1
git fetch origin >> .runlocal/run.log 2>&1
git pull --rebase --autostash origin main >> .runlocal/run.log 2>&1
git push origin main >> .runlocal/run.log 2>&1 && echo "$(date -u +%FT%TZ) PUSHED" >> .runlocal/run.log || echo "$(date -u +%FT%TZ) PUSH_FAIL" >> .runlocal/run.log
