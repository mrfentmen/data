#!/usr/bin/env python3
"""Public no-signup sources: Wikipedia, Open Library, Internet Archive, RSS.
Stdlib only. Env cap: FETCH_LIMIT (default 50 per source)."""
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

def main():
    write("wikipedia.jsonl", wiki())
    write("open_library.jsonl", openlibrary())
    write("internet_archive.jsonl", archive())
    write("rss.jsonl", rss())
    write("arxiv.jsonl", arxiv())
    write("usgs_earthquakes.jsonl", usgs())
    write("open_meteo.jsonl", open_meteo())
    for f in ["wikipedia.jsonl", "open_library.jsonl", "internet_archive.jsonl", "rss.jsonl",
              "arxiv.jsonl", "usgs_earthquakes.jsonl", "open_meteo.jsonl"]:
        assert (ROOT / f).stat().st_size > 0, f"empty: {f}"

if __name__ == "__main__":
    main()
