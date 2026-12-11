#!/usr/bin/env python3
"""Check every *.jsonl in datasets/. Malformed = bad JSON line, dup id,
missing required field, wrong type, empty file. Exit 1 if any malformed.
Writes DATA_QUALITY.md."""
import json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "datasets"
STATE = ROOT.parent / "data-agent" / "refresh.json"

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
    "snow_soil.jsonl": ["id", "source", "title", "city", "snow_depth_m", "soil_temp_c", "time_utc"],
    "sea_temp.jsonl": ["id", "source", "title", "city", "sea_temp_c", "time_utc"],
    "hist_weather.jsonl": ["id", "source", "title", "city", "date", "temp_max_c", "temp_min_c", "precip_mm"],
    "metar.jsonl": ["id", "source", "title", "icao", "temp_c", "wind_dir", "wind_speed", "pressure_hpa", "time_utc"],
    "tides.jsonl": ["id", "source", "title", "station", "height_ft", "kind", "time_utc", "url"],
    "aurora.jsonl": ["id", "source", "title", "observed", "max_probability", "mean_probability"],
    "solar_wind.jsonl": ["id", "source", "title", "speed_km_s", "time_utc"],
    "nasa_images.jsonl": ["id", "source", "title", "date", "url"],
    "exoplanets.jsonl": ["id", "source", "title", "orbital_period_days", "temp_k", "mass_earth", "url"],
    "moon_phase.jsonl": ["id", "source", "title", "age_days", "illumination", "date", "url"],
    "commodities.jsonl": ["id", "source", "title", "symbol", "price_usd", "currency", "timestamp"],
    "pokemon.jsonl": ["id", "source", "title", "number", "url"],
    "dog_breeds.jsonl": ["id", "source", "title", "breed", "sub_breeds", "url"],
    "cat_tags.jsonl": ["id", "source", "title", "tag", "url"],
    "coffees.jsonl": ["id", "source", "title", "description", "ingredients", "url"],
    "beers.jsonl": ["id", "source", "title", "brewery", "style", "url"],
    "aic_art.jsonl": ["id", "source", "title", "artist", "date_display", "url"],
    "deezer_chart.jsonl": ["id", "source", "title", "artist", "duration_s"],
    "lichess_puzzle.jsonl": ["id", "source", "title", "puzzle_id", "rating", "moves", "pgn", "url"],
    "rickmorty_chars.jsonl": ["id", "source", "title", "status", "species", "gender", "url"],
    "ghibli_films.jsonl": ["id", "source", "title", "release_year", "director", "score_text", "url"],
    "wiki_day.jsonl": ["id", "source", "title", "kind", "date", "url"],
    "sec_tickers.jsonl": ["id", "source", "title", "ticker", "cik", "url"],
    "uk_postcodes.jsonl": ["id", "source", "title", "postcode", "country", "region", "admin_district", "latitude", "longitude"],
    "inat_obs.jsonl": ["id", "source", "title", "observed_on", "place", "url"],
    "gbif_species.jsonl": ["id", "source", "title", "kingdom", "class", "url"],
    "ol_authors.jsonl": ["id", "source", "title", "birth_year", "top_work", "url"],
    "city_pop.jsonl": ["id", "source", "title", "city", "country", "latest_year", "population"],
    "news_tech.jsonl": ["id", "source", "title", "topic", "text", "url", "published"],
    "news_world.jsonl": ["id", "source", "title", "topic", "text", "url", "published"],
    "news_science.jsonl": ["id", "source", "title", "topic", "text", "url", "published"],
    "news_money.jsonl": ["id", "source", "title", "topic", "text", "url", "published"],
    "news_health.jsonl": ["id", "source", "title", "topic", "text", "url", "published"],
    "news_ent.jsonl": ["id", "source", "title", "topic", "text", "url", "published"],
    "wiki_recent.jsonl": ["id", "source", "title", "pageid", "revid", "time_utc", "url"],
    "mastodon.jsonl": ["id", "source", "title", "author", "text", "time_utc", "url"],
    "planes.jsonl": ["id", "source", "title", "country", "latitude", "longitude", "altitude_m", "velocity_mps", "time_utc", "url"],
    "cves.jsonl": ["id", "source", "title", "cvss_score", "published", "url"],
    "lobsters.jsonl": ["id", "source", "title", "url", "score", "comments", "tags", "time_utc"],
    "devto.jsonl": ["id", "source", "title", "url", "tags", "reactions", "time_utc"],
    "stackoverflow.jsonl": ["id", "source", "title", "url", "score", "answers", "time_utc"],
    "bitcoin_blocks.jsonl": ["id", "source", "title", "height", "tx_count", "size", "timestamp", "url"],
    "wiki_pageviews.jsonl": ["id", "source", "title", "views", "rank", "date"],
    "cisa_kev.jsonl": ["id", "source", "title", "vendor", "product", "date_added", "url"],
    "treasury_debt.jsonl": ["id", "source", "title", "debt_usd", "date", "url"],
    "treasury_rates.jsonl": ["id", "source", "title", "security", "rate_pct", "date", "url"],
    "federal_register.jsonl": ["id", "source", "title", "doc_type", "abstract", "date", "url"],
    "fda_recalls.jsonl": ["id", "source", "title", "firm", "reason", "date", "url"],
    "clinical_trials.jsonl": ["id", "source", "title", "status", "condition", "start_date", "url"],
    "uniprot_proteins.jsonl": ["id", "source", "title", "organism", "length", "url"],
    "pubchem_compounds.jsonl": ["id", "source", "title", "formula", "molecular_weight", "url"],
    "pubmed_papers.jsonl": ["id", "source", "title", "journal", "pub_date", "authors", "url"],
    "poetry.jsonl": ["id", "source", "title", "author", "lines", "url"],
    "jokes.jsonl": ["id", "source", "title", "category", "joke", "url"],
    "trivia.jsonl": ["id", "source", "title", "category", "difficulty", "correct_answer", "url"],
    "mtg_cards.jsonl": ["id", "source", "title", "set_name", "rarity", "mana_cost", "price_usd", "url"],
    "game_deals.jsonl": ["id", "source", "title", "store_id", "sale_price", "normal_price", "savings", "url"],
    "satellites.jsonl": ["id", "source", "title", "norad_id", "epoch", "mean_motion", "inclination", "url"],
    "weather_alerts.jsonl": ["id", "source", "title", "area", "severity", "onset", "expires", "url"],
    "carbon_intensity.jsonl": ["id", "source", "title", "intensity", "index", "time_utc", "url"],
    "bluesky.jsonl": ["id", "source", "title", "author", "text", "time_utc", "url"],
    "wiki_otd.jsonl": ["id", "source", "title", "text", "year", "url"],
    "npm_packages.jsonl": ["id", "source", "title", "version", "description", "url"],
    "pypi_packages.jsonl": ["id", "source", "title", "published", "url"],
    "crates_packages.jsonl": ["id", "source", "title", "downloads", "description", "url"],
    "docker_images.jsonl": ["id", "source", "title", "pull_count", "star_count", "description", "url"],
    "dns_records.jsonl": ["id", "source", "title", "record_type", "data", "ttl", "url"],
    "translations.jsonl": ["id", "source", "title", "query", "translation", "langpair", "url"],
    "picsum_photos.jsonl": ["id", "source", "title", "author", "width", "height", "url"],
    "hf_models.jsonl": ["id", "source", "title", "likes", "downloads", "task", "url"],
    "fema_disasters.jsonl": ["id", "source", "title", "state", "incident_type", "date", "url"],
    "buoy_readings.jsonl": ["id", "source", "title", "wave_height_m", "water_temp_c", "wind_speed_mps", "time_utc", "url"],
    "bsky_replies.jsonl": ["id", "source", "title", "author", "text", "parent", "time_utc", "url"],
    "mastodon_replies.jsonl": ["id", "source", "title", "author", "text", "parent", "time_utc", "url"],
    "lemmy_comments.jsonl": ["id", "source", "title", "author", "text", "community", "time_utc", "url"],
    "lobsters_comments.jsonl": ["id", "source", "title", "author", "text", "story_id", "score", "time_utc", "url"],
    "stack_comments.jsonl": ["id", "source", "title", "author", "text", "post_id", "score", "time_utc", "url"],
    "github_comments.jsonl": ["id", "source", "title", "author", "text", "repo", "time_utc", "url"],
    "devto_comments.jsonl": ["id", "source", "title", "author", "text", "article_id", "time_utc", "url"],
}

