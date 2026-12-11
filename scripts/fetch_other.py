#!/usr/bin/env python3
"""Public no-signup sources. Stdlib only, except YouTube captions (yt-dlp).
Env caps: FETCH_LIMIT (default 50), YT_CAPTION_VIDEOS (default 3 per run)."""
import hashlib, html, json, math, os, re, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "datasets"
LIMIT = int(os.environ.get("FETCH_LIMIT", "50"))
FEEDS = {
    "hacker_news_rss": "https://news.ycombinator.com/rss",
    "bbc_top": "https://feeds.bbci.co.uk/news/rss.xml",
    "nasa_apod": "https://www.nasa.gov/feed/",
}
TOPIC_FEEDS = {
    "news_tech": "https://feeds.bbci.co.uk/news/technology/rss.xml",
    "news_world": "https://feeds.bbci.co.uk/news/world/rss.xml",
    "news_science": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
    "news_money": "https://feeds.bbci.co.uk/news/business/rss.xml",
    "news_health": "https://feeds.bbci.co.uk/news/health/rss.xml",
    "news_ent": "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
}
TICK = []  # rows new this run, dumped to runs/YYYY-MM-DD/HHMM.jsonl at end of main

# --- optional GitHub token: raises 60 req/hr to 5000 ---
_GH = os.environ.get("GITHUB_TOKEN", "").strip()
if _GH:
    class _Auth(urllib.request.BaseHandler):
        def http_request(self, req):
            if "api.github.com" in req.full_url:
                req.add_header("Authorization", "Bearer " + _GH)
            return req
        https_request = http_request
    urllib.request.install_opener(urllib.request.build_opener(_Auth()))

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
    DATA.mkdir(parents=True, exist_ok=True)
    p = DATA / name
    old_ids, old_rows = set(), []
    if p.exists():
        try:
            old_ids, old_rows = load_ids(p)
        except Exception:
            pass
    # one row per id, fetcher order kept
    uniq, have = [], set()
    for r in rows:
        rid = str(r.get("id"))
        if rid in have:
            continue
        have.add(rid); uniq.append(r)
    # never drop a row we already had, even if this fetch returned less
    uniq += [r for r in old_rows if str(r.get("id")) not in have]
    new = 0
    for r in uniq:
        if str(r.get("id")) not in old_ids:
            new += 1
            TICK.append({**r, "file": name})
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in uniq)
    try:
        same = p.exists() and p.read_text() == text
    except Exception:
        same = False
    if not same:
        p.write_text(text)
    print(f"{name}: {len(uniq)} (+{new} new){'' if not same else ' unchanged'}")
    return new

def write_tick():
    """One new file per run: runs/YYYY-MM-DD/HHMM.jsonl with only this run's new rows."""
    if not TICK:
        print("tick: 0 new rows, no tick file")
        return
    now = datetime.now(timezone.utc)
    d = ROOT / "runs" / now.strftime("%Y-%m-%d")
    d.mkdir(parents=True, exist_ok=True)
    p = d / (now.strftime("%H%M") + ".jsonl")
    with p.open("a") as f:
        for r in TICK:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"tick file: {p.relative_to(ROOT)} +{len(TICK)} rows")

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

def rss_items(url):
    root = ET.fromstring(get(url, binary=True))
    for item in root.iter():
        if not item.tag.endswith("item"):
            continue
        yield {c.tag.split("}")[-1]: (c.text or "").strip() for c in item}

def rss_row(d, source, topic=""):
    link = d.get("link") or d.get("guid") or ""
    rid = hashlib.sha256(link.encode()).hexdigest()[:16] if link else ""
    if not rid:
        return None
    row = {"id": rid, "source": source, "title": strip(d.get("title", "")),
           "text": strip(d.get("description", ""))[:2000], "url": link,
           "published": d.get("pubDate", "")}
    if topic:
        row["topic"] = topic
    return row

def rss():
    seen, rows = load_ids(DATA / "rss.jsonl")
    for name, url in FEEDS.items():
        try:
            items = list(rss_items(url))
        except Exception as e:
            print(f"rss {name} failed: {e}"); continue
        for d in items:
            row = rss_row(d, f"rss:{name}")
            if not row or row["id"] in seen:
                continue
            seen.add(row["id"]); rows.append(row)
    return rows

def news_file(topic, url):
    seen, rows = load_ids(DATA / f"{topic}.jsonl")
    for d in rss_items(url):
        row = rss_row(d, topic, topic=topic)
        if not row or row["id"] in seen:
            continue
        seen.add(row["id"]); rows.append(row)
    return rows

def wiki_recent():
    seen, rows = load_ids(DATA / "wiki_recent.jsonl")
    q = urllib.parse.urlencode({
        "action": "query", "list": "recentchanges", "rcprop": "title|timestamp|ids",
        "rcshow": "!bot", "cmlimit": LIMIT, "rctype": "edit",
        "format": "json", "formatversion": 2})
    changes = get(f"https://en.wikipedia.org/w/api.php?{q}")["query"]["recentchanges"]
    for c in changes:
        rid = str(c["rcid"])
        if rid in seen:
            continue
        seen.add(rid)
        slug = urllib.parse.quote(c["title"].replace(" ", "_"))
        rows.append({"id": rid, "source": "wiki_recent", "title": c["title"],
                     "pageid": c["pageid"], "revid": c["revid"], "time_utc": c["timestamp"],
                     "url": f"https://en.wikipedia.org/wiki/{slug}"})
    return rows

ATOM = "{http://www.w3.org/2005/Atom}"

def arxiv():
    q = urllib.parse.urlencode({"search_query": "all:ai", "start": 0, "max_results": LIMIT,
                                "sortBy": "submittedDate", "sortOrder": "descending"})
    root = ET.fromstring(get(f"https://export.arxiv.org/api/query?{q}", binary=True))
    seen, rows = load_ids(DATA / "arxiv.jsonl")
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
    seen, rows = load_ids(DATA / "usgs_earthquakes.jsonl")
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
    seen, rows = load_ids(DATA / "open_meteo.jsonl")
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
    seen, rows = load_ids(DATA / "world_stats.jsonl")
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
    seen, rows = load_ids(DATA / "books.jsonl")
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
    seen, rows = load_ids(DATA / "music.jsonl")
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
    seen, rows = load_ids(DATA / "money_rates.jsonl")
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
    seen, rows = load_ids(DATA / "space.jsonl")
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
    seen, rows = load_ids(DATA / "youtube.jsonl")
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
    seen, rows = load_ids(DATA / "youtube_captions.jsonl")
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        print("yt-dlp not installed, skipping captions"); return rows
    cap_max = int(os.environ.get("YT_CAPTION_VIDEOS", "3"))
    _, vids = load_ids(DATA / "youtube.jsonl")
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
    seen, rows = load_ids(DATA / "words.jsonl")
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
    seen, rows = load_ids(DATA / "movies.jsonl")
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
    seen, rows = load_ids(DATA / "places.jsonl")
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
    seen, rows = load_ids(DATA / "sports_scores.jsonl")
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
    seen, rows = load_ids(DATA / "crypto_prices.jsonl")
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
    seen, rows = load_ids(DATA / "stock_prices.jsonl")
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
    seen, rows = load_ids(DATA / "movie_scripts.jsonl")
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
    seen, rows = load_ids(DATA / "podcasts.jsonl")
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
    seen, rows = load_ids(DATA / "github_repos.jsonl")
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
    seen, rows = load_ids(DATA / "air_quality.jsonl")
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
    seen, rows = load_ids(DATA / "holidays.jsonl")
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
    seen, rows = load_ids(DATA / "recipes.jsonl")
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
    seen, rows = load_ids(DATA / "quotes.jsonl")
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
    seen, rows = load_ids(DATA / "sun_times.jsonl")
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
    seen, rows = load_ids(DATA / "water_levels.jsonl")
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
    seen, rows = load_ids(DATA / "space_launches.jsonl")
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
    seen, rows = load_ids(DATA / "tv_episodes.jsonl")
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
    seen, rows = load_ids(DATA / "cocktails.jsonl")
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
    seen, rows = load_ids(DATA / "nobel_prizes.jsonl")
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
    seen, rows = load_ids(DATA / "nobel_laureates.jsonl")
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
    seen, rows = load_ids(DATA / "marine_weather.jsonl")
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
    seen, rows = load_ids(DATA / "flood_levels.jsonl")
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
    seen, rows = load_ids(DATA / "jobs.jsonl")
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
    seen, rows = load_ids(DATA / "stock_news.jsonl")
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
    seen, rows = load_ids(DATA / "pet_pictures.jsonl")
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
    seen, rows = load_ids(DATA / "asteroids.jsonl")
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
    seen, rows = load_ids(DATA / "steam_games.jsonl")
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

# NOTE batch 5 dead (tested, skipped not faked): APOD 503, extra sats 404, BGG 401, Met 410, GoogleBooks 429, OpenAQ 410, GovTrack 403, Xeno-canto v2 404/v3 401, NOAA stations 403, pollen null winter.

def _cities5():
    return {"New York": (40.71, -74.01), "London": (51.51, -0.13), "Los Angeles": (34.05, -118.24), "Tokyo": (35.68, 139.69), "Paris": (48.85, 2.35)}

