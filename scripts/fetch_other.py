#!/usr/bin/env python3
"""Public no-signup sources: Wikipedia, Open Library, Internet Archive, RSS.
Stdlib only. Env cap: FETCH_LIMIT (default 50 per source)."""
import hashlib, json, os, re, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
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

def main():
    write("wikipedia.jsonl", wiki())
    write("open_library.jsonl", openlibrary())
    write("internet_archive.jsonl", archive())
    rows = rss()
    (ROOT / "rss.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"rss.jsonl: {len(rows)}")
    for f in ["wikipedia.jsonl", "open_library.jsonl", "internet_archive.jsonl", "rss.jsonl"]:
        assert (ROOT / f).stat().st_size > 0, f"empty: {f}"

if __name__ == "__main__":
    main()
