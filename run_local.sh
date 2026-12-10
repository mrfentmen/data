#!/bin/bash
set -u
REPO="/Users/dtaxk/data"
LOGDIR="/Users/dtaxk/data-agent"
cd "$REPO" || exit 1
mkdir -p "$LOGDIR"
export HN_MAX_COMMENTS="${HN_MAX_COMMENTS:-800}"
export HN_COMMENT_STORIES="${HN_COMMENT_STORIES:-60}"
export YT_CAPTION_VIDEOS="${YT_CAPTION_VIDEOS:-0}"
LOCK="$LOGDIR/lock"
LOG="$LOGDIR/run.log"
if [ -e "$LOCK" ]; then echo "$(date -u +%FT%TZ) SKIP still running" >> "$LOG"; exit 0; fi
touch "$LOCK"; trap 'rm -f "$LOCK"' EXIT
echo "$(date -u +%FT%TZ) START" >> "$LOG"
git fetch origin >> "$LOG" 2>&1
git pull --rebase --autostash origin main >> "$LOG" 2>&1 || { echo "$(date -u +%FT%TZ) PULL_FAIL" >> "$LOG"; exit 1; }
python3 scripts/fetch_hn.py >> "$LOG" 2>&1
python3 scripts/fetch_other.py >> "$LOG" 2>&1
python3 scripts/check_data.py >> "$LOG" 2>&1 || { echo "$(date -u +%FT%TZ) CHECK_FAIL no push" >> "$LOG"; git checkout -- DATA_QUALITY.md datasets 2>/dev/null; git clean -fd runs >/dev/null 2>&1; exit 1; }
git add datasets runs DATA_QUALITY.md
if git diff --cached --quiet; then echo "$(date -u +%FT%TZ) NO_CHANGE" >> "$LOG"; exit 0; fi
git commit -m "data: local fetch $(date -u +%FT%TZ)" >> "$LOG" 2>&1
git fetch origin >> "$LOG" 2>&1
git pull --rebase --autostash origin main >> "$LOG" 2>&1
git push origin main >> "$LOG" 2>&1 && echo "$(date -u +%FT%TZ) PUSHED" >> "$LOG" || echo "$(date -u +%FT%TZ) PUSH_FAIL" >> "$LOG"