def snow_soil():
    seen, rows = load_ids(DATA / "snow_soil.jsonl")
    for city, (lat, lon) in _cities5().items():
        try:
            d = get(f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&hourly=snow_depth,soil_temperature_0cm&forecast_days=1")
        except Exception as ex:
            print(f"snow {city} failed: {ex}"); continue
        h = d.get("hourly") or {}
        vals = [(t, s, st) for t, s, st in zip(h.get("time", []), h.get("snow_depth", []), h.get("soil_temperature_0cm", [])) if s is not None]
        if not vals:
            continue
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
        t, s, st = next((v for v in vals if v[0] >= now), vals[-1])
        rid = f"{city}:{t}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "open_meteo", "title": f"{city} snow/soil", "city": city,
                     "snow_depth_m": float(s), "soil_temp_c": float(st) if st is not None else 0.0,
                     "time_utc": t, "url": "https://open-meteo.com/"})
    return rows

def sea_temp():
    seen, rows = load_ids(DATA / "sea_temp.jsonl")
    for city, (lat, lon) in MARINE_SPOTS.items():
        try:
            d = get(f"https://marine-api.open-meteo.com/v1/marine?latitude={lat}&longitude={lon}&hourly=sea_surface_temperature&forecast_days=1")
        except Exception as ex:
            print(f"sea {city} failed: {ex}"); continue
        h = d.get("hourly") or {}
        vals = [(t, v) for t, v in zip(h.get("time", []), h.get("sea_surface_temperature", [])) if v is not None]
        if not vals:
            continue
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
        t, v = next((x for x in vals if x[0] >= now), vals[-1])
        rid = f"sst:{city}:{t}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "open_meteo_marine", "title": f"{city} sea temp", "city": city,
                     "sea_temp_c": float(v), "time_utc": t, "url": "https://open-meteo.com/"})
    return rows

def hist_weather():
    # shortcut: fixed 2-day window ending yesterday; grows 2 rows/city/run.
    seen, rows = load_ids(DATA / "hist_weather.jsonl")
    end = datetime.now(timezone.utc).date()
    start = end.fromordinal(end.toordinal() - 2)
    for city, (lat, lon) in _cities5().items():
        try:
            d = get(f"https://historical-forecast-api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&start_date={start}&end_date={end}&daily=temperature_2m_max,temperature_2m_min,precipitation_sum")
        except Exception as ex:
            print(f"hist {city} failed: {ex}"); continue
        dy = d.get("daily") or {}
        for t, mx, mn, pr in zip(dy.get("time", []), dy.get("temperature_2m_max", []), dy.get("temperature_2m_min", []), dy.get("precipitation_sum", [])):
            if mx is None:
                continue
            rid = f"{city}:{t}"
            if rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "open_meteo_hist", "title": f"{city} {t}", "city": city,
                         "date": t, "temp_max_c": float(mx), "temp_min_c": float(mn) if mn is not None else 0.0,
                         "precip_mm": float(pr) if pr is not None else 0.0, "url": "https://open-meteo.com/"})
    return rows

def metar():
    seen, rows = load_ids(DATA / "metar.jsonl")
    codes = "KJFK,KLAX,EGLL,RJTT,LFPG"
    try:
        data = get(f"https://aviationweather.gov/api/data/metar?ids={codes}&format=json")
    except Exception as ex:
        print(f"metar failed: {ex}"); return rows
    for r in data:
        icao = r.get("icaoId", "")
        rt = r.get("reportTime", "") or str(r.get("obsTime", ""))
        rid = f"{icao}:{rt}"
        if not icao or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "aviationweather", "title": f"{icao} weather", "icao": icao,
                     "temp_c": float(r.get("temp") or 0), "wind_dir": int(r["wdir"]) if str(r.get("wdir", "")).isdigit() else 0, "wind_speed": int(r["wspd"]) if str(r.get("wspd", "")).isdigit() else 0,
                     "pressure_hpa": float(r.get("altim") or 0), "time_utc": rt, "url": "https://aviationweather.gov/"})
    return rows

TIDE_STATIONS = ["8779748", "9414290", "8454000"]  # Galveston, San Francisco, Providence

def tides():
    seen, rows = load_ids(DATA / "tides.jsonl")
    for st in TIDE_STATIONS:
        try:
            d = get(f"https://api.tidesandcurrents.noaa.gov/api/prod/datagetter?date=today&station={st}&product=predictions&datum=MLLW&time_zone=gmt&units=english&format=json&interval=hilo")
        except Exception as ex:
            print(f"tide {st} failed: {ex}"); continue
        for p in d.get("predictions", []):
            rid = f"tide:{st}:{p.get('t','')}:{p.get('type','')}"
            if rid in seen or not p.get("t"):
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "noaa_tides", "title": f"Tide {st} {p.get('type','')}",
                         "station": st, "height_ft": float(p.get("v") or 0), "kind": p.get("type", ""),
                         "time_utc": p.get("t", ""), "url": "https://tidesandcurrents.noaa.gov/"})
    return rows

SWPC = "https://services.swpc.noaa.gov"

def aurora():
    seen, rows = load_ids(DATA / "aurora.jsonl")
    try:
        d = get(f"{SWPC}/json/ovation_aurora_latest.json")
    except Exception as ex:
        print(f"aurora failed: {ex}"); return rows
    obs = d.get("Observation Time", "")
    coords = d.get("coordinates") or []
    vals = [c[2] for c in coords if len(c) > 2 and c[2] is not None]
    if not vals:
        return rows
    rid = f"aurora:{obs}"
    if rid not in seen:
        seen.add(rid)
        rows.append({"id": rid, "source": "noaa_swpc", "title": "Aurora ovation now", "observed": obs,
                     "max_probability": float(max(vals)), "mean_probability": float(sum(vals)) / len(vals),
                     "url": "https://www.swpc.noaa.gov/"})
    return rows

def solar_wind():
    seen, rows = load_ids(DATA / "solar_wind.jsonl")
    try:
        data = get(f"{SWPC}/products/summary/solar-wind-speed.json")
    except Exception as ex:
        print(f"solar wind failed: {ex}"); return rows
    for r in data[-5:]:
        t = r.get("time_tag", "")
        sp = r.get("proton_speed")
        if not t or sp is None:
            continue
        rid = f"solarwind:{t}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "noaa_swpc", "title": "Solar wind speed", "speed_km_s": float(sp),
                     "time_utc": t, "url": "https://www.swpc.noaa.gov/"})
    return rows

def nasa_images():
    seen, rows = load_ids(DATA / "nasa_images.jsonl")
    q = urllib.parse.quote("moon mars")
    try:
        d = get(f"https://images-api.nasa.gov/search?q={q}&media_type=image&page_size=25")
    except Exception as ex:
        print(f"nasa images failed: {ex}"); return rows
    for it in (d.get("collection") or {}).get("items", []):
        data = (it.get("data") or [{}])[0]
        nid, title = data.get("nasa_id", ""), (data.get("title") or "").strip()
        rid = f"nasaimg:{nid}"
        if not nid or not title or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "nasa_images", "title": title[:300], "date": data.get("date_created", "")[:10],
                     "description": strip(data.get("description", ""))[:500], "url": it.get("href", "")})
    return rows

def exoplanets():
    seen, rows = load_ids(DATA / "exoplanets.jsonl")
    q = urllib.parse.quote("select top 25 pl_name,pl_orbper,pl_eqt,pl_bmasse from ps where pl_eqt is not null order by pl_eqt desc")
    url = f"https://exoplanetarchive.ipac.caltech.edu/TAP/sync?query={q}&format=json"
    try:
        data = get(url)
    except Exception as ex:
        print(f"exoplanets failed: {ex}"); return rows
    for r in data:
        name = (r.get("pl_name") or "").strip()
        if not name:
            continue
        rid = f"exo:{name}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "nasa_exoplanet_archive", "title": name,
                     "orbital_period_days": float(r.get("pl_orbper") or 0), "temp_k": float(r.get("pl_eqt") or 0),
                     "mass_earth": float(r.get("pl_bmasse") or 0), "url": "https://exoplanetarchive.ipac.caltech.edu/"})
    return rows

def moon_phase():
    # Age from known new moon 2000-01-06 18:14 UTC; phase fraction = age/29.53059.
    seen, rows = load_ids(DATA / "moon_phase.jsonl")
    now = datetime.now(timezone.utc)
    known = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
    age = ((now - known).total_seconds() / 86400) % 29.53059
    rid = f"moon:{now.strftime('%Y-%m-%d')}"
    if rid not in seen:
        seen.add(rid)
        rows.append({"id": rid, "source": "computed", "title": "Moon phase today",
                     "age_days": round(age, 2), "illumination": round((1 - math.cos(2 * math.pi * age / 29.53059)) / 2, 3),
                     "date": now.strftime("%Y-%m-%d"), "url": "https://en.wikipedia.org/wiki/Lunar_phase"})
    return rows

def commodities():
    seen, rows = load_ids(DATA / "commodities.jsonl")
    for sym, name in [("GC=F", "Gold"), ("CL=F", "Oil WTI"), ("SI=F", "Silver"), ("HG=F", "Copper")]:
        try:
            d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=1d&interval=1m")
        except Exception as ex:
            print(f"commodity {sym} failed: {ex}"); continue
        meta = (d.get("chart", {}).get("result") or [{}])[0].get("meta") or {}
        price = meta.get("regularMarketPrice")
        ts = meta.get("regularMarketTime") or 0
        if price is None:
            continue
        rid = f"{sym}:{ts}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "yahoo_finance", "title": f"{name} ${price}", "symbol": sym,
                     "price_usd": float(price), "currency": meta.get("currency", "USD"), "timestamp": int(ts) or 0,
                     "url": f"https://finance.yahoo.com/quote/{urllib.parse.quote(sym)}"})
    return rows

def pokeapi():
    seen, rows = load_ids(DATA / "pokemon.jsonl")
    try:
        d = get("https://pokeapi.co/api/v2/pokemon?limit=25")
    except Exception as ex:
        print(f"pokemon failed: {ex}"); return rows
    for r in d.get("results", []):
        num = (r.get("url") or "").rstrip("/").split("/")[-1]
        rid = f"pokemon:{num}"
        if not num or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "pokeapi", "title": r.get("name", "").title(),
                     "number": int(num), "url": r.get("url", "")})
    return rows

