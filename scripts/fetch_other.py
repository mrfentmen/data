#!/usr/bin/env python3
"""Public no-signup sources. Stdlib only, except YouTube captions (yt-dlp).
Env caps: FETCH_LIMIT (default 50), YT_CAPTION_VIDEOS (default 3 per run)."""
import hashlib, html, json, os, re, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT = int(os.environ.get("FETCH_LIMIT", "50"))
FEEDS = {
    "hacker_news_rss": "https://news.ycombinator.com/rss",
    "bbc_top": "https://feeds.bbci.co.uk/news/rss.xml",
    "nasa_apod": "https://www.nasa.gov/feed/",
}

def get(url, binary=False):
    req = urllib.request.Request(url, headers={"User-Agent": "data-pipeline/1.0 (github-actions)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return data if binary else json.loads(data)

def get_html(url):
    req = urllib.request.Request(url, headers={"User-Agent": "data-pipeline/1.0 (github-actions)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "ignore")

def strip_html(t):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t or "", flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>", "\n", t, flags=re.I)
    t = re.sub(r"</p>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    return "\n".join(l.strip() for l in re.sub(r"[ \t]+", " ", t).splitlines() if l.strip())

def strip(t):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', t or "")).strip()

def write(name, rows):
    p = ROOT / name
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"{name}: {len(rows)}")

def load_ids(path):
    ids, rows = set(), []
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                r = json.loads(line); ids.add(r["id"]); rows.append(r)
    return ids, rows

def wiki():
    q = urllib.parse.urlencode({
        "action": "query", "generator": "random", "grnnamespace": 0, "grnlimit": LIMIT,
        "prop": "extracts|info", "explaintext": 1, "exintro": 1, "inprop": "url",
        "format": "json", "formatversion": 2,
    })
    pages = get(f"https://en.wikipedia.org/w/api.php?{q}")["query"]["pages"]
    return [{"id": str(p["pageid"]), "source": "wikipedia", "title": p["title"],
             "text": strip(p.get("extract", ""))[:4000], "url": p.get("fullurl", "")} for p in pages]

def openlibrary():
    data = get("https://openlibrary.org/trending/daily.json")["works"][:LIMIT]
    return [{"id": (w.get("key") or "").replace("/works/", ""), "source": "open_library",
             "title": w.get("title", ""), "author": ", ".join(w.get("author_name") or []),
             "first_publish_year": w.get("first_publish_year"),
             "url": "https://openlibrary.org" + (w.get("key") or "")} for w in data if w.get("key")]

def archive():
    q = urllib.parse.urlencode([("q", "mediatype:texts"), ("fl[]", "identifier"), ("fl[]", "title"),
                                ("fl[]", "creator"), ("fl[]", "date"), ("fl[]", "downloads"),
                                ("rows", LIMIT), ("output", "json")])
    docs = get(f"https://archive.org/advancedsearch.php?{q}")["response"]["docs"]
    return [{"id": d["identifier"], "source": "internet_archive", "title": d.get("title", ""),
             "author": d.get("creator", ""), "date": str(d.get("date", "")), "downloads": d.get("downloads", 0),
             "url": "https://archive.org/details/" + d["identifier"]} for d in docs if d.get("identifier")]

def rss():
    out = []
    seen, rows = load_ids(ROOT / "rss.jsonl")
    for name, url in FEEDS.items():
        try:
            root = ET.fromstring(get(url, binary=True))
        except Exception as e:
            print(f"rss {name} failed: {e}"); continue
        for item in root.iter():
            if not item.tag.endswith("item"):
                continue
            d = {c.tag.split("}")[-1]: (c.text or "").strip() for c in item}
            link = d.get("link") or d.get("guid") or ""
            rid = hashlib.sha256(link.encode()).hexdigest()[:16] if link else ""
            if not rid or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": f"rss:{name}", "title": strip(d.get("title", "")),
                         "text": strip(d.get("description", ""))[:2000], "url": link,
                         "published": d.get("pubDate", "")})
    return rows

ATOM = "{http://www.w3.org/2005/Atom}"

def arxiv():
    q = urllib.parse.urlencode({"search_query": "all:ai", "start": 0, "max_results": LIMIT,
                                "sortBy": "submittedDate", "sortOrder": "descending"})
    root = ET.fromstring(get(f"https://export.arxiv.org/api/query?{q}", binary=True))
    seen, rows = load_ids(ROOT / "arxiv.jsonl")
    for e in root.iter(ATOM + "entry"):
        def t(tag):
            el = e.find(ATOM + tag)
            return (el.text or "").strip() if el is not None else ""
        url = t("id"); rid = url.rsplit("/", 1)[-1] if url else ""
        if not rid or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "arxiv", "title": strip(t("title")),
                     "url": url, "published": t("published"),
                     "authors": ", ".join(a.findtext(ATOM + "name", "") for a in e.iter(ATOM + "author")),
                     "summary": strip(t("summary"))[:2000]})
    return rows

def usgs():
    data = get("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson")
    seen, rows = load_ids(ROOT / "usgs_earthquakes.jsonl")
    for f in data.get("features", [])[:LIMIT * 4]:
        p, rid = f.get("properties", {}), str(f.get("id", ""))
        if not rid or rid in seen or p.get("mag") is None:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "usgs", "title": p.get("title", ""),
                     "url": p.get("url", ""), "magnitude": p["mag"],
                     "place": p.get("place", ""),
                     "time_utc": datetime.fromtimestamp(p["time"] / 1000, timezone.utc).isoformat()})
        if len(rows) >= LIMIT * 4: break
    return rows

