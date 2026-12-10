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
| `arxiv.jsonl` | Latest AI papers, grows each run | [arXiv API](https://info.arxiv.org/help/api/index.html) |
| `usgs_earthquakes.jsonl` | Earthquakes magnitude 2.5+, past day, grows each run | [USGS Earthquake API](https://earthquake.usgs.gov/data/comcat/) |
| `open_meteo.jsonl` | Current weather for 5 cities, grows each run | [Open-Meteo API](https://open-meteo.com/en/docs) |

## Data quality

Every run checks all files before saving. `scripts/check_data.py` fails (no commit) if any row is:
bad JSON, blank line, duplicate id, missing required field, non-numeric number field, or empty file.
Missing file also fails.

Result written to `DATA_QUALITY.md` each run.

## Schedule

Not continuous. Runs every 15 minutes (`*/15 * * * *`; GitHub may delay under load), plus a manual button:
Actions tab -> **Fetch data** -> **Run workflow**.

Each run: fetch -> check data -> save -> commit data back to this repo by `github-actions[bot]`. If check fails, nothing is committed.

## Run locally (optional)

```
python3 scripts/fetch_hn.py
python3 scripts/fetch_other.py
python3 scripts/check_data.py   # --non-strict to only report, not fail
```

Stdlib only. No installs. No API key.

Usernames on HN are hashed (`author_hash`). No passwords, emails, or private messages.

## Licence note

Data is public via each source API/feed. Check reuse terms before commercial use.