def dog_breeds():
    seen, rows = load_ids(DATA / "dog_breeds.jsonl")
    try:
        d = get("https://dog.ceo/api/breeds/list/all")
        msg = d.get("message") or {}
    except Exception as ex:
        print(f"dog breeds failed: {ex}"); return rows
    for breed, subs in list(msg.items())[:50]:
        rid = f"breed:{breed}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "dogceo", "title": breed.title(), "breed": breed,
                     "sub_breeds": ", ".join(subs or []), "url": f"https://dog.ceo/dog-api/"})
    return rows

def cat_tags():
    seen, rows = load_ids(DATA / "cat_tags.jsonl")
    try:
        data = get("https://cataas.com/api/tags")
    except Exception as ex:
        print(f"cat tags failed: {ex}"); return rows
    for t in [x for x in data if str(x).strip() and len(str(x)) < 60][:30]:
        rid = f"cattag:{t}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "cataas", "title": str(t), "tag": str(t), "url": "https://cataas.com/"})
    return rows

def coffees():
    seen, rows = load_ids(DATA / "coffees.jsonl")
    try:
        data = get("https://api.sampleapis.com/coffee/hot")
    except Exception as ex:
        print(f"coffee failed: {ex}"); return rows
    for c in data[:25]:
        title = (c.get("title") or "").strip()
        if not title:
            continue
        rid = f"coffee:{hashlib.sha256(title.encode()).hexdigest()[:10]}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "sampleapis", "title": title, "description": strip(c.get("description", ""))[:500],
                     "ingredients": ", ".join(c.get("ingredients") or []), "url": "https://sampleapis.com/coffee/hot"})
    return rows

def beers():
    seen, rows = load_ids(DATA / "beers.jsonl")
    try:
        data = get("https://api.sampleapis.com/beers/ale")
    except Exception as ex:
        print(f"beer failed: {ex}"); return rows
    for c in data[:25]:
        name = (c.get("name") or "").strip()
        if not name:
            continue
        rid = f"beer:{hashlib.sha256(name.encode()).hexdigest()[:10]}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "sampleapis", "title": name, "brewery": c.get("brewery") or "",
                     "style": (c.get("style") or {}).get("name", "") if isinstance(c.get("style"), dict) else str(c.get("style") or ""),
                     "price": str(c.get("price") or ""), "url": "https://sampleapis.com/beers/ale"})
    return rows

# loc_books removed: loc.gov returned 403/timeout repeatedly (tested). Not faked.

def aic_art():
    seen, rows = load_ids(DATA / "aic_art.jsonl")
    try:
        d = get("https://api.artic.edu/api/v1/artworks?fields=id,title,artist_title,date_display&limit=25")
    except Exception as ex:
        print(f"aic failed: {ex}"); return rows
    for r in d.get("data", []):
        rid = f"aic:{r.get('id')}"
        if rid in seen or not r.get("id"):
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "artic", "title": (r.get("title") or "Untitled")[:300],
                     "artist": r.get("artist_title") or "", "date_display": r.get("date_display") or "",
                     "url": f"https://www.artic.edu/artworks/{r.get('id')}"})
    return rows

# openverse removed: anonymous access now 401 for page_size>2 (tested). Not faked.

def deezer_chart():
    seen, rows = load_ids(DATA / "deezer_chart.jsonl")
    try:
        d = get("https://api.deezer.com/chart/0/tracks")
    except Exception as ex:
        print(f"deezer failed: {ex}"); return rows
    for r in (d.get("data") or [])[:25]:
        rid = f"deezer:{r.get('id')}"
        if rid in seen or not r.get("id"):
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "deezer", "title": r.get("title", ""),
                     "artist": (r.get("artist") or {}).get("name", ""), "duration_s": int(r.get("duration") or 0),
                     "url": r.get("link", "")})
    return rows

def lichess_puzzle():
    seen, rows = load_ids(DATA / "lichess_puzzle.jsonl")
    try:
        d = get("https://lichess.org/api/puzzle/daily")
    except Exception as ex:
        print(f"lichess failed: {ex}"); return rows
    puzzle = d.get("puzzle") or {}
    game = d.get("game") or {}
    pid = puzzle.get("id", "")
    if pid:
        rid = f"lichespuzzle:{pid}"
        if rid not in seen:
            seen.add(rid)
            rows.append({"id": rid, "source": "lichess", "title": "Daily chess puzzle", "puzzle_id": pid,
                         "rating": int(puzzle.get("rating") or 0), "moves": len(puzzle.get("moves") or []),
                         "pgn": (game.get("pgn") or "")[:1000], "url": f"https://lichess.org/puzzle/{pid}"})
    return rows

def rickmorty():
    seen, rows = load_ids(DATA / "rickmorty_chars.jsonl")
    try:
        d = get("https://rickandmortyapi.com/api/character/1,2,3,4,5")
    except Exception as ex:
        print(f"rickmorty failed: {ex}"); return rows
    for r in d:
        rid = f"rm:{r.get('id')}"
        if rid in seen or not r.get("id"):
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "rickmortyapi", "title": r.get("name", ""),
                     "status": r.get("status", ""), "species": r.get("species", ""),
                     "gender": r.get("gender", ""), "image": r.get("image", ""), "url": r.get("url", "")})
    return rows

def ghibli():
    seen, rows = load_ids(DATA / "ghibli_films.jsonl")
    try:
        data = get("https://ghibliapi.vercel.app/films")
    except Exception as ex:
        print(f"ghibli failed: {ex}"); return rows
    for f in data[:25]:
        rid = f"ghibli:{f.get('id')}"
        if rid in seen or not f.get("id"):
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "ghibliapi", "title": f.get("title", ""),
                     "release_year": str(f.get("release_date") or ""), "director": f.get("director", ""),
                     "score_text": str(f.get("rt_score") or ""), "url": f.get("url", "")})
    return rows

def wiki_day():
    seen, rows = load_ids(DATA / "wiki_day.jsonl")
    today = datetime.now(timezone.utc)
    # featured article
    try:
        d = get(f"https://api.wikimedia.org/feed/v1/wikipedia/en/featured/{today.strftime('%Y/%m/%d')}")
        tfa = d.get("tfa") or {}
        title = strip(tfa.get("displaytitle", "")) or tfa.get("title", "").replace("_", " ")
        if title:
            rid = f"featured:{today.strftime('%Y-%m-%d')}"
            if rid not in seen:
                seen.add(rid)
                rows.append({"id": rid, "source": "wikimedia_feed", "title": title, "kind": "featured",
                             "date": today.strftime("%Y-%m-%d"), "url": "https://en.wikipedia.org/wiki/" + tfa.get("title", "")})
    except Exception as ex:
        print(f"wiki featured failed: {ex}")
    # on this day: selected events + births
    try:
        d = get(f"https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/all/{today.strftime('%m/%d')}")
    except Exception as ex:
        print(f"onthisday failed: {ex}"); d = {}
    for kind in ("selected", "births", "deaths"):
        for e in (d.get(kind) or [])[:8]:
            text = strip(e.get("text", ""))[:500]
            year = str(e.get("year", ""))
            if not text:
                continue
            rid = f"otd:{kind}:{today.strftime('%m-%d')}:{hashlib.sha256(text.encode()).hexdigest()[:8]}"
            if rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "wikimedia_feed", "title": f"{year} {kind}".strip(), "kind": kind,
                         "year": year, "text": text, "date": today.strftime("%Y-%m-%d"),
                         "url": "https://en.wikipedia.org/wiki/" + today.strftime("%B_%d")})
    return rows

def sec_tickers():
    # SEC requires a declared UA with contact; generic UA gets 403. One call/run.
    seen, rows = load_ids(DATA / "sec_tickers.jsonl")
    req = urllib.request.Request("https://www.sec.gov/files/company_tickers.json",
        headers={"User-Agent": "mrfentmen-data/1.0 admin@mrfentmen.example.com"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
    except Exception as ex:
        print(f"sec tickers failed: {ex}"); return rows
    for v in list(d.values())[:50]:
        cik, ticker = v.get("cik_str"), v.get("ticker") or ""
        rid = f"sec:{ticker}"
        if not ticker or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "sec_edgar", "title": v.get("title") or ticker, "ticker": ticker,
                     "cik": int(cik or 0), "url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}"})
    rows = rows[:200]
    return rows

def uk_postcodes():
    seen, rows = load_ids(DATA / "uk_postcodes.jsonl")
    for _ in range(5):
        try:
            d = get("https://api.postcodes.io/random/postcodes")
        except Exception as ex:
            print(f"postcode failed: {ex}"); continue
        r = d.get("result") or {}
        pc = r.get("postcode", "")
        rid = f"ukpc:{pc}"
        if not pc or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "postcodes_io", "title": pc, "postcode": pc,
                     "country": r.get("country") or "", "region": r.get("region") or "",
                     "admin_district": r.get("admin_district") or "",
                     "latitude": float(r.get("latitude") or 0), "longitude": float(r.get("longitude") or 0),
                     "url": "https://postcodes.io/"})
    return rows

def inat_obs():
    seen, rows = load_ids(DATA / "inat_obs.jsonl")
    try:
        d = get("https://api.inaturalist.org/v1/observations?photos=true&per_page=25&order=desc&order_by=created_at")
    except Exception as ex:
        print(f"inat failed: {ex}"); return rows
    for r in d.get("results", []):
        oid = r.get("id")
        rid = f"inat:{oid}"
        if rid in seen or not oid:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "inaturalist", "title": (r.get("taxon") or {}).get("name") or "Nature observation",
                     "observed_on": str(r.get("observed_on") or ""), "place": r.get("place_guess") or "",
                     "url": r.get("uri", "")})
    return rows