CITIES = {"new_york": (40.71, -74.01), "los_angeles": (34.05, -118.24),
          "chicago": (41.88, -87.63), "london": (51.51, -0.13), "tokyo": (35.68, 139.69)}

def open_meteo():
    seen, rows = load_ids(ROOT / "open_meteo.jsonl")
    for city, (lat, lon) in CITIES.items():
        q = urllib.parse.urlencode({"latitude": lat, "longitude": lon,
                                    "current": "temperature_2m,weather_code", "timezone": "UTC"})
        c = get(f"https://api.open-meteo.com/v1/forecast?{q}").get("current", {})
        rid = f"{city}:{c.get('time', '')}"
        if rid.endswith(":") or rid in seen or c.get("temperature_2m") is None:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "open_meteo", "title": city.replace("_", " "),
                     "temperature_c": c["temperature_2m"], "weather_code": c.get("weather_code", 0),
                     "time_utc": c.get("time", "")})
    return rows

WB_COUNTRIES = ["USA", "GBR", "DEU", "FRA", "JPN", "CHN", "IND", "BRA", "CAN", "AUS"]
WB_INDICATORS = {"SP.POP.TOTL": "Population, total", "NY.GDP.MKTP.CD": "GDP (current US$)",
                 "SP.DYN.LE00.IN": "Life expectancy at birth", "EN.ATM.CO2E.KT": "CO2 emissions (kt)"}

def world_stats():
    seen, rows = load_ids(ROOT / "world_stats.jsonl")
    for ind, label in WB_INDICATORS.items():
        q = urllib.parse.urlencode({"format": "json", "per_page": 100, "date": "2020:2026"})
        data = get(f"https://api.worldbank.org/v2/country/{';'.join(WB_COUNTRIES)}/indicator/{ind}?{q}")
        for r in (data[1] if len(data) > 1 and data[1] else []):
            if r.get("value") is None or not r.get("countryiso3code"):
                continue
            rid = f"{r['countryiso3code']}:{ind}:{r['date']}"
            if rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "world_bank", "title": f"{r['country']['value']} - {label}",
                         "country": r["country"]["value"], "indicator": ind,
                         "year": str(r["date"]), "value": r["value"],
                         "url": f"https://data.worldbank.org/indicator/{ind}"})
    rows.sort(key=lambda r: r["id"])
    return rows

BOOK_SUBJECTS = ["fiction", "science_fiction", "history", "science", "biographies", "poetry"]

def books():
    # Gutendex (Gutenberg API) timed out repeatedly; Open Library subjects is fast + same pattern.
    seen, rows = load_ids(ROOT / "books.jsonl")
    per = max(5, LIMIT // len(BOOK_SUBJECTS))
    for subj in BOOK_SUBJECTS:
        q = urllib.parse.urlencode({"limit": per})
        data = get(f"https://openlibrary.org/subjects/{subj}.json?{q}")
        for w in data.get("works", []):
            rid = (w.get("key") or "").replace("/works/", "")
            if not rid or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "open_library", "title": w.get("title", ""),
                         "authors": ", ".join(a.get("name", "") for a in w.get("authors", [])),
                         "subject": subj, "first_publish_year": w.get("first_publish_year"),
                         "url": "https://openlibrary.org" + (w.get("key") or "")})
    return rows

def music():
    seen, rows = load_ids(ROOT / "music.jsonl")
    per = max(5, LIMIT // 6)
    for term in ["beatles", "queen", "taylor swift", "daft punk", "mozart", "beyonce"]:
        q = urllib.parse.urlencode({"term": term, "entity": "song", "limit": per})
        for t in get(f"https://itunes.apple.com/search?{q}").get("results", []):
            rid = str(t.get("trackId", ""))
            if not rid or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "itunes", "title": t.get("trackName", ""),
                         "artist": t.get("artistName", ""), "album": t.get("collectionName", ""),
                         "duration_ms": t.get("trackTimeMillis"), "url": t.get("trackViewUrl", "")})
    return rows

def money():
    seen, rows = load_ids(ROOT / "money_rates.jsonl")
    data = get("https://api.frankfurter.dev/v1/latest?base=USD")
    for ccy, rate in sorted((data.get("rates") or {}).items()):
        rid = f"{data.get('date','')}:{ccy}"
        if rid in seen or not isinstance(rate, (int, float)):
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "frankfurter", "title": f"1 USD = {rate} {ccy}",
                     "base": "USD", "currency": ccy, "rate": rate, "date": data.get("date", ""),
                     "url": "https://api.frankfurter.dev/v1/latest?base=USD"})
    return rows

def space():
    # open-notify timed out; wheretheiss is fast and returns same ISS position.
    seen, rows = load_ids(ROOT / "space.jsonl")
    d = get("https://api.wheretheiss.at/v1/satellites/25544")
    rid = f"iss:{d.get('timestamp','')}"
    if rid not in seen and d.get("timestamp") and d.get("latitude") is not None:
        seen.add(rid)
        rows.append({"id": rid, "source": "iss", "title": "International Space Station",
                     "latitude": float(d["latitude"]), "longitude": float(d["longitude"]),
                     "timestamp": int(d["timestamp"]),
                     "url": "https://api.wheretheiss.at/v1/satellites/25544"})
    return rows

