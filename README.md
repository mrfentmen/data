# data

Real public data, fetched every 5 minutes by a local agent on the owner's Mac, pushed to GitHub. GitHub Actions is backup only (its cron never fired). No signup, no API key.

## Data files

All files live in the `datasets/` folder.

| File | What | Source |
|---|---|---|
| `datasets/hacker_news.jsonl` | Top 100 HN stories, refreshed each run | [Hacker News Firebase API](https://github.com/HackerNews/API) |
| `datasets/hacker_news_comments.jsonl` | HN comments, grows each run | Same |
| `datasets/bsky_replies.jsonl` | Bluesky replies on trending posts | Same |
| `datasets/mastodon_replies.jsonl` | Mastodon replies on active posts | Same |
| `datasets/lemmy_comments.jsonl` | Lemmy comments, newest first | Same |
| `datasets/lobsters_comments.jsonl` | Lobsters comments on hot stories | Same |
| `datasets/stack_comments.jsonl` | Stack Overflow comments | Same |
| `datasets/github_comments.jsonl` | GitHub issue comments (react, cpython) | Same |
| `datasets/devto_comments.jsonl` | dev.to article comments | Same |
| `datasets/wikipedia.jsonl` | Random Wikipedia articles (intro text), refreshed each run | [Wikipedia API](https://www.mediawiki.org/wiki/API) |
| `datasets/open_library.jsonl` | Trending books | [Open Library API](https://openlibrary.org/dev/docs/api) |
| `datasets/internet_archive.jsonl` | Most-downloaded texts | [Internet Archive API](https://archive.org/services/search/beta/) |
| `datasets/rss.jsonl` | HN, BBC, NASA feed items, grows each run | Public RSS feeds |
| `datasets/arxiv.jsonl` | Latest AI papers, grows each run | [arXiv API](https://info.arxiv.org/help/api/index.html) |
| `datasets/usgs_earthquakes.jsonl` | Earthquakes magnitude 2.5+, past day, grows each run | [USGS Earthquake API](https://earthquake.usgs.gov/data/comcat/) |
| `datasets/open_meteo.jsonl` | Current weather for 5 cities, grows each run | [Open-Meteo API](https://open-meteo.com/en/docs) |
| `datasets/world_stats.jsonl` | World Bank: population, GDP, life expectancy, CO2 for 10 countries | [World Bank API](https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-v2) |
| `datasets/books.jsonl` | Classic books by subject (fiction, sci-fi, history, ...) | [Open Library Subjects API](https://openlibrary.org/dev/docs/api/subjects) |
| `datasets/music.jsonl` | Songs by artist (Beatles, Queen, Swift, ...) | [iTunes Search API](https://developer.apple.com/library/archive/documentation/AudioVideo/Conceptual/iTunesSearchAPI/) |
| `datasets/money_rates.jsonl` | Daily USD exchange rates, one row per currency | [Frankfurter API](https://www.frankfurter.dev/) |
| `datasets/space.jsonl` | Live ISS space station position, grows each run | [WhereTheISS.at](https://wheretheiss.at/w/developer) |
| `datasets/youtube.jsonl` | Latest videos from NASA, TED, Veritasium, Numberphile, grows each run | YouTube channel RSS feeds |
| `datasets/youtube_captions.jsonl` | English captions (transcripts) for up to 3 new videos per run | `yt-dlp` (captions only, no video download) |
| `datasets/words.jsonl` | Dictionary words: meaning, pronunciation, example | [Dictionary API](https://dictionaryapi.dev/) |
| `datasets/movies.jsonl` | Films/shows by title: genre, year, summary | [TVMaze API](https://api.tvmaze.com/) |
| `datasets/movie_scripts.jsonl` | Real full movie scripts (dialogue text), 6 films | [Springfield! Springfield!](https://www.springfieldspringfield.co.uk/movie_scripts.php) |
| `datasets/places.jsonl` | Famous places: name, type, lat/long | OpenStreetMap via Nominatim |
| `datasets/sports_scores.jsonl` | NBA, NFL, Premier League scores/fixtures, grows each run | ESPN public scoreboard API |
| `datasets/crypto_prices.jsonl` | BTC, ETH, SOL, ADA, DOGE prices (USD), grows each run | [CoinGecko simple price API](https://www.coingecko.com/api/documentation) |
| `datasets/stock_prices.jsonl` | AAPL, MSFT, GOOGL, AMZN, TSLA, NVDA, META, JPM prices (USD) | Yahoo Finance chart API |
| `datasets/podcasts.jsonl` | Podcast shows: name, host, genre | iTunes Search API |
| `datasets/github_repos.jsonl` | Top GitHub repos by stars: description, language, forks | GitHub Search API (no key) |
| `datasets/air_quality.jsonl` | PM2.5 + US AQI for 5 cities, grows each run | Open-Meteo Air Quality API |
| `datasets/holidays.jsonl` | Public holidays US/GB/DE/FR/JP this year | [Nager.Date API](https://date.nager.at/) |
| `datasets/recipes.jsonl` | Random meals: ingredients + steps, grows each run | [TheMealDB](https://www.themealdb.com/) |
| `datasets/quotes.jsonl` | Famous quotes + authors | type.fit quotes |
| `datasets/sun_times.jsonl` | Sunrise/sunset + day length for 5 cities, daily | sunrise-sunset.org |
| `datasets/water_levels.jsonl` | US river gauge levels (feet), grows each run | USGS Water Services |
| `datasets/space_launches.jsonl` | Upcoming rocket launches: rocket, pad, time | Launch Library 2 (TheSpaceDevs) |
| `datasets/tv_episodes.jsonl` | TV episodes: season, number, airdate, summary | TVMaze API |
| `datasets/cocktails.jsonl` | Random cocktails: ingredients + steps, grows each run | [TheCocktailDB](https://www.thecocktaildb.com/) |
| `datasets/nobel_prizes.jsonl` | Nobel prizes by year/category: amount, date awarded | [Nobel Prize API](https://www.nobelprize.org/about/developer-zone-2/) |
| `datasets/nobel_laureates.jsonl` | Nobel laureates: name, birth date | Nobel Prize API |
| `datasets/marine_weather.jsonl` | Wave height off 3 coasts, grows each run | Open-Meteo Marine API |
| `datasets/flood_levels.jsonl` | River discharge forecast 3 days, 3 places, grows each run | Open-Meteo Flood API |
| `datasets/jobs.jsonl` | Latest jobs: title, company, location | Arbeitnow job board API |
| `datasets/stock_news.jsonl` | News headlines for AAPL/TSLA/NVDA, grows each run | Google News RSS |
| `datasets/pet_pictures.jsonl` | Random dog/cat picture links, grows each run | Dog CEO + CATAAS APIs |
| `datasets/asteroids.jsonl` | Asteroids passing Earth today: speed, hazard flag | NASA NeoWs (`DEMO_KEY`) |
| `datasets/steam_games.jsonl` | Steam top sellers + new releases: price, discount | Steam Store API |
| `datasets/snow_soil.jsonl` | Snow depth + soil temp, 5 cities, grows each run | Open-Meteo API |
| `datasets/sea_temp.jsonl` | Sea surface temp off 3 coasts, grows each run | Open-Meteo Marine API |
| `datasets/hist_weather.jsonl` | Past weather (max/min temp, rain), 5 cities, grows each run | Open-Meteo Historical Forecast API |
| `datasets/metar.jsonl` | Airport weather reports (METAR), 5 airports, grows each run | aviationweather.gov |
| `datasets/tides.jsonl` | High/low tide times+heights, 3 US stations, daily | NOAA Tides & Currents |
| `datasets/aurora.jsonl` | Aurora chance now: max/mean probability, grows each run | NOAA SWPC Ovation |
| `datasets/solar_wind.jsonl` | Solar wind speed, grows each run | NOAA SWPC |
| `datasets/nasa_images.jsonl` | NASA photos: title, date, description | NASA Image Library API |
| `datasets/exoplanets.jsonl` | Hottest known exoplanets: period, temp, mass | NASA Exoplanet Archive TAP |
| `datasets/moon_phase.jsonl` | Moon age + illumination today, daily | Computed locally |
| `datasets/commodities.jsonl` | Gold, oil, silver, copper prices (USD), grows each run | Yahoo Finance chart API |
| `datasets/pokemon.jsonl` | Pokemon list (first 25) | PokeAPI |
| `datasets/dog_breeds.jsonl` | Dog breeds + sub-breeds (first 50) | Dog CEO API |
| `datasets/cat_tags.jsonl` | Cat picture tags (first 30) | CATAAS API |
| `datasets/coffees.jsonl` | Hot coffees: ingredients, description | SampleAPI |
| `datasets/beers.jsonl` | Ales: brewery, style, price | SampleAPI |
| `datasets/aic_art.jsonl` | Art Institute of Chicago artworks | artic.edu API |
| `datasets/deezer_chart.jsonl` | Top tracks today: artist, duration | Deezer API |
| `datasets/lichess_puzzle.jsonl` | Daily chess puzzle: rating, PGN — one row per day | Lichess API |
| `datasets/rickmorty_chars.jsonl` | Rick and Morty main characters | Rick and Morty API |
| `datasets/ghibli_films.jsonl` | Studio Ghibli films: year, director, score | GhibliAPI |
| `datasets/wiki_day.jsonl` | Featured article + on-this-day events/births/deaths, daily | Wikimedia Feed API |
| `datasets/sec_tickers.jsonl` | SEC registered companies: ticker, CIK (first 50) | SEC EDGAR (declared UA) |
| `datasets/uk_postcodes.jsonl` | Random UK postcodes: region, district, lat/long, grows | postcodes.io |
| `datasets/inat_obs.jsonl` | Latest wildlife observations with photos, grows each run | iNaturalist API |
| `datasets/gbif_species.jsonl` | Species matching "eagle" | GBIF API |
| `datasets/ol_authors.jsonl` | Open Library authors (search "a", first 25) | Open Library API |
| `datasets/city_pop.jsonl` | City populations, 25 rotating per day, grows each run | CountriesNow API |
| `datasets/treasury_debt.jsonl` | US national debt, daily | Treasury Fiscal Data API |
| `datasets/treasury_rates.jsonl` | Average interest rates on Treasury securities | Treasury Fiscal Data API |
| `datasets/federal_register.jsonl` | Newest US federal rules and notices | Federal Register API |
| `datasets/fda_recalls.jsonl` | Latest food/drug recall notices | openFDA API |
| `datasets/clinical_trials.jsonl` | Medical studies: status, condition, start date | ClinicalTrials.gov API |
| `datasets/uniprot_proteins.jsonl` | Protein records: organism, length | UniProt API |
| `datasets/pubchem_compounds.jsonl` | Chemicals: formula, molecular weight | PubChem PUG REST |
| `datasets/pubmed_papers.jsonl` | Latest biomedical papers: journal, authors | NCBI E-utilities |
| `datasets/poetry.jsonl` | Random poems with full text | PoetryDB |
| `datasets/jokes.jsonl` | Random jokes by category | JokeAPI |
| `datasets/trivia.jsonl` | Quiz questions with answers | Open Trivia DB |
| `datasets/mtg_cards.jsonl` | Random Magic: The Gathering cards + price | Scryfall API |
| `datasets/game_deals.jsonl` | Game discounts: sale price, savings | CheapShark API |
| `datasets/satellites.jsonl` | Orbital data for space stations (TLE) | CelesTrak |
| `datasets/weather_alerts.jsonl` | Active US weather alerts (CA/TX/NY/FL) | NWS API |
| `datasets/carbon_intensity.jsonl` | UK electricity grid carbon intensity, every 30 min | National Grid ESO |
| `datasets/bluesky.jsonl` | Public Bluesky posts | Bluesky public API |
| `datasets/wiki_otd.jsonl` | Wikipedia "on this day" events, daily | Wikimedia API |
| `datasets/npm_packages.jsonl` | Popular npm packages | npm registry API |
| `datasets/pypi_packages.jsonl` | New Python package releases, daily | PyPI RSS |
| `datasets/crates_packages.jsonl` | Top Rust crates | crates.io API |
| `datasets/docker_images.jsonl` | Updated official Docker images | Docker Hub API |
| `datasets/dns_records.jsonl` | Live DNS records (A, MX) via DNS-over-HTTPS | Cloudflare DoH |
| `datasets/translations.jsonl` | English phrases translated to ES/FR/DE | MyMemory API |
| `datasets/picsum_photos.jsonl` | Random free photos: author, size | Picsum |
| `datasets/hf_models.jsonl` | Most-downloaded Hugging Face models | Hugging Face API |
| `datasets/fema_disasters.jsonl` | Latest US disaster declarations | FEMA API |
| `datasets/buoy_readings.jsonl` | Ocean buoy: waves, water temp, wind | NOAA NDBC |

## Data quality

Every run checks all files before saving. `scripts/check_data.py` fails (no commit) if any row is:
bad JSON, blank line, duplicate id, missing required field, non-numeric number field, or empty file.
Missing file also fails.

Result written to `DATA_QUALITY.md` each run.

## Schedule

Not continuous. A local agent runs every 5 minutes; GitHub Actions (`*/5`, often delayed) is backup only. Each dataset has its own refresh clock (5-10 min, reference lists 30-60 min, jittered per file name) so sources fire at different moments instead of all at once. `DATA_QUALITY.md` shows the last fetch time and how many rows that fetch added. A manual button:
Actions tab -> **Fetch data** -> **Run workflow**.

Each run: fetch -> check data -> save -> commit data back to this repo by `github-actions[bot]`. If check fails, nothing is committed.

## Run locally (optional)

```
python3 scripts/fetch_hn.py
python3 scripts/fetch_other.py
python3 scripts/check_data.py   # --non-strict to only report, not fail
```

Stdlib only, except `pip install yt-dlp` for YouTube captions. No API key.

Usernames on HN are hashed (`author_hash`). No passwords, emails, or private messages.

## Licence note

Data is public via each source API/feed. Check reuse terms before commercial use.


## Tick files (`runs/`)

Every fetch cycle also writes one new file: `runs/YYYY-MM-DD/HHMM.jsonl`
(UTC). It holds only the rows that were new in that cycle, each with a
`file` field naming its dataset in `datasets/`. The topic files in
`datasets/` keep growing with the same rows appended (duplicates skipped
by `id`).

New datasets: `datasets/news_tech.jsonl`, `news_world.jsonl`,
`news_science.jsonl`, `news_money.jsonl`, `news_health.jsonl`,
`news_ent.jsonl` (BBC topic RSS feeds) and `datasets/wiki_recent.jsonl`
(live Wikipedia edits). Also `mastodon.jsonl` (live posts),
`planes.jsonl` (live aircraft), `cves.jsonl` (security vulns), `lobsters.jsonl`,
`devto.jsonl`, `stackoverflow.jsonl`, `bitcoin_blocks.jsonl`,
`wiki_pageviews.jsonl` (daily top 1000) and `cisa_kev.jsonl` (exploited CVEs,
refreshed once a day). Batch 7 adds 28 more kinds: US debt and Treasury rates,
federal rules, FDA recalls, clinical trials, proteins, chemicals, PubMed papers,
poetry, jokes, trivia, Magic cards, game deals, satellite orbits, weather alerts,
UK grid carbon, Bluesky posts, Wikipedia on-this-day, npm/PyPI/crates packages,
Docker images, live DNS, translations, photos, Hugging Face models, FEMA disasters,
and ocean buoy readings. Batch 8 adds comment streams: Bluesky replies, Mastodon
replies, Lemmy comments, Lobsters comments, Stack Overflow comments, GitHub issue
comments and dev.to comments. X/Twitter, Instagram, TikTok, Facebook and YouTube
comments need an API key, so they are not included.