def gbif_species():
    seen, rows = load_ids(DATA / "gbif_species.jsonl")
    try:
        d = get("https://api.gbif.org/v1/species/search?q=eagle&limit=25")
    except Exception as ex:
        print(f"gbif failed: {ex}"); return rows
    for r in d.get("results", [])[:25]:
        rid = f"gbif:{r.get('key')}"
        if rid in seen or not r.get("key"):
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "gbif", "title": r.get("scientificName") or r.get("canonicalName") or "",
                     "kingdom": r.get("kingdom") or "", "class": r.get("class") or "",
                     "url": f"https://www.gbif.org/species/{r.get('key')}"})
    return rows

def ol_authors():
    seen, rows = load_ids(DATA / "ol_authors.jsonl")
    try:
        d = get("https://openlibrary.org/search/authors.json?q=a&limit=25")
    except Exception as ex:
        print(f"ol authors failed: {ex}"); return rows
    for r in d.get("docs", [])[:25]:
        key = r.get("key", "")
        rid = f"olauthor:{key}"
        if not key or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "ol_authors", "title": r.get("name", ""),
                     "birth_year": r.get("birth_date") or "", "top_work": (r.get("top_work") or "")[:200],
                     "url": f"https://openlibrary.org/authors/{key}"})
    return rows

def city_pop():
    # CountriesNow returns all cities in one big payload; take a rotating 25 by day-of-year.
    seen, rows = load_ids(DATA / "city_pop.jsonl")
    try:
        d = get("https://countriesnow.space/api/v0.1/countries/population/cities")
    except Exception as ex:
        print(f"city pop failed: {ex}"); return rows
    doy = datetime.now(timezone.utc).timetuple().tm_yday
    data = d.get("data") or []
    for c in data[doy * 25 % max(1, len(data)): doy * 25 % max(1, len(data)) + 25]:
        rid = f"citypop:{c.get('city')}:{c.get('country')}"
        if rid in seen or not c.get("city"):
            continue
        seen.add(rid)
        counts = c.get("populationCounts") or [{}]
        rows.append({"id": rid, "source": "countriesnow", "title": c.get("city", ""), "city": c.get("city", ""),
                     "country": c.get("country", ""), "latest_year": str(counts[-1].get("year") or ""),
                     "population": float(counts[-1].get("value") or 0),
                     "url": "https://countriesnow.space/"})
    return rows


# ---- batch 6: live churn sources (all no key, all tested live 2026-12-11) ----
PLANES_MAX = int(os.environ.get("PLANES_MAX", "20"))
MASTODON_MAX = int(os.environ.get("MASTODON_MAX", "20"))

def mastodon_live():
    # mastodon.social needs auth (422); fosstodon public timeline is open.
    seen, rows = load_ids(DATA / "mastodon.jsonl")
    d = get("https://fosstodon.org/api/v1/timelines/public?limit=%d" % MASTODON_MAX)
    for s in d[:MASTODON_MAX]:
        sid = str(s.get("id", ""))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        acct = (s.get("account") or {}).get("acct", "")
        rows.append({"id": sid, "source": "fosstodon", "title": strip_html(s.get("content", ""))[:120],
                     "author": acct, "text": strip_html(s.get("content", ""))[:2000],
                     "time_utc": s.get("created_at", ""),
                     "url": s.get("url", "") or s.get("uri", "")})
    return rows

def opensky_planes():
    seen, rows = load_ids(DATA / "planes.jsonl")
    d = get("https://opensky-network.org/api/states/all?lamin=40&lomin=-10&lamax=60&lomax=30")
    for st in (d.get("states") or [])[:PLANES_MAX]:
        icao, ts = str(st[0]), st[4]
        rid = f"{icao}:{ts}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "opensky", "title": (st[1] or icao).strip(),
                     "country": st[2] or "", "longitude": st[5], "latitude": st[6],
                     "altitude_m": float(st[7]) if st[7] is not None else 0.0,
                     "velocity_mps": float(st[9]) if st[9] is not None else 0.0,
                     "on_ground": bool(st[8]),
                     "time_utc": datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else "",
                     "url": "https://opensky-network.org/"})
    return rows

def nvd_cves():
    seen, rows = load_ids(DATA / "cves.jsonl")
    d = get("https://services.nvd.nist.gov/rest/json/cves/2.0?resultsPerPage=50")
    for v in d.get("vulnerabilities", []):
        c = v.get("cve", {})
        cid = c.get("id", "")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        desc = next((x.get("value", "") for x in c.get("descriptions", []) if x.get("lang") == "en"), "")
        score = 0.0
        for k in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
            m = (c.get("metrics") or {}).get(k) or []
            if m:
                score = float(((m[0].get("cvssData") or {}).get("baseScore")) or 0)
                break
        rows.append({"id": cid, "source": "nvd", "title": desc[:300],
                     "cvss_score": score, "published": c.get("published", ""),
                     "url": f"https://nvd.nist.gov/vuln/detail/{cid}"})
    return rows

def lobsters():
    seen, rows = load_ids(DATA / "lobsters.jsonl")
    for s in get("https://lobste.rs/hottest.json"):
        sid = str(s.get("short_id", ""))
        if not sid or sid in seen:
            continue
        seen.add(sid)
        rows.append({"id": sid, "source": "lobsters", "title": s.get("title", ""),
                     "url": s.get("url", "") or s.get("comments_url", ""),
                     "score": int(s.get("score") or 0), "comments": int(s.get("comment_count") or 0),
                     "tags": ", ".join(s.get("tags") or []), "time_utc": s.get("created_at", "")})
    return rows

def devto():
    seen, rows = load_ids(DATA / "devto.jsonl")
    for a in get("https://dev.to/api/articles?per_page=30"):
        aid = str(a.get("id", ""))
        if not aid or aid in seen:
            continue
        seen.add(aid)
        rows.append({"id": aid, "source": "devto", "title": a.get("title", ""),
                     "url": a.get("url", ""), "tags": ", ".join(a.get("tag_list") or []),
                     "reactions": int(a.get("public_reactions_count") or 0),
                     "time_utc": a.get("published_at", "")})
    return rows

def stack_questions():
    seen, rows = load_ids(DATA / "stackoverflow.jsonl")
    d = get("https://api.stackexchange.com/2.3/questions?site=stackoverflow&pagesize=30&order=desc&sort=activity")
    for q in d.get("items", []):
        qid = str(q.get("question_id", ""))
        if not qid or qid in seen:
            continue
        seen.add(qid)
        rows.append({"id": qid, "source": "stackexchange", "title": strip(q.get("title", "")),
                     "url": q.get("link", ""), "score": int(q.get("score") or 0),
                     "answers": int(q.get("answer_count") or 0),
                     "time_utc": datetime.fromtimestamp(int(q.get("last_activity_date") or 0), timezone.utc).isoformat()})
    return rows

def mempool_blocks():
    seen, rows = load_ids(DATA / "bitcoin_blocks.jsonl")
    for b in get("https://mempool.space/api/blocks"):
        bid = b.get("id", "")
        if not bid or bid in seen:
            continue
        seen.add(bid)
        rows.append({"id": bid, "source": "mempool", "title": f"block {b.get('height')}",
                     "height": int(b.get("height") or 0), "tx_count": int(b.get("tx_count") or 0),
                     "size": int(b.get("size") or 0), "timestamp": int(b.get("timestamp") or 0),
                     "url": f"https://mempool.space/block/{bid}"})
    return rows

def wiki_pageviews():
    # daily top 1000; yesterday is often not published yet, so walk back up to 5 days.
    seen, rows = load_ids(DATA / "wiki_pageviews.jsonl")
    import urllib.error
    today = datetime.now(timezone.utc).date()
    day, d = None, None
    for back in range(1, 6):
        cand = today.fromordinal(today.toordinal() - back)
        try:
            d = get(f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/en.wikipedia/all-access/{cand.strftime('%Y/%m/%d')}")
            day = cand
            break
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    if day is None:
        return rows
    if any(str(r.get("date")) == day.strftime("%Y-%m-%d") for r in rows):
        return rows
    for a in (d.get("items") or [{}])[0].get("articles", []):
        title = a.get("article", "")
        if not title or title == "Main_Page":
            continue
        rid = f"{day.strftime('%Y-%m-%d')}:{title}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "wikimedia_pageviews", "title": title.replace("_", " "),
                     "views": int(a.get("views") or 0), "rank": int(a.get("rank") or 0),
                     "date": day.strftime("%Y-%m-%d"),
                     "url": "https://en.wikipedia.org/wiki/" + title})
    return rows

def cisa_kev():
    # one big file (1,825 rows), refresh at most once per 24h
    p = DATA / "cisa_kev.jsonl"
    if p.exists() and (datetime.now(timezone.utc).timestamp() - p.stat().st_mtime) < 86400:
        return list(load_ids(p)[1])
    seen, rows = load_ids(p)
    d = get("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json")
    for v in d.get("vulnerabilities", []):
        cid = v.get("cveID", "")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        rows.append({"id": cid, "source": "cisa_kev", "title": v.get("vulnerabilityName", ""),
                     "vendor": v.get("vendorProject", ""), "product": v.get("product", ""),
                     "date_added": v.get("dateAdded", ""), "ransomware": v.get("knownRansomwareCampaignUse", ""),
                     "url": f"https://nvd.nist.gov/vuln/detail/{cid}"})
    return rows

