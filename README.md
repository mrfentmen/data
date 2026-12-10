# data

Real public data, fetched by GitHub Actions. No local run needed. No signup, no API key.

## Data files

| File | What | Source |
|---|---|---|
| `hacker_news.jsonl` | Top 100 HN stories, refreshed each run | [Hacker News Firebase API](https://github.com/HackerNews/API) |
| `hacker_news_comments.jsonl` | HN comments, grows each run | Same |
| `wikipedia.jsonl` | Random Wikipedia articles (intro text), refreshed each run | [Wikipedia API](https://www.mediawiki.org/wiki/API) |
| `open_library.jsonl` | Trending books | [Open Library API](https://openlibrary.org/dev/docs/api) |
| `internet_archive.jsonl` | Most-downloaded texts | [Internet Archive API](https://archive.org/services/search/beta/) |
| `rss.jsonl` | HN, BBC, NASA feed items, grows each run | Public RSS feeds |

## Schedule

Not continuous. Runs every 15 minutes (`*/15 * * * *`; GitHub may delay under load), plus a manual button:
Actions tab -> **Fetch data** -> **Run workflow**.

Each run: fetch -> save -> commit data back to this repo by `github-actions[bot]`.

## Run locally (optional)

```
python3 scripts/fetch_hn.py
python3 scripts/fetch_other.py
```

Stdlib only. No installs. No API key.

Usernames on HN are hashed (`author_hash`). No passwords, emails, or private messages.

## Licence note

Data is public via each source API/feed. Check reuse terms before commercial use.
