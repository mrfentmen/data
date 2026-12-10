#!/usr/bin/env python3
"""Check every *.jsonl in repo root. Malformed = bad JSON line, dup id,
missing required field, wrong type, empty file. Exit 1 if any malformed.
Writes DATA_QUALITY.md."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# file -> required fields (id + source always)
SCHEMA = {
    "hacker_news.jsonl": ["id", "source", "title", "url", "author_hash", "score", "created_utc", "descendants"],
    "hacker_news_comments.jsonl": ["id", "story_id", "source", "text", "author_hash", "created_utc", "url"],
    "wikipedia.jsonl": ["id", "source", "title", "text", "url"],
    "open_library.jsonl": ["id", "source", "title", "url"],
    "internet_archive.jsonl": ["id", "source", "title", "url"],
    "rss.jsonl": ["id", "source", "title", "url"],
    "arxiv.jsonl": ["id", "source", "title", "url", "published"],
    "usgs_earthquakes.jsonl": ["id", "source", "title", "url", "magnitude", "place", "time_utc"],
    "open_meteo.jsonl": ["id", "source", "title", "temperature_c", "weather_code", "time_utc"],
    "world_stats.jsonl": ["id", "source", "title", "country", "indicator", "year", "value"],
    "books.jsonl": ["id", "source", "title", "authors", "url"],
    "music.jsonl": ["id", "source", "title", "artist", "url"],
    "money_rates.jsonl": ["id", "source", "title", "base", "currency", "rate", "date"],
    "space.jsonl": ["id", "source", "title", "latitude", "longitude", "timestamp"],
    "youtube.jsonl": ["id", "source", "title", "channel", "published", "url"],
    "youtube_captions.jsonl": ["id", "source", "title", "language", "text", "url"],
    "words.jsonl": ["id", "source", "title", "part_of_speech", "definition", "url"],
    "movies.jsonl": ["id", "source", "title", "genres", "summary", "url"],
    "places.jsonl": ["id", "source", "title", "latitude", "longitude", "url"],
    "sports_scores.jsonl": ["id", "source", "title", "league", "score_text", "date"],
    "crypto_prices.jsonl": ["id", "source", "title", "coin", "price_usd", "currency", "time_utc"],
    "stock_prices.jsonl": ["id", "source", "title", "symbol", "price_usd", "currency", "timestamp"],
    "movie_scripts.jsonl": ["id", "source", "title", "text", "url"],
    "podcasts.jsonl": ["id", "source", "title", "artist", "url"],
    "github_repos.jsonl": ["id", "source", "title", "stars", "forks", "url"],
    "air_quality.jsonl": ["id", "source", "title", "city", "pm2_5", "us_aqi", "time_utc"],
    "holidays.jsonl": ["id", "source", "title", "country", "date", "url"],
    "recipes.jsonl": ["id", "source", "title", "category", "url"],
    "quotes.jsonl": ["id", "source", "title", "quote", "author"],
    "sun_times.jsonl": ["id", "source", "title", "city", "date", "sunrise", "sunset"],
    "water_levels.jsonl": ["id", "source", "title", "site", "level_ft", "time_utc", "url"],
    "space_launches.jsonl": ["id", "source", "title", "net", "url"],
    "tv_episodes.jsonl": ["id", "source", "title", "show_id", "season", "number", "airdate", "url"],
    "cocktails.jsonl": ["id", "source", "title", "category", "alcoholic", "ingredients", "url"],
    "nobel_prizes.jsonl": ["id", "source", "title", "year", "category", "amount", "url"],
    "nobel_laureates.jsonl": ["id", "source", "title", "gender", "birth_date"],
    "marine_weather.jsonl": ["id", "source", "title", "city", "wave_height_m", "time_utc"],
    "flood_levels.jsonl": ["id", "source", "title", "city", "discharge_m3s", "date"],
    "jobs.jsonl": ["id", "source", "title", "company", "location", "url"],
    "stock_news.jsonl": ["id", "source", "title", "symbol", "published", "url"],
    "pet_pictures.jsonl": ["id", "source", "title", "kind", "url"],
    "asteroids.jsonl": ["id", "source", "title", "date", "velocity_kmh", "hazardous", "url"],
    "steam_games.jsonl": ["id", "source", "title", "category", "discount_percent", "final_price_cents", "url"],
}
NUMERIC = {"score", "created_utc", "descendants", "magnitude", "temperature_c", "weather_code",
           "value", "rate", "latitude", "longitude", "timestamp", "price_usd",
           "stars", "forks", "pm2_5", "us_aqi", "level_ft", "season", "number", "show_id",
           "amount", "wave_height_m", "discharge_m3s", "velocity_kmh", "discount_percent", "final_price_cents"}

def check(path, required):
    errors, rows, ids = [], 0, set()
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            errors.append(f"line {n}: blank line"); continue
        try:
            r = json.loads(line)
        except Exception as e:
            errors.append(f"line {n}: bad JSON: {e}"); continue
        if not isinstance(r, dict):
            errors.append(f"line {n}: not a JSON object"); continue
        rows += 1
        for f in required:
            if f not in r:
                errors.append(f"line {n}: missing {f}")
            elif f == "id" and not str(r["id"]).strip():
                errors.append(f"line {n}: empty id")
            elif f in NUMERIC and not isinstance(r[f], (int, float)):
                errors.append(f"line {n}: {f} not numeric: {r[f]!r}")
        if str(r.get("id")) in ids:
            errors.append(f"line {n}: duplicate id {r.get('id')}")
        ids.add(str(r.get("id")))
    if rows == 0:
        errors.append("file has 0 valid rows")
    return rows, errors

def main(strict):
    lines, ok = ["# Data quality", "", "| File | Rows | Status |", "|---|---|---|"], True
    for name, req in SCHEMA.items():
        p = ROOT / name
        if not p.exists():
            lines.append(f"| `{name}` | — | MISSING FILE |")
            ok = False
            continue
        rows, errors = check(p, req)
        status = "OK" if not errors else f"FAIL: {errors[0]}"
        if errors: ok = False
        lines.append(f"| `{name}` | {rows} | {status} |")
        for e in errors[:5]:
            lines.append(f"- `{name}`: {e}")
    (ROOT / "DATA_QUALITY.md").write_text("\n".join(lines) + "\n")
    print("OK" if ok else "FAIL - see DATA_QUALITY.md")
    if not ok:
        print("\n".join(lines))
        sys.exit(1 if strict else 0)

if __name__ == "__main__":
    main(strict="--non-strict" not in sys.argv)