YT_CHANNELS = {"NASA": "UC9SM7V7J1pAhPabOUST01fw", "TED": "UCsT0YIqwnpJCM-mx7-gSA4Q",
               "Veritasium": "UC1UmujXTizWokDHojdEOdow", "Numberphile": "UCtwKon9qMt5YLVgQt1tvJKg"}

def youtube():
    seen, rows = load_ids(ROOT / "youtube.jsonl")
    for ch, cid in YT_CHANNELS.items():
        try:
            root = ET.fromstring(get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", binary=True))
        except Exception as e:
            print(f"youtube {ch} failed: {e}"); continue
        for e in root.iter(ATOM + "entry"):
            def t(tag):
                el = e.find(ATOM + tag)
                return (el.text or "").strip() if el is not None else ""
            rid = t("id").rsplit(":", 1)[-1]
            link_el = e.find(ATOM + "link")
            url = link_el.get("href", "") if link_el is not None else ""
            if not rid or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "youtube", "title": strip(t("title")),
                         "channel": ch, "published": t("published"), "url": url})
    return rows

def caption_text(vid):
    import yt_dlp
    opts = {"quiet": True, "no_warnings": True, "skip_download": True,
            "writesubtitles": True, "writeautomaticsub": True,
            "subtitleslangs": ["en.*"], "subtitlesformat": "json3"}
    with yt_dlp.YoutubeDL(opts) as y:
        info = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    for kind in ("subtitles", "automatic_captions"):
        subs = (info.get(kind) or {}).get("en") or (info.get(kind) or {}).get("en-US")
        if not subs:
            continue
        fmt = next((f for f in subs if f.get("ext") == "json3"), subs[0])
        req = urllib.request.Request(fmt["url"], headers={"User-Agent": "Mozilla/5.0"})
        cap = json.loads(urllib.request.urlopen(req, timeout=30).read())
        text = " ".join(s.get("utf8", "") for ev in cap.get("events", []) for s in ev.get("segs", []))
        title = info.get("title", "")
        return strip(text)[:8000], title
    return "", info.get("title", "")

def youtube_captions():
    seen, rows = load_ids(ROOT / "youtube_captions.jsonl")
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        print("yt-dlp not installed, skipping captions"); return rows
    cap_max = int(os.environ.get("YT_CAPTION_VIDEOS", "3"))
    _, vids = load_ids(ROOT / "youtube.jsonl")
    added = 0
    for v in vids:
        if added >= cap_max:
            break
        if v["id"] in seen:
            continue
        try:
            text, title = caption_text(v["id"])
        except Exception as e:
            print(f"captions {v['id']} failed: {e}"); continue
        if not text:
            continue
        seen.add(v["id"]); added += 1
        rows.append({"id": v["id"], "source": "youtube_captions", "title": title or v.get("title", ""),
                     "language": "en", "text": text, "url": v.get("url", "")})
    return rows

WORDS = ["serendipity", "ephemeral", "luminous", "melancholy", "ineffable", "petrichor", "halcyon", "susurrus", "kairos", "serene", "tranquil", "resilient", "eloquent", "vivid", "gentle"]

def dictionary():
    seen, rows = load_ids(ROOT / "words.jsonl")
    for w in WORDS[:max(LIMIT, len(WORDS))]:
        if w in seen:
            continue
        try:
            e = get(f"https://api.dictionaryapi.dev/api/v2/entries/en/{w}")[0]
        except Exception as ex:
            print(f"word {w} failed: {ex}"); continue
        seen.add(w)
        mean = e.get("meanings", [{}])[0]
        defs = mean.get("definitions", [{}])
        rows.append({"id": w, "source": "dictionary", "title": w,
                     "phonetic": e.get("phonetic", ""),
                     "part_of_speech": mean.get("partOfSpeech", ""),
                     "definition": defs[0].get("definition", "") if defs else "",
                     "example": defs[0].get("example", "") if defs else "",
                     "url": f"https://en.wiktionary.org/wiki/{w}"})
    return rows

FILM_TERMS = ["Star Wars", "The Matrix", "Inception", "Pulp Fiction", "The Godfather", "Forrest Gump", "Titanic", "Harry Potter", "Lord of the Rings", "Jurassic Park"]

def movies():
    # iTunes movie search returns 0 rows; OMDB needs a key. TVMaze (free) + Wikipedia plot text instead.
    # Movie scripts: IMSDb 404s, Simply Scripts redirects, OpenSubtitles needs login. No script source works yet.
    seen, rows = load_ids(ROOT / "movies.jsonl")
    for term in FILM_TERMS:
        try:
            hits = get(f"https://api.tvmaze.com/search/shows?q=" + urllib.parse.quote(term))
        except Exception as ex:
            print(f"movie {term} failed: {ex}"); continue
        for h in hits[:1]:
            s = h.get("show", {})
            rid = f"tvmaze:{s.get('id')}"
            if not rid or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "tvmaze", "title": s.get("name", ""),
                         "genres": ", ".join(s.get("genres") or []), "premiered": s.get("premiered") or "",
                         "summary": strip(s.get("summary", ""))[:1000], "url": s.get("url", "")})
    return rows