NUMERIC = {"score", "created_utc", "descendants", "magnitude", "temperature_c", "weather_code",
           "value", "rate", "latitude", "longitude", "timestamp", "price_usd",
           "stars", "forks", "pm2_5", "us_aqi", "level_ft", "season", "number", "show_id",
           "amount", "wave_height_m", "discharge_m3s", "velocity_kmh", "discount_percent", "final_price_cents",
           "snow_depth_m", "soil_temp_c", "sea_temp_c", "temp_max_c", "temp_min_c", "precip_mm", "temp_c",
           "wind_dir", "wind_speed", "pressure_hpa", "height_ft", "max_probability", "mean_probability",
           "speed_km_s", "pageid", "revid", "orbital_period_days", "temp_k", "mass_earth", "age_days", "illumination",
           "duration_s", "rating", "moves", "cik", "population",
           "cvss_score", "comments", "reactions", "answers", "views", "rank", "height", "tx_count", "size",
           "altitude_m", "velocity_mps",
           "debt_usd", "rate_pct", "length", "molecular_weight", "sale_price", "normal_price", "savings",
           "norad_id", "mean_motion", "inclination", "intensity", "downloads", "width",
           "likes", "pull_count", "star_count", "water_temp_c", "wind_speed_mps", "ttl",
           "post_id"}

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
    try:
        state = json.loads(STATE.read_text())
    except Exception:
        state = {}
    now = time.time()
    total_new = 0
    checked = 0
    lines, ok = ["# Data quality", "", "| File | Rows | Status | Last fetch | New rows |", "|---|---|---|---|---|"], True
    for name, req in SCHEMA.items():
        p = DATA / name
        if not p.exists():
            lines.append(f"| `{name}` | — | MISSING FILE | — | — |")
            ok = False
            continue
        rows, errors = check(p, req)
        status = "OK" if not errors else f"FAIL: {errors[0]}"
        if errors: ok = False
        st = state.get(name)
        ts = float(st.get("t", 0)) if isinstance(st, dict) else float(st or 0)
        age = now - ts if ts else None
        ago = "—" if age is None else (f"{age/60:.0f}m" if age < 3600 else f"{age/3600:.1f}h")
        fresh = f"{st.get('n', 0)}" if isinstance(st, dict) else "—"
        checked += 1
        if isinstance(st, dict):
            total_new += int(st.get("n", 0))
        lines.append(f"| `{name}` | {rows} | {status} | {ago} | {fresh} |")
        for e in errors[:5]:
            lines.append(f"- `{name}`: {e}")
    lines[2:2] = [f"{checked} files checked, {total_new} new rows on the last fetch", ""]
    (ROOT / "DATA_QUALITY.md").write_text("\n".join(lines) + "\n")
    print("OK" if ok else "FAIL - see DATA_QUALITY.md")
    if not ok:
        print("\n".join(lines))
        sys.exit(1 if strict else 0)

if __name__ == "__main__":
    main(strict="--non-strict" not in sys.argv)