# NOTE batch 7 dead (tested, skipped not faked): Jikan anime (timeout x2), BGPView (timeout),
# REST Countries (v3 deprecated), JPL CAD (timeout), Lemmy (404), OpenAlex (shared free budget),
# Radio Browser (all mirrors 503 'no available server').

def _hid(text):
    return hashlib.sha256((text or "").encode()).hexdigest()[:16]

def _f(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return default

def treasury_debt():
    seen, rows = load_ids(DATA / "treasury_debt.jsonl")
    d = get("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/debt_to_penny?sort=-record_date&page%5Bsize%5D=5")
    for r in d.get("data", []):
        day = str(r.get("record_date", ""))
        if not day or day in seen:
            continue
        seen.add(day)
        rows.append({"id": day, "source": "treasury_fiscaldata", "title": f"US national debt {day}",
                     "debt_usd": _f(r.get("tot_pub_debt_out_amt")), "date": day,
                     "url": "https://fiscaldata.treasury.gov/datasets/debt-to-the-penny/"})
    return rows

def treasury_rates():
    seen, rows = load_ids(DATA / "treasury_rates.jsonl")
    d = get("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/avg_interest_rates?sort=-record_date&page%5Bsize%5D=20")
    for r in d.get("data", []):
        sec, day = str(r.get("security_desc", "")), str(r.get("record_date", ""))
        rid = f"{day}:{sec}"
        if not sec or not day or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "treasury_fiscaldata", "title": f"{sec} average rate {day}",
                     "security": sec, "rate_pct": _f(r.get("avg_interest_rate_amt")), "date": day,
                     "url": "https://fiscaldata.treasury.gov/datasets/average-interest-rates-treasury-securities/"})
    return rows

def federal_register():
    seen, rows = load_ids(DATA / "federal_register.jsonl")
    page = 1 + int(time.time() // 300) % 5
    d = get(f"https://www.federalregister.gov/api/v1/documents.json?per_page=20&order=newest&page={page}")
    for r in d.get("results", []):
        num = str(r.get("document_number", ""))
        if not num or num in seen:
            continue
        seen.add(num)
        rows.append({"id": num, "source": "federal_register", "title": strip(r.get("title", "")),
                     "doc_type": r.get("type", ""), "abstract": strip(r.get("abstract", ""))[:1000],
                     "date": r.get("publication_date", ""), "url": r.get("html_url", "")})
    return rows

def fda_recalls():
    seen, rows = load_ids(DATA / "fda_recalls.jsonl")
    d = get("https://api.fda.gov/food/enforcement.json?limit=20")
    for r in d.get("results", []):
        num = str(r.get("recall_number", "")) or _hid(str(r.get("product_description", "")))
        if not num or num in seen:
            continue
        seen.add(num)
        rows.append({"id": num, "source": "openfda", "title": strip(r.get("product_description", ""))[:200],
                     "firm": r.get("recalling_firm", ""), "reason": strip(r.get("reason_for_recall", ""))[:1000],
                     "date": r.get("report_date", ""),
                     "url": f"https://api.fda.gov/food/enforcement.json?search=recall_number:%22{num}%22"})
    return rows

def clinical_trials():
    seen, rows = load_ids(DATA / "clinical_trials.jsonl")
    d = get("https://clinicaltrials.gov/api/v2/studies?pageSize=20")
    for s in d.get("studies", []):
        p = s.get("protocolSection") or {}
        im = p.get("identificationModule") or {}
        nid = str(im.get("nctId", ""))
        if not nid or nid in seen:
            continue
        seen.add(nid)
        sm = p.get("statusModule") or {}
        cm = p.get("conditionsModule") or {}
        rows.append({"id": nid, "source": "clinicaltrials_gov", "title": strip(im.get("briefTitle", ""))[:300],
                     "status": (sm.get("overallStatus") or ""), "condition": ", ".join(cm.get("conditions") or [])[:300],
                     "start_date": (sm.get("startDateStruct") or {}).get("date", ""),
                     "url": f"https://clinicaltrials.gov/study/{nid}"})
    return rows

def uniprot_proteins():
    seen, rows = load_ids(DATA / "uniprot_proteins.jsonl")
    terms = ["insulin", "hemoglobin", "p53", "collagen", "dopamine receptor"]
    term = terms[datetime.now(timezone.utc).timetuple().tm_yday % len(terms)]
    q = urllib.parse.urlencode({"query": term, "format": "json", "size": 20,
                                "fields": "accession,protein_name,organism_name,length"})
    d = get(f"https://rest.uniprot.org/uniprotkb/search?{q}")
    for r in d.get("results", []):
        acc = str(r.get("primaryAccession", ""))
        if not acc or acc in seen:
            continue
        seen.add(acc)
        pd = r.get("proteinDescription") or {}
        name = ((pd.get("recommendedName") or {}).get("fullName") or {}).get("value") or acc
        rows.append({"id": acc, "source": "uniprot", "title": strip(name)[:300],
                     "organism": (r.get("organism") or {}).get("scientificName", ""),
                     "length": int((r.get("sequence") or {}).get("length") or 0),
                     "url": f"https://www.uniprot.org/uniprotkb/{acc}"})
    return rows

def pubchem_compounds():
    seen, rows = load_ids(DATA / "pubchem_compounds.jsonl")
    names = ["aspirin", "caffeine", "ibuprofen", "glucose", "ethanol", "penicillin", "nicotine", "morphine"]
    for name in names:
        try:
            d = get(f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{urllib.parse.quote(name)}"
                    "/property/MolecularFormula,MolecularWeight,Title/JSON")
        except Exception as ex:
            print(f"pubchem {name} failed: {ex}"); continue
        for r in (d.get("PropertyTable") or {}).get("Properties", []):
            cid = str(r.get("CID", ""))
            if not cid or cid in seen:
                continue
            seen.add(cid)
            rows.append({"id": cid, "source": "pubchem", "title": strip(r.get("Title") or f"CID {cid}")[:200],
                         "formula": r.get("MolecularFormula", ""), "molecular_weight": _f(r.get("MolecularWeight")),
                         "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}"})
    return rows

def pubmed_papers():
    seen, rows = load_ids(DATA / "pubmed_papers.jsonl")
    terms = ["cancer", "diabetes", "alzheimer", "malaria", "influenza"]
    term = terms[datetime.now(timezone.utc).timetuple().tm_yday % len(terms)]
    e = get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?" + urllib.parse.urlencode(
        {"db": "pubmed", "term": term, "retmode": "json", "retmax": 10, "sort": "date"}))
    ids = (e.get("esearchresult") or {}).get("idlist") or []
    if not ids:
        return rows
    s = get("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&retmode=json&id=" + ",".join(ids))
    res = s.get("result") or {}
    for uid in res.get("uids", []):
        r = res.get(uid) or {}
        if uid in seen:
            continue
        seen.add(uid)
        authors = ", ".join(a.get("name", "") for a in (r.get("authors") or [])[:3])
        rows.append({"id": uid, "source": "pubmed", "title": strip(r.get("title", ""))[:300],
                     "journal": r.get("fulljournalname") or r.get("source", ""),
                     "pub_date": r.get("pubdate", ""), "authors": authors,
                     "url": f"https://pubmed.ncbi.nlm.nih.gov/{uid}/"})
    return rows

def poetry():
    seen, rows = load_ids(DATA / "poetry.jsonl")
    d = get("https://poetrydb.org/random/3")
    for p in d if isinstance(d, list) else []:
        title, author = p.get("title", ""), p.get("author", "")
        rid = _hid(title + "|" + author)
        if not title or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "poetrydb", "title": title, "author": author,
                     "lines": "\n".join(p.get("lines") or [])[:4000],
                     "url": "https://poetrydb.org/author/" + urllib.parse.quote(author)})
    return rows

def jokes():
    seen, rows = load_ids(DATA / "jokes.jsonl")
    d = get("https://v2.jokeapi.dev/joke/Any?type=single&amount=3")
    for j in d.get("jokes", []):
        jid = str(j.get("id", ""))
        if not jid or jid in seen:
            continue
        seen.add(jid)
        rows.append({"id": jid, "source": "jokeapi", "title": (j.get("joke") or "")[:80],
                     "category": j.get("category", ""), "joke": j.get("joke", ""),
                     "url": "https://jokeapi.dev/"})
    return rows

def trivia():
    seen, rows = load_ids(DATA / "trivia.jsonl")
    d = get("https://opentdb.com/api.php?amount=5&type=multiple")
    for q in d.get("results", []):
        text = html.unescape(q.get("question", ""))
        rid = _hid(text)
        if not text or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "opentdb", "title": text[:200],
                     "category": html.unescape(q.get("category", "")), "difficulty": q.get("difficulty", ""),
                     "correct_answer": html.unescape(q.get("correct_answer", "")),
                     "url": "https://opentdb.com/"})
    return rows

def mtg_cards():
    seen, rows = load_ids(DATA / "mtg_cards.jsonl")
    for _ in range(3):
        try:
            req = urllib.request.Request("https://api.scryfall.com/cards/random",
                                         headers={"User-Agent": "data-pipeline/1.0 (github-actions)",
                                                  "Accept": "application/json"})
            c = json.loads(urllib.request.urlopen(req, timeout=30).read())
        except Exception as ex:
            print(f"scryfall failed: {ex}"); continue
        cid = str(c.get("id", ""))
        if not cid or cid in seen:
            continue
        seen.add(cid)
        rows.append({"id": cid, "source": "scryfall", "title": c.get("name", ""),
                     "set_name": c.get("set_name", ""), "rarity": c.get("rarity", ""),
                     "mana_cost": c.get("mana_cost", ""), "price_usd": _f((c.get("prices") or {}).get("usd")),
                     "url": c.get("scryfall_uri", "")})
    return rows