PLACE_QUERIES = ["Statue of Liberty", "Eiffel Tower", "Times Square", "Big Ben London", "Colosseum Rome", "Sydney Opera House", "Mount Fuji", "Golden Gate Bridge", "Central Park New York", "Brandenburg Gate Berlin"]

def places():
    # Nominatim search works with identifying UA. Overpass timed out / 502 on all mirrors.
    seen, rows = load_ids(ROOT / "places.jsonl")
    for q in PLACE_QUERIES[:max(LIMIT, len(PLACE_QUERIES))]:
        qs = urllib.parse.urlencode({"q": q, "format": "json", "limit": 1})
        req = urllib.request.Request(f"https://nominatim.openstreetmap.org/search?{qs}",
                                     headers={"User-Agent": "mrfentmen-data/1.0 (github-actions)"})
        try:
            data = json.loads(urllib.request.urlopen(req, timeout=25).read())
        except Exception as ex:
            print(f"place {q} failed: {ex}"); continue
        for p in data:
            rid = f"{p.get('osm_type')}:{p.get('osm_id')}"
            if rid in seen or not p.get("osm_id"):
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "openstreetmap", "title": p.get("name") or q,
                         "query": q, "type": p.get("type", ""), "class": p.get("class", ""),
                         "latitude": float(p["lat"]), "longitude": float(p["lon"]),
                         "display_name": p.get("display_name", ""),
                         "url": f"https://www.openstreetmap.org/{p.get('osm_type')}/{p.get('osm_id')}"})
    return rows

SPORTS_FEEDS = {"nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
                "premier_league": "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard",
                "nfl": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"}

def sports():
    seen, rows = load_ids(ROOT / "sports_scores.jsonl")
    for league, url in SPORTS_FEEDS.items():
        try:
            data = get(url)
        except Exception as ex:
            print(f"sports {league} failed: {ex}"); continue
        for ev in data.get("events", [])[:LIMIT]:
            comps = ev.get("competitions") or [{}]
            teams = comps[0].get("competitors", [])
            score = " vs ".join(f"{t.get('team', {}).get('displayName', '?')} {t.get('score', {}).get('displayValue', '') if isinstance(t.get('score'), dict) else t.get('score', '')}" for t in teams)
            state = (ev.get("status") or {}).get("type", {}).get("description", "")
            rid = str(ev.get("id", ""))
            if not rid or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "espn", "title": ev.get("name", ""),
                         "league": league, "score_text": strip(score), "status": state,
                         "date": ev.get("date", ""), "url": ev.get("links", [{}])[0].get("href", "") if ev.get("links") else ""})
    return rows

def crypto():
    seen, rows = load_ids(ROOT / "crypto_prices.jsonl")
    coins = "bitcoin,ethereum,solana,cardano,dogecoin"
    data = get(f"https://api.coingecko.com/api/v3/simple/price?ids={coins}&vs_currencies=usd")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    for coin, vals in sorted(data.items()):
        price = vals.get("usd")
        if not isinstance(price, (int, float)):
            continue
        rid = f"{coin}:{now}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "coingecko", "title": f"{coin} ${price}",
                     "coin": coin, "price_usd": price, "currency": "USD", "time_utc": now,
                     "url": f"https://www.coingecko.com/en/coins/{coin}"})
    return rows

STOCKS = ["AAPL", "MSFT", "GOOGL", "AMZN", "TSLA", "NVDA", "META", "JPM"]

def stocks():
    # Stooq/Nasdaq blocked. Yahoo chart API is open and returns last price + time.
    seen, rows = load_ids(ROOT / "stock_prices.jsonl")
    for sym in STOCKS:
        try:
            d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=1d&interval=1m")
        except Exception as ex:
            print(f"stock {sym} failed: {ex}"); continue
        try:
            meta = d["chart"]["result"][0]["meta"]
            price = meta.get("regularMarketPrice")
        except Exception:
            continue
        if not isinstance(price, (int, float)):
            continue
        ts = meta.get("regularMarketTime")
        rid = f"{sym}:{ts}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "yahoo_finance", "title": f"{sym} ${price}",
                     "symbol": sym, "price_usd": price, "currency": meta.get("currency", "USD"),
                     "timestamp": int(ts) if ts else 0,
                     "url": f"https://finance.yahoo.com/quote/{sym}"})
    return rows

SCRIPT_SLUGS = ["10-things-i-hate-about-you", "star-wars-episode-iv-a-new-hope", "pulp-fiction", "forrest-gump", "titanic", "inception",
    "10-items-or-less", "100-feet", "101-dalmatians", "500-days-of-summer", "9-99", "batteries-not-included"]

def movie_scripts():
    # Springfield! Springfield! serves full script text in plain HTML, no login.
    # IMSDb script pages are menus only; scripts.com has no script text. Title from <title>.
    seen, rows = load_ids(ROOT / "movie_scripts.jsonl")
    for slug in SCRIPT_SLUGS:
        rid = f"springfield:{slug}"
        if rid in seen:
            continue
        url = f"https://www.springfieldspringfield.co.uk/movie_script.php?movie={slug}"
        try:
            page = get_html(url)
        except Exception as ex:
            print(f"script {slug} failed: {ex}"); continue
        m = re.search(r"<title>(.*?)</title>", page, re.S | re.I)
        title = html.unescape(m.group(1)).split(" | ")[0].replace(" Movie Script", "").strip() if m else slug
        text = strip_html(page)
        # Body starts after the second "Movie Script" header (first is site menu).
        marker = title + " Movie Script"
        i = text.find(marker)
        j = text.find(marker, i + 1) if i >= 0 else -1
        if j >= 0:
            text = text[j + len(marker):].strip()
        # Drop the site footer if present.
        for cut in (" Springfield! Springfield!", "Privacy Policy"):
            j = text.find(cut)
            if j > 1000:
                text = text[:j].strip()
        if len(text) < 500:
            print(f"script {slug} too short, skipping"); continue
        seen.add(rid)
        rows.append({"id": rid, "source": "springfieldspringfield", "title": title,
                     "text": text[:60000], "url": url})
    return rows

