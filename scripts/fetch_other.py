#!/usr/bin/env python3
"""Public no-signup sources. Stdlib only, except YouTube captions (yt-dlp).
Env caps: FETCH_LIMIT (default 50), YT_CAPTION_VIDEOS (default 3 per run)."""
import hashlib, json, os, re, urllib.request, urllib.parse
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
    for f in ["wikipedia.jsonl", "open_library.jsonl", "internet_archive.jsonl", "rss.jsonl",
              "arxiv.jsonl", "usgs_earthquakes.jsonl", "open_meteo.jsonl", "world_stats.jsonl",
              "books.jsonl", "music.jsonl", "money_rates.jsonl", "space.jsonl",
              "youtube.jsonl", "youtube_captions.jsonl"]:
        assert (ROOT / f).stat().st_size > 0, f"empty: {f}"

if __name__ == "__main__":
    main()
