#!/usr/bin/env python3
"""Fetch public Hacker News stories + comments. No key, no signup.
Merges new comments into hacker_news_comments.jsonl. Stdlib only.
Env overrides: HN_MAX_COMMENTS, HN_COMMENT_STORIES"""
import hashlib, html, json, os, re, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "datasets"
N_STORIES = 100
N_COMMENT_STORIES = int(os.environ.get("HN_COMMENT_STORIES", "200"))
MAX_NEW = int(os.environ.get("HN_MAX_COMMENTS", "3000"))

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

def get(url, tries=3):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "data-pipeline/1.0 (github-actions)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except Exception as e:
            last = e
    raise last

def ahash(name):
    return hashlib.sha256(name.encode()).hexdigest()[:12] if name else ""

def strip_html(t):
    t = re.sub(r'<a href="[^"]*"[^>]*>(.*?)</a>', r'\1', t or "")
    t = re.sub(r'<[^>]+>', '', t)
    return html.unescape(t).strip()

def load(path):
    ids, rows = set(), []
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                r = json.loads(line); ids.add(r["id"]); rows.append(r)
    return ids, rows

def write(path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))

def main():
    top = get("https://hacker-news.firebaseio.com/v0/topstories.json")
    cache = {}
    def fetch_one(i):
        try:
            return get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json")
        except Exception as e:
            print(f"HN item {i} failed (skipping): {e}"); return {}
    def fetch_many(ids):
        todo = [i for i in ids if i not in cache]
        if todo:
            with ThreadPoolExecutor(16) as ex:
                for i, v in zip(todo, ex.map(fetch_one, todo)):
                    cache[i] = v or {}

    scan = top[:N_COMMENT_STORIES]   # was max(...)=100 stories, ignored the env cap
    fetch_many(scan)
    stories = []
    for i in top[:N_STORIES]:
        s = cache.get(i, {})
        if s.get("title"):
            stories.append({
                "id": str(i), "source": "hacker_news", "title": s["title"].strip(),
                "text": strip_html(s.get("text")),
                "url": s.get("url") or f"https://news.ycombinator.com/item?id={i}",
                "author_hash": ahash(s.get("by", "")), "score": s.get("score", 0),
                "created_utc": s.get("time", 0), "descendants": s.get("descendants", 0),
            })
    DATA.mkdir(parents=True, exist_ok=True)
    old_story_ids, _ = load(DATA / "hacker_news.jsonl")
    tick_rows = [{**s, "file": "hacker_news.jsonl"} for s in stories if s["id"] not in old_story_ids]
    write(DATA / "hacker_news.jsonl", stories)
    print(f"stories: {len(stories)}")

    path = DATA / "hacker_news_comments.jsonl"
    seen, rows = load(path)
    new = 0
    # BFS per story, parallel per level
    for sid in scan:
        if new >= MAX_NEW: break
        level = list(cache.get(sid, {}).get("kids") or [])
        while level and new < MAX_NEW:
            fetch_many(level)
            nxt = []
            for cid in level:
                c = cache.get(cid, {})
                nxt.extend(c.get("kids") or [])
                if str(cid) in seen or c.get("type") != "comment": continue
                text = strip_html(c.get("text"))
                if not text: continue
                seen.add(str(cid)); new += 1
                crow = {
                    "id": str(cid), "story_id": str(sid), "source": "hacker_news",
                    "text": text, "author_hash": ahash(c.get("by", "")),
                    "created_utc": c.get("time", 0),
                    "url": f"https://news.ycombinator.com/item?id={cid}",
                }
                rows.append(crow)
                tick_rows.append({**crow, "file": "hacker_news_comments.jsonl"})
            level = nxt
    write(path, rows)
    print(f"comments: {len(rows)} total (+{new} new)")
    if tick_rows:
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        d = ROOT / "runs" / now.strftime("%Y-%m-%d")
        d.mkdir(parents=True, exist_ok=True)
        tp = d / (now.strftime("%H%M") + ".jsonl")
        with tp.open("a") as f:
            for r in tick_rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print(f"tick file: {tp.relative_to(ROOT)} +{len(tick_rows)} rows")
    assert stories and rows, "no data fetched"

if __name__ == "__main__":
    main()