def podcasts():
    seen, rows = load_ids(ROOT / "podcasts.jsonl")
    for term in ["star talk", "99pi", "radiolab", "stuff you should know"]:
        try:
            d = get("https://itunes.apple.com/search?" + urllib.parse.urlencode({"term": term, "entity": "podcast", "limit": 3}))
        except Exception as ex:
            print(f"podcast {term} failed: {ex}"); continue
        for r in d.get("results", []):
            rid = f"itunes:{r.get('collectionId')}"
            if r.get("collectionId") in (None, "") or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "itunes", "title": r.get("collectionName", ""),
                         "artist": r.get("artistName", ""), "genre": r.get("primaryGenreName", ""),
                         "url": r.get("collectionViewUrl", "")})
    return rows

def github_repos():
    # Search API without key: 10/min. One query per run, keep top 20 by stars.
    seen, rows = load_ids(ROOT / "github_repos.jsonl")
    q = urllib.parse.urlencode({"q": "stars:>50000", "sort": "stars", "per_page": 20})
    for r in get(f"https://api.github.com/search/repositories?{q}").get("items", []):
        rid = str(r["id"])
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "github", "title": r.get("full_name", ""),
                     "description": (r.get("description") or "")[:500], "language": r.get("language") or "",
                     "stars": r.get("stargazers_count", 0), "forks": r.get("forks_count", 0),
                     "url": r.get("html_url", "")})
    return rows

CITIES = {"New York": (40.71, -74.01), "London": (51.51, -0.13), "Los Angeles": (34.05, -118.24), "Tokyo": (35.68, 139.69), "Paris": (48.85, 2.35)}

def air_quality():
    seen, rows = load_ids(ROOT / "air_quality.jsonl")
    for city, (lat, lon) in CITIES.items():
        try:
            d = get(f"https://air-quality-api.open-meteo.com/v1/air-quality?latitude={lat}&longitude={lon}&current=pm2_5,us_aqi")
        except Exception as ex:
            print(f"air {city} failed: {ex}"); continue
        cur = d.get("current") or {}
        if not isinstance(cur.get("pm2_5"), (int, float)):
            continue
        rid = f"{city}:{cur.get('time','')}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "open_meteo_air", "title": f"{city} air",
                     "city": city, "pm2_5": cur["pm2_5"], "us_aqi": cur.get("us_aqi") or 0,
                     "time_utc": cur.get("time", ""), "url": "https://open-meteo.com/"})
    return rows

def holidays():
    seen, rows = load_ids(ROOT / "holidays.jsonl")
    year = datetime.now(timezone.utc).year
    for cc in ["US", "GB", "DE", "FR", "JP"]:
        try:
            data = get(f"https://date.nager.at/api/v3/PublicHolidays/{year}/{cc}")
        except Exception as ex:
            print(f"holiday {cc} failed: {ex}"); continue
        for h in data:
            rid = f"{cc}:{h['date']}:{h['name']}"
            if rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "nager_at", "title": h.get("name", ""),
                         "country": cc, "date": h.get("date", ""), "local_name": h.get("localName", ""),
                         "url": f"https://date.nager.at/"})
    return rows

def recipes():
    # MealDB random meal only (1/run). Grows over time; dedupe by idMeal.
    seen, rows = load_ids(ROOT / "recipes.jsonl")
    for _ in range(3):
        try:
            meals = (get("https://www.themealdb.com/api/json/v1/1/random.php").get("meals") or [])
        except Exception as ex:
            print(f"recipe failed: {ex}"); continue
        for m in meals:
            rid = f"mealdb:{m.get('idMeal')}"
            if not m.get("idMeal") or rid in seen:
                continue
            seen.add(rid)
            ings = ", ".join(str(m.get(f"strIngredient{i}") or "").strip() for i in range(1, 6) if str(m.get(f"strIngredient{i}") or "").strip())
            rows.append({"id": rid, "source": "mealdb", "title": m.get("strMeal", ""),
                         "category": m.get("strCategory", ""), "area": m.get("strArea", ""),
                         "ingredients": ings, "instructions": (m.get("strInstructions") or "")[:2000],
                         "url": f"https://www.themealdb.com/meal/{m.get('idMeal')}"})
    return rows

def quotes():
    seen, rows = load_ids(ROOT / "quotes.jsonl")
    try:
        data = get("https://type.fit/api/quotes")
    except Exception as ex:
        print(f"quotes failed: {ex}"); return rows
    import hashlib as _h
    for q in data[:50]:
        text = (q.get("text") or "").strip()
        if not text:
            continue
        rid = _h.sha256(text.encode()).hexdigest()[:12]
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "type_fit", "title": text[:80], "quote": text,
                     "author": q.get("author") or "Unknown", "url": "https://type.fit/"})
    return rows