def game_deals():
    seen, rows = load_ids(DATA / "game_deals.jsonl")
    d = get("https://www.cheapshark.com/api/1.0/deals?pageSize=20&onSale=1")
    for g in d if isinstance(d, list) else []:
        did = str(g.get("dealID", ""))
        if not did or did in seen:
            continue
        seen.add(did)
        rows.append({"id": did, "source": "cheapshark", "title": g.get("title", ""),
                     "store_id": str(g.get("storeID", "")), "sale_price": _f(g.get("salePrice")),
                     "normal_price": _f(g.get("normalPrice")), "savings": _f(g.get("savings")),
                     "url": f"https://www.cheapshark.com/redirect?dealID={did}"})
    return rows

def satellites():
    seen, rows = load_ids(DATA / "satellites.jsonl")
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    d = get("https://celestrak.org/NORAD/elements/gp.php?GROUP=stations&FORMAT=json")
    for s in d if isinstance(d, list) else []:
        norad = str(s.get("NORAD_CAT_ID", ""))
        rid = f"{norad}:{today}"
        if not norad or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "celestrak", "title": s.get("OBJECT_NAME", ""),
                     "norad_id": int(norad), "epoch": s.get("EPOCH", ""),
                     "mean_motion": _f(s.get("MEAN_MOTION")), "inclination": _f(s.get("INCLINATION")),
                     "url": f"https://celestrak.org/satcat/records.php?CATNR={norad}"})
    return rows

def _nws(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "data-pipeline/1.0 (github-actions)", "Accept": "application/geo+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def weather_alerts():
    seen, rows = load_ids(DATA / "weather_alerts.jsonl")
    for area in ["CA", "TX", "NY", "FL"]:
        try:
            d = _nws(f"https://api.weather.gov/alerts/active?area={area}")
        except Exception as ex:
            print(f"alerts {area} failed: {ex}"); continue
        for f in (d.get("features") or [])[:25]:
            p = f.get("properties") or {}
            aid = str(p.get("id", ""))
            if not aid or aid in seen:
                continue
            seen.add(aid)
            rows.append({"id": aid, "source": "nws", "title": p.get("event", ""),
                         "area": strip(p.get("areaDesc", ""))[:300], "severity": p.get("severity", ""),
                         "onset": p.get("onset", "") or "", "expires": p.get("expires", "") or "",
                         "url": p.get("@id") or "https://www.weather.gov/alerts"})
    return rows

def carbon_intensity():
    seen, rows = load_ids(DATA / "carbon_intensity.jsonl")
    d = get("https://api.carbonintensity.org.uk/intensity")
    for r in d.get("data", []):
        t = r.get("from", "")
        if not t or t in seen:
            continue
        seen.add(t)
        inten = r.get("intensity") or {}
        rows.append({"id": t, "source": "uk_carbon_intensity", "title": f"UK grid {t}",
                     "intensity": _f(inten.get("actual") if inten.get("actual") is not None else inten.get("forecast")),
                     "index": inten.get("index", ""), "time_utc": t,
                     "url": "https://carbonintensity.org.uk/"})
    return rows

def bluesky():
    seen, rows = load_ids(DATA / "bluesky.jsonl")
    d = get("https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor=bsky.app&limit=20")
    for f in d.get("feed", []):
        post = f.get("post") or {}
        uri = str(post.get("uri", ""))
        if not uri or uri in seen:
            continue
        seen.add(uri)
        rec, author = post.get("record") or {}, post.get("author") or {}
        handle = author.get("handle", "")
        rkey = uri.rsplit("/", 1)[-1]
        rows.append({"id": uri, "source": "bluesky", "title": strip(rec.get("text", ""))[:120],
                     "author": handle, "text": strip(rec.get("text", ""))[:2000],
                     "time_utc": post.get("indexedAt", ""),
                     "url": f"https://bsky.app/profile/{handle}/post/{rkey}"})
    return rows

def wiki_otd():
    p = DATA / "wiki_otd.jsonl"
    if p.exists() and (datetime.now(timezone.utc).timestamp() - p.stat().st_mtime) < 86400:
        return list(load_ids(p)[1])
    seen, rows = load_ids(p)
    day = datetime.now(timezone.utc)
    d = get(f"https://api.wikimedia.org/feed/v1/wikipedia/en/onthisday/selected/{day.month}/{day.day}")
    for e in d.get("selected", []):
        text = strip(e.get("text", ""))
        rid = _hid(text + str(e.get("year", "")))
        if not text or rid in seen:
            continue
        seen.add(rid)
        page = (e.get("pages") or [{}])[0]
        title = page.get("title", "") or text[:80]
        rows.append({"id": rid, "source": "wikimedia_otd", "title": title,
                     "text": text[:2000], "year": str(e.get("year", "")),
                     "url": "https://en.wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_"))})
    return rows

def npm_packages():
    seen, rows = load_ids(DATA / "npm_packages.jsonl")
    terms = ["ai", "react", "cli", "typescript", "database"]
    term = terms[datetime.now(timezone.utc).timetuple().tm_yday % len(terms)]
    d = get("https://registry.npmjs.org/-/v1/search?" + urllib.parse.urlencode({"text": term, "size": 20}))
    for o in d.get("objects", []):
        pkg = o.get("package") or {}
        name, ver = pkg.get("name", ""), pkg.get("version", "")
        rid = f"{name}@{ver}"
        if not name or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "npm", "title": name, "version": ver,
                     "description": (pkg.get("description") or "")[:500],
                     "url": (pkg.get("links") or {}).get("npm", "")})
    return rows

def pypi_packages():
    p = DATA / "pypi_packages.jsonl"
    if p.exists() and (datetime.now(timezone.utc).timestamp() - p.stat().st_mtime) < 86400:
        return list(load_ids(p)[1])
    seen, rows = load_ids(p)
    root = ET.fromstring(get("https://pypi.org/rss/updates.xml", binary=True))
    for it in root.iter("item"):
        link = it.findtext("link") or ""
        rid = _hid(link)
        if not link or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "pypi", "title": it.findtext("title") or "",
                     "published": it.findtext("pubDate") or "", "url": link})
    return rows

def crates_packages():
    seen, rows = load_ids(DATA / "crates_packages.jsonl")
    page = 1 + int(time.time() // 300) % 10
    d = get(f"https://crates.io/api/v1/crates?page={page}&per_page=20&sort=downloads")
    for c in d.get("crates", []):
        name = c.get("id", "")
        rid = f"{name}@{c.get('max_version', '')}"
        if not name or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "crates_io", "title": c.get("name", name),
                     "downloads": int(c.get("downloads") or 0),
                     "description": (c.get("description") or "")[:500],
                     "url": f"https://crates.io/crates/{name}"})
    return rows

def docker_images():
    seen, rows = load_ids(DATA / "docker_images.jsonl")
    d = get("https://hub.docker.com/v2/repositories/library/?page_size=20&ordering=last_updated")
    for r in d.get("results", []):
        name = r.get("name", "")
        rid = f"{r.get('namespace', 'library')}/{name}"
        if not name or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "docker_hub", "title": name,
                     "pull_count": int(r.get("pull_count") or 0), "star_count": int(r.get("star_count") or 0),
                     "description": (r.get("description") or "")[:500],
                     "url": f"https://hub.docker.com/r/{rid}"})
    return rows

def _doh(name, typ):
    req = urllib.request.Request(f"https://cloudflare-dns.com/dns-query?name={name}&type={typ}",
                                 headers={"Accept": "application/dns-json",
                                          "User-Agent": "data-pipeline/1.0 (github-actions)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())

def dns_records():
    seen, rows = load_ids(DATA / "dns_records.jsonl")
    names = ["example.com", "github.com", "wikipedia.org", "cloudflare.com"]
    kinds = {1: "A", 15: "MX", 28: "AAAA"}
    for dom in names:
        for typ in ["A", "MX"]:
            try:
                d = _doh(dom, typ)
            except Exception as ex:
                print(f"dns {dom}/{typ} failed: {ex}"); continue
            for a in d.get("Answer") or []:
                data = str(a.get("data", ""))
                rid = _hid(f"{dom}:{typ}:{data}")
                if not data or rid in seen:
                    continue
                seen.add(rid)
                rows.append({"id": rid, "source": "cloudflare_doh", "title": dom,
                             "record_type": kinds.get(a.get("type"), str(a.get("type", ""))),
                             "data": data[:300], "ttl": int(a.get("TTL") or 0),
                             "url": f"https://dns.google/query?name={dom}&type={typ}"})
    return rows

def translations():
    seen, rows = load_ids(DATA / "translations.jsonl")
    phrases = ["hello world", "good morning", "thank you"]
    for pair in ["en|es", "en|fr", "en|de"]:
        for q in phrases:
            try:
                d = get("https://api.mymemory.translated.net/get?" + urllib.parse.urlencode({"q": q, "langpair": pair}))
            except Exception as ex:
                print(f"translate {pair} failed: {ex}"); continue
            out = strip((d.get("responseData") or {}).get("translatedText", ""))
            rid = _hid(q + "|" + pair)
            if not out or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "mymemory", "title": f"{q} -> {out}"[:120],
                         "query": q, "translation": out, "langpair": pair,
                         "url": "https://mymemory.translated.net/"})
    return rows

def picsum_photos():
    seen, rows = load_ids(DATA / "picsum_photos.jsonl")
    d = get("https://picsum.photos/v2/list?page=1&limit=5")
    for p in d if isinstance(d, list) else []:
        pid = str(p.get("id", ""))
        if not pid or pid in seen:
            continue
        seen.add(pid)
        rows.append({"id": pid, "source": "picsum", "title": f"Photo by {p.get('author', '?')}",
                     "author": p.get("author", ""), "width": int(p.get("width") or 0),
                     "height": int(p.get("height") or 0), "url": p.get("download_url", "")})
    return rows

