#!/usr/bin/env python3
"""Personal archive: index scattered articles/videos/podcasts into a local searchable library.

Usage:
  python3 archive.py build            # scan configured roots, rebuild index + CATALOG.md
  python3 archive.py search KEYWORD   # full-text search (title/summary/body)
  python3 archive.py search KEYWORD --type article
  python3 archive.py stats            # overview

Configuration: copy config.example.json to config.json and edit "roots".
Each root: {"path": "examples/content/articles", "type": "article", "extensions": [".md"]}
Paths are relative to this directory unless absolute. Index: SQLite FTS5
(trigram tokenizer, substring search works for CJK text). archive.db and
CATALOG.md are generated next to this script and are git-ignored.
"""
import datetime
import json
import os
import re
import sqlite3
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "archive.db")
CATALOG = os.path.join(BASE, "CATALOG.md")
CONFIG = os.path.join(BASE, "config.json")
DATE_RE = re.compile(r"(20\d{2})-(\d{2})-(\d{2})")
SKIP_DIRS = {"node_modules", "out", ".git", "__pycache__"}


def load_config():
    path = CONFIG if os.path.exists(CONFIG) else os.path.join(BASE, "config.example.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def probe_dur(path):
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=20)
        return float(out.stdout.strip())
    except Exception:
        return None


def date_of(path, name):
    m = DATE_RE.search(name)
    if m:
        return m.group(0)
    return datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat()


def read_text(path, limit=400_000):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.read(limit)
    except Exception:
        return ""


def md_title(text, fallback):
    m = re.search(r"^#\s+(.+)$", text, re.M)
    return m.group(1).strip() if m else fallback


def collect(cfg):
    items = []
    for root_cfg in cfg.get("roots", []):
        root = root_cfg["path"]
        if not os.path.isabs(root):
            root = os.path.join(BASE, root)
        typ = root_cfg.get("type", "article")
        exts = tuple(e.lower() for e in root_cfg.get("extensions", [".md"]))
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in sorted(filenames):
                if not fn.lower().endswith(exts):
                    continue
                p = os.path.join(dirpath, fn)
                stem = os.path.splitext(fn)[0]
                body = read_text(p) if fn.lower().endswith((".md", ".txt")) else ""
                title = md_title(body, stem) if body else stem
                summary = re.sub(r"\s+", " ", re.sub(r"[#>*`|-]", " ", body))[:110].strip()
                items.append({
                    "path": os.path.relpath(p, BASE),
                    "type": typ,
                    "date": date_of(p, fn),
                    "title": title,
                    "variant": "",
                    "work": stem,
                    "dur": probe_dur(p) if fn.lower().endswith((".mp4", ".mp3")) else None,
                    "summary": summary,
                    "body": body,
                })
    items.sort(key=lambda x: (x["date"], x["title"]), reverse=True)
    return items


def build():
    items = collect(load_config())
    con = sqlite3.connect(DB)
    con.execute("DROP TABLE IF EXISTS items")
    con.execute("DROP TABLE IF EXISTS fts")
    con.execute("""CREATE TABLE items(
        id INTEGER PRIMARY KEY, title TEXT, type TEXT, date TEXT,
        path TEXT, variant TEXT, work TEXT, dur REAL, summary TEXT, body TEXT)""")
    con.execute("CREATE VIRTUAL TABLE fts USING fts5(title, summary, body, tokenize='trigram')")
    for i, it in enumerate(items, 1):
        con.execute("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (i, it["title"], it["type"], it["date"], it["path"],
                     it["variant"], it["work"], it["dur"], it["summary"], it["body"]))
        con.execute("INSERT INTO fts(rowid, title, summary, body) VALUES (?,?,?,?)",
                    (i, it["title"], it["summary"], it["body"]))
    con.commit()
    write_catalog(con)
    con.close()
    from collections import Counter
    c = Counter(it["type"] for it in items)
    print(f"Built: {len(items)} items | " + " · ".join(f"{k} {v}" for k, v in sorted(c.items())))


def fmt_dur(sec):
    if not sec:
        return ""
    m, s = divmod(int(round(sec)), 60)
    return f"{m}m{s:02d}s" if m else f"{s}s"


def write_catalog(con):
    rows = con.execute(
        "SELECT title,type,date,path,variant,dur,summary FROM items ORDER BY date DESC, title"
    ).fetchall()
    lines = ["# Personal Archive · Catalog", "",
             f"{len(rows)} items, newest first. Search: `archive.py search KEYWORD`.", ""]
    cur = None
    for title, typ, date, path, variant, dur, summary in rows:
        if typ != cur:
            cur = typ
            lines += [f"## {typ}", ""]
        extra = " · ".join(x for x in [variant, fmt_dur(dur)] if x)
        lines.append(f"- **{date} | {title}**" + (f" ({extra})" if extra else ""))
        lines.append(f"  `{path}`")
        if summary:
            lines.append(f"  {summary}…")
    with open(CATALOG, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def search(q, typ=None):
    con = sqlite3.connect(DB)
    sql = ("SELECT i.title,i.type,i.date,i.path,i.summary FROM fts "
           "JOIN items i ON i.id=fts.rowid WHERE fts MATCH ?")
    args = [f'"{q}"']
    if typ:
        sql += " AND i.type=?"
        args.append(typ)
    try:
        rows = con.execute(sql + " LIMIT 30", args).fetchall()
    except sqlite3.OperationalError:
        rows = []
    if not rows:
        sql = ("SELECT title,type,date,path,summary FROM items "
               "WHERE (title LIKE ? OR summary LIKE ? OR body LIKE ?)")
        args = [f"%{q}%"] * 3
        if typ:
            sql += " AND type=?"
            args.append(typ)
        rows = con.execute(sql + " LIMIT 30", args).fetchall()
    if not rows:
        print(f"No results for {q!r}.")
        return
    print(f"{len(rows)} result(s) for {q!r}:")
    for title, t, date, path, summary in rows:
        print(f"- [{t}] {date} | {title}\n    {path}")
        if summary:
            print(f"    {summary}…")
    con.close()


def stats():
    con = sqlite3.connect(DB)
    for t, n in con.execute("SELECT type, COUNT(*) FROM items GROUP BY type ORDER BY 2 DESC"):
        print(f"{t}: {n}")
    print("total:", con.execute("SELECT COUNT(*) FROM items").fetchone()[0])
    con.close()


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "build":
        build()
    elif len(sys.argv) >= 3 and sys.argv[1] == "search":
        typ = sys.argv[sys.argv.index("--type") + 1] if "--type" in sys.argv else None
        search(sys.argv[2], typ)
    elif len(sys.argv) >= 2 and sys.argv[1] == "stats":
        stats()
    else:
        print(__doc__)