def sun_times():
    # sunrise-sunset.org needs formatted=0 for ISO; default returns 12h strings, kept as-is.
    seen, rows = load_ids(ROOT / "sun_times.jsonl")
    for city, (lat, lon) in CITIES.items():
        try:
            d = get(f"https://api.sunrise-sunset.org/json?lat={lat}&lng={lon}&formatted=0")
        except Exception as ex:
            print(f"sun {city} failed: {ex}"); continue
        res = d.get("results") or {}
        if not res.get("sunrise"):
            continue
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        rid = f"{city}:{today}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "sunrise_sunset", "title": f"{city} sun",
                     "city": city, "date": today, "sunrise": res["sunrise"], "sunset": res.get("sunset", ""),
                     "day_length": res.get("day_length", ""), "url": "https://sunrise-sunset.org/"})
    return rows

GAUGES = ["01646500", "02087500", "01123000", "06893000"]

def water_levels():
    seen, rows = load_ids(ROOT / "water_levels.jsonl")
    sites = ",".join(GAUGES)
    data = get(f"https://waterservices.usgs.gov/nwis/iv/?format=json&sites={sites}&parameterCd=00065")
    for s in data.get("value", {}).get("timeSeries", []):
        vals = (s.get("values") or [{}])[0].get("value") or [{}]
        v = vals[0]
        try:
            level = float(v.get("value"))
        except Exception:
            continue
        site = s.get("sourceInfo", {}).get("siteCode", [{}])[0].get("value", "")
        name = s.get("sourceInfo", {}).get("siteName", site)
        rid = f"usgs:{site}:{v.get('dateTime','')}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "usgs_water", "title": name,
                     "site": site, "level_ft": level, "time_utc": v.get("dateTime", ""),
                     "url": f"https://waterdata.usgs.gov/monitoring/location/{site}"})
    return rows

def launches():
    seen, rows = load_ids(ROOT / "space_launches.jsonl")
    data = get("https://lldev.thespacedevs.com/2.3.0/launches/upcoming/?limit=10")
    for r in data.get("results", []):
        rid = str(r.get("id", ""))
        if not rid or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "thespacedevs", "title": r.get("name", ""),
                     "net": r.get("net", ""), "status": (r.get("status") or {}).get("name", ""),
                     "rocket": (r.get("rocket") or {}).get("name", ""),
                     "pad": (r.get("pad") or {}).get("name", ""),
                     "url": r.get("url", "")})
    return rows

def tv_episodes():
    seen, rows = load_ids(ROOT / "tv_episodes.jsonl")
    # Show ids already used in movies(): Star Wars Rebels=117, plus a few known TVMaze ids.
    for sid in [117, 1, 2]:
        try:
            eps = get(f"https://api.tvmaze.com/shows/{sid}/episodes")
        except Exception as ex:
            print(f"episodes {sid} failed: {ex}"); continue
        for e in eps[:20]:
            rid = f"tvmaze_ep:{e.get('id')}"
            if not e.get("id") or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "tvmaze", "title": e.get("name", ""),
                         "show_id": sid, "season": e.get("season") or 0, "number": e.get("number") or 0,
                         "airdate": e.get("airdate") or "", "summary": strip(e.get("summary", ""))[:500],
                         "url": e.get("url", "")})
    return rows

# NOTE countries/audiobooks/satellites-more: REST Countries v5 deprecated, LibriVox 403, extra sat ids 404. Skipped, not faked.
# NOTE batch 4 dead: OpenFoodFacts 503, Remotive 526, USGS volcano 404, people-in-space timeout, FIRMS 400, pollen null winter. Skipped, not faked.

def cocktails():
    seen, rows = load_ids(ROOT / "cocktails.jsonl")
    for _ in range(3):
        try:
            drinks = get("https://www.thecocktaildb.com/api/json/v1/1/random.php").get("drinks") or []
        except Exception as ex:
            print(f"cocktail failed: {ex}"); continue
        for m in drinks:
            rid = f"cocktaildb:{m.get('idDrink')}"
            if not m.get("idDrink") or rid in seen:
                continue
            seen.add(rid)
            ings = ", ".join(str(m.get(f"strIngredient{i}") or "").strip() for i in range(1, 6) if str(m.get(f"strIngredient{i}") or "").strip())
            rows.append({"id": rid, "source": "cocktaildb", "title": m.get("strDrink", ""),
                         "category": m.get("strCategory", ""), "glass": m.get("strGlass", ""),
                         "alcoholic": m.get("strAlcoholic", ""), "ingredients": ings,
                         "instructions": (m.get("strInstructions") or "")[:2000],
                         "url": f"https://www.thecocktaildb.com/drink/{m.get('idDrink')}"})
    return rows

def nobel_prizes():
    seen, rows = load_ids(ROOT / "nobel_prizes.jsonl")
    try:
        data = get("https://api.nobelprize.org/2.1/nobelPrizes?offset=0&limit=25")
    except Exception as ex:
        print(f"nobel failed: {ex}"); return rows
    for p in data.get("nobelPrizes", []):
        year, cat = str(p.get("awardYear", "")), (p.get("category") or {}).get("en", "")
        if not year or not cat:
            continue
        rid = f"nobel:{year}:{cat}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "nobel_api", "title": f"Nobel Prize in {cat} {year}",
                     "year": year, "category": cat, "date": p.get("dateAwarded", ""),
                     "amount": p.get("prizeAmount") or 0,
                     "url": "https://www.nobelprize.org/prizes"})
    return rows