def hf_models():
    seen, rows = load_ids(DATA / "hf_models.jsonl")
    d = get("https://huggingface.co/api/models?limit=20&sort=lastModified&direction=-1")
    for m in d if isinstance(d, list) else []:
        mid = m.get("id", "")
        if not mid or mid in seen:
            continue
        seen.add(mid)
        rows.append({"id": mid, "source": "huggingface", "title": mid,
                     "likes": int(m.get("likes") or 0), "downloads": int(m.get("downloads") or 0),
                     "task": m.get("pipeline_tag") or "",
                     "url": f"https://huggingface.co/{mid}"})
    return rows

def fema_disasters():
    seen, rows = load_ids(DATA / "fema_disasters.jsonl")
    d = get("https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries?%24top=20&%24orderby=declarationDate%20desc")
    for r in d.get("DisasterDeclarationsSummaries", []):
        dn = str(r.get("disasterNumber", ""))
        rid = _hid(f"{dn}:{r.get('designatedArea','')}:{r.get('declarationDate','')}")
        if not dn or rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "fema", "title": r.get("declarationTitle", ""),
                     "state": r.get("state", ""), "incident_type": r.get("incidentType", ""),
                     "date": (r.get("declarationDate") or "")[:10],
                     "url": f"https://www.fema.gov/disaster/{dn}"})
    return rows

def buoy_readings():
    seen, rows = load_ids(DATA / "buoy_readings.jsonl")
    stations = {"42002": "Gulf of Mexico", "44013": "Boston Harbor"}
    for st, label in stations.items():
        try:
            txt = get_html(f"https://www.ndbc.noaa.gov/data/realtime2/{st}.txt")
        except Exception as ex:
            print(f"buoy {st} failed: {ex}"); continue
        vals = [l.split() for l in txt.splitlines() if l.strip() and not l.startswith("#")]
        if not vals:
            continue
        v = vals[0]
        if len(v) < 19:
            continue
        rid = f"{st}:{v[0]}{v[1]}{v[2]}{v[3]}{v[4]}"
        if rid in seen:
            continue
        seen.add(rid)
        rows.append({"id": rid, "source": "ndbc", "title": label,
                     "wave_height_m": _f(v[8]), "water_temp_c": _f(v[14]),
                     "wind_speed_mps": _f(v[6]), "pressure_hpa": _f(v[12]),
                     "time_utc": f"{v[0]}-{v[1]}-{v[2]}T{v[3]}:{v[4]}Z",
                     "url": f"https://www.ndbc.noaa.gov/station_page.php?station={st}"})
    return rows

# ---- batch 8: comment streams (no key, live-tested 2026-12-11) ----
# X/Twitter, Instagram, TikTok, Facebook and YouTube comments need a registered or paid
# API key. Reddit .json returns 403 to this host. Not added, not faked.

def _bsky_walk(nodes, out):
    for n in nodes or []:
        p = n.get("post") or {}
        if p:
            out.append(p)
        _bsky_walk(n.get("replies"), out)
    return out

def bsky_replies():
    seen, rows = load_ids(DATA / "bsky_replies.jsonl")
    feed = "at://did:plc:z72i7hdynmk6r22z27h6tvur/app.bsky.feed.generator/whats-hot"
    d = get("https://public.api.bsky.app/xrpc/app.bsky.feed.getFeed?" + urllib.parse.urlencode({"feed": feed, "limit": 10}))
    for f in d.get("feed", [])[:3]:
        parent = f.get("post") or {}
        ptxt = strip((parent.get("record") or {}).get("text", ""))[:100]
        t = get("https://public.api.bsky.app/xrpc/app.bsky.feed.getPostThread?" + urllib.parse.urlencode(
            {"uri": parent.get("uri", ""), "depth": 2, "parentHeight": 0}))
        for p in _bsky_walk([t.get("thread") or {}], []):
            uri = str(p.get("uri", ""))
            if not uri or uri in seen:
                continue
            seen.add(uri)
            author = (p.get("author") or {}).get("handle", "")
            rows.append({"id": uri, "source": "bluesky", "title": ptxt, "author": author,
                         "text": strip((p.get("record") or {}).get("text", ""))[:2000],
                         "parent": parent.get("uri", ""), "time_utc": p.get("indexedAt", ""),
                         "url": f"https://bsky.app/profile/{author}/post/{uri.rsplit('/', 1)[-1]}"})
    return rows

def mastodon_replies():
    seen, rows = load_ids(DATA / "mastodon_replies.jsonl")
    statuses = []
    for url in ("https://fosstodon.org/api/v1/timelines/public?limit=40",
                "https://fosstodon.org/api/v1/timelines/tag/linux?limit=40"):
        for s in get(url):
            if (s.get("replies_count") or 0) > 0 and all(s.get("id") != x.get("id") for x in statuses):
                statuses.append(s)
    for s in statuses[:4]:
        ctx = get(f"https://fosstodon.org/api/v1/statuses/{s['id']}/context")
        ptxt = strip_html(s.get("content", ""))[:100]
        for r in ctx.get("descendants") or []:
            rid = str(r.get("id", ""))
            if not rid or rid in seen:
                continue
            seen.add(rid)
            rows.append({"id": rid, "source": "mastodon", "title": ptxt,
                         "author": (r.get("account") or {}).get("acct", ""),
                         "text": strip_html(r.get("content", ""))[:2000], "parent": str(s["id"]),
                         "time_utc": r.get("created_at", ""), "url": r.get("url", "") or r.get("uri", "")})
    return rows

def lemmy_comments():
    seen, rows = load_ids(DATA / "lemmy_comments.jsonl")
    d = get("https://lemmy.world/api/v3/comment/list?limit=50&sort=New&type_=All")
    for it in d.get("comments", []):
        c = it.get("comment") or {}
        cid = str(c.get("id", ""))
        if not cid or cid in seen:
            continue
        seen.add(cid)
        rows.append({"id": cid, "source": "lemmy", "title": strip((it.get("post") or {}).get("name", ""))[:200],
                     "author": (it.get("creator") or {}).get("name", ""),
                     "text": strip(c.get("content", ""))[:2000],
                     "community": (it.get("community") or {}).get("name", ""),
                     "time_utc": c.get("published", ""),
                     "url": c.get("ap_id", "") or f"https://lemmy.world/comment/{cid}"})
    return rows

def lobsters_comments():
    seen, rows = load_ids(DATA / "lobsters_comments.jsonl")
    for st in get("https://lobste.rs/hottest.json")[:5]:
        d = get(f"https://lobste.rs/s/{st.get('short_id', '')}.json")
        for c in d.get("comments", []):
            cid = str(c.get("short_id", ""))
            if not cid or cid in seen:
                continue
            seen.add(cid)
            rows.append({"id": cid, "source": "lobsters", "title": strip(d.get("title", ""))[:200],
                         "author": c.get("commenting_user", ""), "text": strip(c.get("comment_plain", ""))[:2000],
                         "story_id": str(d.get("short_id", "")), "score": int(c.get("score") or 0),
                         "time_utc": c.get("created_at", ""), "url": c.get("short_id_url", "")})
    return rows

