# data

Real public data, fetched by GitHub Actions. No local run needed.

## Data files

| File | What | Source |
|---|---|---|
| `hacker_news.jsonl` | Top 100 HN stories, refreshed each run | [Hacker News Firebase API](https://github.com/HackerNews/API) (public, no key) |
| `hacker_news_comments.jsonl` | HN comments, grows each run | Same |

Story columns: `id, source, title, text, url, author_hash, score, created_utc, descendants`
Comment columns: `id, story_id, source, text, author_hash, created_utc, url`

Usernames are hashed (`author_hash`). No passwords, emails, or private messages.

## How it updates

GitHub Actions (`.github/workflows/fetch.yml`) runs daily at 06:00 UTC:
fetch -> save -> commit data back to this repo.

Run it now: Actions tab -> **Fetch data** -> **Run workflow**.

## Run locally (optional)

```
python3 scripts/fetch_hn.py
```

Stdlib only. No installs. No API key.

## Licence note

Hacker News data is public via its API. Check reuse terms before commercial use.