def nobel_laureates():
    seen, rows = load_ids(ROOT / "nobel_laureates.jsonl")
    try:
        data = get("https://api.nobelprize.org/2.1/laureates?offset=0&limit=25")
    except Exception as ex:
        print(f"nobel laureates failed: {ex}"); return rows
    for p in data.get("laureates", []):
        name = (p.get("fullName") or {}).get("en", "") or (p.get("knownName") or {}).get("en", "")
        if not name:
            continue
        rid = f"nobel-laureate:{p.get('id')}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "nobel_api", "title": name,
                     "gender": p.get("gender", ""), "birth_date": (p.get("birth") or {}).get("date", ""),
                     "url": "https://www.nobelprize.org/prizes"})
    return rows

MARINE_SPOTS = {"Virginia Beach": (36.85, -75.98), "San Diego": (32.72, -117.16), "Miami": (25.79, -80.13)}

def marine_weather():
    seen, rows = load_ids(ROOT / "marine_weather.jsonl")
    for city, (lat, lon) in MARINE_SPOTS.items():
        try:
            d = get(f"https://marine-api.open-meteo.com/v1/marine?latitude={lat}&longitude={lon}&hourly=wave_height,wave_direction&forecast_days=1")
        except Exception as ex:
            print(f"marine {city} failed: {ex}"); continue
        h = d.get("hourly") or {}
        times, waves = h.get("time") or [], h.get("wave_height") or []
        # current-ish hour: first value after now
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
        vals = [(t, w) for t, w in zip(times, waves) if w is not None and t >= now]
        if not vals:
            continue
        t, w = vals[0]
        rid = f"{city}:{t}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "open_meteo_marine", "title": f"{city} waves",
                     "city": city, "wave_height_m": w, "time_utc": t,
                     "url": "https://open-meteo.com/"})
    return rows

def flood_levels():
    # River discharge forecast for a few places. River discharge in m3/s.
    seen, rows = load_ids(ROOT / "flood_levels.jsonl")
    spots = {"Washington DC": (38.9, -77.0), "Nashville": (36.16, -86.78), "St Louis": (38.63, -90.2)}
    for city, (lat, lon) in spots.items():
        try:
            d = get(f"https://flood-api.open-meteo.com/v1/flood?latitude={lat}&longitude={lon}&daily=river_discharge&forecast_days=3")
        except Exception as ex:
            print(f"flood {city} failed: {ex}"); continue
        daily = d.get("daily") or {}
        times, vals = daily.get("time") or [], daily.get("river_discharge") or []
        for t, v in zip(times, vals):
            if v is None:
                continue
            rid = f"{city}:{t}"
            if rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "open_meteo_flood", "title": f"{city} river",
                         "city": city, "discharge_m3s": v, "date": t,
                         "url": "https://open-meteo.com/"})
    return rows

def jobs():
    seen, rows = load_ids(ROOT / "jobs.jsonl")
    try:
        data = get("https://www.arbeitnow.com/api/job-board-api?page=1")
    except Exception as ex:
        print(f"jobs failed: {ex}"); return rows
    for jb in data.get("data", [])[:25]:
        slug = jb.get("slug", "")
        if not slug:
            continue
        rid = f"arbeitnow:{slug}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "arbeitnow", "title": jb.get("title", ""),
                     "company": jb.get("company_name", ""), "location": jb.get("location", ""),
                     "tags": ", ".join(jb.get("tags") or [])[:300],
                     "url": jb.get("url", "")})
    return rows

def stock_news():
    seen, rows = load_ids(ROOT / "stock_news.jsonl")
    for sym in ["AAPL", "TSLA", "NVDA"]:
        q = urllib.parse.quote(f"{sym} stock")
        url = f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"
        try:
            raw = get_html(url)
            root = ET.fromstring(raw)
        except Exception as ex:
            print(f"stock news {sym} failed: {ex}"); continue
        for it in root.iter("item"):
            link = it.findtext("link") or ""
            title = it.findtext("title") or ""
            if not title or not link:
                continue
            rid = hashlib.sha256(link.encode()).hexdigest()[:16]
            if rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "google_news", "title": title[:300],
                         "symbol": sym, "published": it.findtext("pubDate") or "",
                         "url": link})
    return rows

def pet_pictures():
    seen, rows = load_ids(ROOT / "pet_pictures.jsonl")
    try:
        d = get("https://dog.ceo/api/breeds/image/random")
        img = d.get("message", "")
        if img.startswith("http"):
            rid = f"dogceo:{img.split('/')[-1]}"
            if rid not in seen:
                seen.add(rid)
                rows.append({"id": rid, "source": "dogceo", "title": "Dog picture", "kind": "dog", "url": img})
    except Exception as ex:
        print(f"dog failed: {ex}")
    try:
        cats = get("https://cataas.com/api/cats?skip=0&limit=3")
        for c in cats:
            cid = c.get("id")
            if not cid:
                continue
            rid = f"cataas:{cid}"
            if rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "cataas", "title": "Cat picture", "kind": "cat",
                         "url": f"https://cataas.com/cat/{cid}"})
    except Exception as ex:
        print(f"cat failed: {ex}")
    return rows