def stack_comments():
    seen, rows = load_ids(DATA / "stack_comments.jsonl")
    page = 1 + int(time.time() // 300) % 5
    d = get(f"https://api.stackexchange.com/2.3/comments?site=stackoverflow&pagesize=50&page={page}&order=desc&sort=creation&filter=withbody")
    for c in d.get("items", []):
        cid = str(c.get("comment_id", ""))
        if not cid or cid in seen:
            continue
        seen.add(cid)
        rows.append({"id": cid, "source": "stackexchange", "title": strip(c.get("body", ""))[:120],
                     "author": (c.get("owner") or {}).get("display_name", ""),
                     "text": strip_html(c.get("body", ""))[:2000],
                     "post_id": int(c.get("post_id") or 0), "score": int(c.get("score") or 0),
                     "time_utc": datetime.fromtimestamp(int(c.get("creation_date") or 0), timezone.utc).isoformat(),
                     "url": c.get("link", "") or f"https://stackoverflow.com/questions/{c.get('post_id')}"})
    return rows

def github_comments():
    seen, rows = load_ids(DATA / "github_comments.jsonl")
    for repo in ("facebook/react", "python/cpython"):
        for c in get(f"https://api.github.com/repos/{repo}/issues/comments?sort=created&direction=desc&per_page=20"):
            cid = str(c.get("id", ""))
            if not cid or cid in seen:
                continue
            seen.add(cid)
            rows.append({"id": cid, "source": "github", "title": strip(c.get("body", ""))[:120],
                         "author": (c.get("user") or {}).get("login", ""),
                         "text": strip(c.get("body", ""))[:2000], "repo": repo,
                         "time_utc": c.get("created_at", ""), "url": c.get("html_url", "")})
    return rows

def devto_comments():
    seen, rows = load_ids(DATA / "devto_comments.jsonl")
    for a in get("https://dev.to/api/articles?per_page=5"):
        aid = str(a.get("id", ""))
        for c in get(f"https://dev.to/api/comments?a_id={aid}"):
            cid = str(c.get("id_code", ""))
            if not cid or cid in seen:
                continue
            seen.add(cid)
            u = c.get("user") or {}
            rows.append({"id": cid, "source": "devto", "title": strip_html(c.get("body_html", ""))[:120],
                         "author": u.get("name", ""), "text": strip_html(c.get("body_html", ""))[:2000],
                         "article_id": aid, "time_utc": c.get("created_at", ""),
                         "url": (a.get("url", "") or "") + "#comments"})
    return rows

# ---- refresh clocks: each file fires on its own schedule, not all every 5 min ----
REFRESH = {
    "cisa_kev.jsonl": 1800, "wiki_otd.jsonl": 1800, "pypi_packages.jsonl": 1800,
    "pokemon.jsonl": 1800, "dog_breeds.jsonl": 1800, "cat_tags.jsonl": 1800,
    "coffees.jsonl": 1800, "beers.jsonl": 1800, "gbif_species.jsonl": 1800,
    "rickmorty_chars.jsonl": 1800, "ghibli_films.jsonl": 1800, "exoplanets.jsonl": 1800,
    "nobel_prizes.jsonl": 1800, "nobel_laureates.jsonl": 1800, "sec_tickers.jsonl": 1800,
    "holidays.jsonl": 1800, "movie_scripts.jsonl": 1800, "nasa_images.jsonl": 1800,
    "pubchem_compounds.jsonl": 1800, "satellites.jsonl": 1800, "treasury_rates.jsonl": 1800,
    "wiki_day.jsonl": 1800, "uniprot_proteins.jsonl": 1800,
    "words.jsonl": 300, "quotes.jsonl": 300, "world_stats.jsonl": 300, "books.jsonl": 300,
    "music.jsonl": 300, "money_rates.jsonl": 300, "places.jsonl": 300,
    "crates_packages.jsonl": 300, "hf_models.jsonl": 300, "game_deals.jsonl": 300,
    "github_repos.jsonl": 300, "federal_register.jsonl": 300, "clinical_trials.jsonl": 300,
    "fda_recalls.jsonl": 300, "fema_disasters.jsonl": 300, "bluesky.jsonl": 300,
    "translations.jsonl": 300, "treasury_debt.jsonl": 300, "city_pop.jsonl": 300,
    "inat_obs.jsonl": 300, "picsum_photos.jsonl": 300, "youtube.jsonl": 300,
    "asteroids.jsonl": 300, "sports_scores.jsonl": 300, "stock_prices.jsonl": 300,
    "tv_episodes.jsonl": 300, "stock_news.jsonl": 300, "air_quality.jsonl": 300,
}
STATE = ROOT.parent / "data-agent" / "refresh.json"

JOBS = []

def safe(name, fn):
    """Queue a fetch; run_jobs() fires them in parallel and writes serially."""
    JOBS.append((name, fn))

def run_jobs():
    try:
        state = json.loads(STATE.read_text())
    except Exception:
        state = {}
    now = time.time()
    due = []
    for name, fn in JOBS:
        prev = state.get(name)
        last = float(prev.get("t", 0)) if isinstance(prev, dict) else float(prev or 0)
        base = REFRESH.get(name, 300)
        # jitter: each file waits base..2*base, keyed by its name, so they never all fire together
        wait = base + int(hashlib.sha256(name.encode()).hexdigest()[:4], 16) % base
        if now - last >= wait:
            due.append((name, fn))
    results = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {}
        for name, fn in due:
            futs[ex.submit(fn)] = name
            time.sleep(0.35)  # stagger: stop many requests hitting one host at once
        for fut in as_completed(futs):
            name = futs[fut]
            try:
                results[name] = fut.result()
            except Exception as e:
                print(f"{name} failed: {e} (keeping old file if any)")
                results[name] = e
    for name, fn in due:
        r = results.get(name)
        if isinstance(r, Exception):
            state[name] = {"t": time.time(), "n": 0, "ok": False}
            continue
        try:
            new = write(name, r or [])
            state[name] = {"t": time.time(), "n": new, "ok": True}
        except Exception as e:
            print(f"{name} write failed: {e}")
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state))
    except Exception:
        pass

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
    safe("snow_soil.jsonl", snow_soil)
    safe("sea_temp.jsonl", sea_temp)
    safe("hist_weather.jsonl", hist_weather)
    safe("metar.jsonl", metar)
    safe("tides.jsonl", tides)
    safe("aurora.jsonl", aurora)
    safe("solar_wind.jsonl", solar_wind)
    safe("nasa_images.jsonl", nasa_images)
    safe("exoplanets.jsonl", exoplanets)
    safe("moon_phase.jsonl", moon_phase)
    safe("commodities.jsonl", commodities)
    safe("pokemon.jsonl", pokeapi)
    safe("dog_breeds.jsonl", dog_breeds)
    safe("cat_tags.jsonl", cat_tags)
    safe("coffees.jsonl", coffees)
    safe("beers.jsonl", beers)
    safe("aic_art.jsonl", aic_art)
    safe("deezer_chart.jsonl", deezer_chart)
    safe("lichess_puzzle.jsonl", lichess_puzzle)
    safe("rickmorty_chars.jsonl", rickmorty)
    safe("ghibli_films.jsonl", ghibli)
    safe("wiki_day.jsonl", wiki_day)
    safe("sec_tickers.jsonl", sec_tickers)
    safe("uk_postcodes.jsonl", uk_postcodes)
    safe("inat_obs.jsonl", inat_obs)
    safe("gbif_species.jsonl", gbif_species)
    safe("ol_authors.jsonl", ol_authors)
    safe("city_pop.jsonl", city_pop)
    for topic, url in TOPIC_FEEDS.items():
        safe(f"{topic}.jsonl", lambda t=topic, u=url: news_file(t, u))
    safe("wiki_recent.jsonl", wiki_recent)
    safe("mastodon.jsonl", mastodon_live)
    safe("planes.jsonl", opensky_planes)
    safe("cves.jsonl", nvd_cves)
    safe("lobsters.jsonl", lobsters)
    safe("devto.jsonl", devto)
    safe("stackoverflow.jsonl", stack_questions)
    safe("bitcoin_blocks.jsonl", mempool_blocks)
    safe("wiki_pageviews.jsonl", wiki_pageviews)
    safe("cisa_kev.jsonl", cisa_kev)
    safe("treasury_debt.jsonl", treasury_debt)
    safe("treasury_rates.jsonl", treasury_rates)
    safe("federal_register.jsonl", federal_register)
    safe("fda_recalls.jsonl", fda_recalls)
    safe("clinical_trials.jsonl", clinical_trials)
    safe("uniprot_proteins.jsonl", uniprot_proteins)
    safe("pubchem_compounds.jsonl", pubchem_compounds)
    safe("pubmed_papers.jsonl", pubmed_papers)
    safe("poetry.jsonl", poetry)
    safe("jokes.jsonl", jokes)
    safe("trivia.jsonl", trivia)
    safe("mtg_cards.jsonl", mtg_cards)
    safe("game_deals.jsonl", game_deals)
    safe("satellites.jsonl", satellites)
    safe("weather_alerts.jsonl", weather_alerts)
    safe("carbon_intensity.jsonl", carbon_intensity)
    safe("bluesky.jsonl", bluesky)
    safe("wiki_otd.jsonl", wiki_otd)
    safe("npm_packages.jsonl", npm_packages)
    safe("pypi_packages.jsonl", pypi_packages)
    safe("crates_packages.jsonl", crates_packages)
    safe("docker_images.jsonl", docker_images)
    safe("dns_records.jsonl", dns_records)
    safe("translations.jsonl", translations)
    safe("picsum_photos.jsonl", picsum_photos)
    safe("hf_models.jsonl", hf_models)
    safe("fema_disasters.jsonl", fema_disasters)
    safe("buoy_readings.jsonl", buoy_readings)
    safe("bsky_replies.jsonl", bsky_replies)
    safe("mastodon_replies.jsonl", mastodon_replies)
    safe("lemmy_comments.jsonl", lemmy_comments)
    safe("lobsters_comments.jsonl", lobsters_comments)
    safe("stack_comments.jsonl", stack_comments)
    safe("github_comments.jsonl", github_comments)
    safe("devto_comments.jsonl", devto_comments)
    run_jobs()
    write_tick()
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
              "asteroids.jsonl", "steam_games.jsonl",
              "snow_soil.jsonl", "sea_temp.jsonl", "hist_weather.jsonl", "metar.jsonl", "tides.jsonl",
              "aurora.jsonl", "solar_wind.jsonl", "nasa_images.jsonl", "exoplanets.jsonl", "moon_phase.jsonl",
              "commodities.jsonl", "pokemon.jsonl", "dog_breeds.jsonl", "cat_tags.jsonl", "coffees.jsonl",
              "beers.jsonl", "aic_art.jsonl", "deezer_chart.jsonl",
              "lichess_puzzle.jsonl", "rickmorty_chars.jsonl", "ghibli_films.jsonl", "wiki_day.jsonl",
              "sec_tickers.jsonl", "uk_postcodes.jsonl", "inat_obs.jsonl", "gbif_species.jsonl",
              "ol_authors.jsonl", "city_pop.jsonl", "news_tech.jsonl", "news_world.jsonl",
              "news_science.jsonl", "news_money.jsonl", "news_health.jsonl", "news_ent.jsonl",
              "wiki_recent.jsonl",
              "mastodon.jsonl", "planes.jsonl", "cves.jsonl", "lobsters.jsonl", "devto.jsonl",
              "stackoverflow.jsonl", "bitcoin_blocks.jsonl", "wiki_pageviews.jsonl", "cisa_kev.jsonl",
              "bsky_replies.jsonl", "mastodon_replies.jsonl", "lemmy_comments.jsonl", "lobsters_comments.jsonl",
              "stack_comments.jsonl", "github_comments.jsonl", "devto_comments.jsonl"]:
        assert (DATA / f).stat().st_size > 0, f"empty: {f}"

if __name__ == "__main__":
    main()