def asteroids():
    seen, rows = load_ids(ROOT / "asteroids.jsonl")
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    url = f"https://api.nasa.gov/neo/rest/v1/feed?start_date={today}&end_date={today}&api_key=DEMO_KEY"
    try:
        data = get(url)
    except Exception as ex:
        print(f"asteroids failed: {ex}"); return rows
    for day, lst in (data.get("near_earth_objects") or {}).items():
        for a in lst:
            aid = a.get("id", "")
            ca = (a.get("close_approach_data") or [{}])[0]
            rid = f"nasa-neo:{aid}:{ca.get('close_approach_date','')}"
            if not aid or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "nasa_neows", "title": a.get("name", ""),
                         "date": ca.get("close_approach_date", ""),
                         "velocity_kmh": float((ca.get("relative_velocity") or {}).get("kilometers_per_hour") or 0),
                         "hazardous": bool(a.get("is_potentially_hazardous_asteroid")),
                         "url": a.get("nasa_jpl_url", "")})
    return rows

def steam_games():
    seen, rows = load_ids(ROOT / "steam_games.jsonl")
    try:
        d = get("https://store.steampowered.com/api/featuredcategories/?cc=US&l=en")
    except Exception as ex:
        print(f"steam failed: {ex}"); return rows
    for cat in ["top_sellers", "new_releases"]:
        for g in (d.get(cat) or {}).get("items", [])[:15]:
            gid = g.get("id")
            if not gid:
                continue
            rid = f"steam:{gid}"
            if rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "steam_store", "title": g.get("name", ""),
                         "category": cat, "discount_percent": g.get("discount_percent") or 0,
                         "final_price_cents": g.get("final_price") or 0, "currency": g.get("currency", ""),
                         "url": f"https://store.steampowered.com/app/{gid}/"})
    return rows

def safe(name, fn):
    try:
        write(name, fn())
    except Exception as e:
        print(f"{name} failed: {e} (keeping old file if any)")

def main():
    write("wikipedia.jsonl", wiki())
    write("open_library.jsonl", openlibrary())
    write("internet_archive.jsonl", archive())
    write("rss.jsonl", rss())
    write("arxiv.jsonl", arxiv())
    write("usgs_earthquakes.jsonl", usgs())
    write("open_meteo.jsonl", open_meteo())
    safe("world_stats.jsonl", world_stats)
    safe("books.jsonl", books)
    safe("music.jsonl", music)
    safe("money_rates.jsonl", money)
    safe("space.jsonl", space)
    safe("youtube.jsonl", youtube)
    safe("youtube_captions.jsonl", youtube_captions)
    safe("words.jsonl", dictionary)
    safe("movies.jsonl", movies)
    safe("places.jsonl", places)
    safe("sports_scores.jsonl", sports)
    safe("crypto_prices.jsonl", crypto)
    safe("stock_prices.jsonl", stocks)
    safe("movie_scripts.jsonl", movie_scripts)
    safe("podcasts.jsonl", podcasts)
    safe("github_repos.jsonl", github_repos)
    safe("air_quality.jsonl", air_quality)
    safe("holidays.jsonl", holidays)
    safe("recipes.jsonl", recipes)
    safe("quotes.jsonl", quotes)
    safe("sun_times.jsonl", sun_times)
    safe("water_levels.jsonl", water_levels)
    safe("space_launches.jsonl", launches)
    safe("tv_episodes.jsonl", tv_episodes)
    safe("cocktails.jsonl", cocktails)
    safe("nobel_prizes.jsonl", nobel_prizes)
    safe("nobel_laureates.jsonl", nobel_laureates)
    safe("marine_weather.jsonl", marine_weather)
    safe("flood_levels.jsonl", flood_levels)
    safe("jobs.jsonl", jobs)
    safe("stock_news.jsonl", stock_news)
    safe("pet_pictures.jsonl", pet_pictures)
    safe("asteroids.jsonl", asteroids)
    safe("steam_games.jsonl", steam_games)
    for f in ["wikipedia.jsonl", "open_library.jsonl", "internet_archive.jsonl", "rss.jsonl",
              "arxiv.jsonl", "usgs_earthquakes.jsonl", "open_meteo.jsonl", "world_stats.jsonl",
              "books.jsonl", "music.jsonl", "money_rates.jsonl", "space.jsonl",
              "youtube.jsonl", "youtube_captions.jsonl", "words.jsonl", "movies.jsonl",
              "places.jsonl", "sports_scores.jsonl", "crypto_prices.jsonl", "stock_prices.jsonl",
              "movie_scripts.jsonl", "podcasts.jsonl", "github_repos.jsonl", "air_quality.jsonl",
              "holidays.jsonl", "recipes.jsonl", "quotes.jsonl", "sun_times.jsonl",
              "water_levels.jsonl", "space_launches.jsonl", "tv_episodes.jsonl",
              "cocktails.jsonl", "nobel_prizes.jsonl", "nobel_laureates.jsonl", "marine_weather.jsonl",
              "flood_levels.jsonl", "jobs.jsonl", "stock_news.jsonl", "pet_pictures.jsonl",
              "asteroids.jsonl", "steam_games.jsonl"]:
        assert (ROOT / f).stat().st_size > 0, f"empty: {f}"

if __name__ == "__main__":
    main()
