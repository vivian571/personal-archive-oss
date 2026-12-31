# -*- coding: utf-8 -*-
"""Static site generator for the personal archive.

Usage: python3 gen_site.py [type1,type2,...]
  No argument = all types; with argument = only those types (public scope control).
Output: site/ (index.html + items/<id>.html + search-index.json)

Config (config.json, see config.example.json):
  site_title   - shown on the home page
  card_types   - types shown as cards only (third-party content: no full text)
  exclude_keys - substrings in title/path that must never reach the public site
"""
import html
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "site")
ITEMS_DIR = os.path.join(OUT, "items")


def load_config():
    for name in ("config.json", "config.example.json"):
        p = os.path.join(HERE, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
    return {}


CFG = load_config()
SITE_TITLE = CFG.get("site_title", "Personal Archive")
CARD_TYPES = set(CFG.get("card_types", []))
EXCLUDE_KEYS = tuple(CFG.get("exclude_keys", []))


def is_excluded(r):
    s = (r["title"] or "") + " " + (r["path"] or "")
    return any(k in s for k in EXCLUDE_KEYS)


def excerpt(s, limit):
    s = re.sub(r"\s+", " ", (s or "")).strip()
    if len(s) <= limit:
        return s
    cut = s[:limit]
    for sep in [". ", "。", "！", "？", "；"]:
        i = cut.rfind(sep)
        if i > limit // 2:
            return cut[: i + 1]
    return cut + "…"


CSS = """
:root{--bg:#faf7f1;--ink:#26221c;--mut:#7a7264;--line:#e5ded0;--card:#fffdf8;--acc:#b4552d}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.65}
.wrap{max-width:860px;margin:0 auto;padding:32px 20px 80px}
header.site{padding:48px 0 8px}
h1{font-family:Georgia,"Songti SC","STSong",serif;font-size:34px;margin:0 0 6px;font-weight:600}
.sub{color:var(--mut);font-size:14px}
.search{margin:26px 0 6px;display:flex;gap:10px}
.search input{flex:1;padding:12px 14px;border:1px solid var(--line);border-radius:10px;
background:var(--card);font-size:16px;color:var(--ink)}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:14px 0 22px}
.chip{border:1px solid var(--line);background:var(--card);border-radius:999px;
padding:5px 13px;font-size:13px;cursor:pointer;color:var(--ink)}
.chip.on{background:var(--acc);border-color:var(--acc);color:#fff}
.item{display:block;background:var(--card);border:1px solid var(--line);border-radius:12px;
padding:16px 18px;margin:0 0 12px;text-decoration:none;color:var(--ink)}
.item:hover{border-color:var(--acc)}
.item .meta{font-size:12px;color:var(--mut);margin-bottom:4px}
.item .meta .t{color:var(--acc);font-weight:600}
.item h3{margin:0 0 6px;font-size:17px;font-weight:600}
.item p{margin:0;color:var(--mut);font-size:14px}
.count{color:var(--mut);font-size:13px;margin:0 0 14px}
a.back{color:var(--acc);text-decoration:none;font-size:14px}
article h1{font-size:28px;line-height:1.4}
article .meta{color:var(--mut);font-size:13px;margin-bottom:24px}
article .body{white-space:pre-wrap;word-break:break-word;font-size:15.5px;
background:var(--card);border:1px solid var(--line);border-radius:12px;padding:22px}
footer{margin-top:60px;color:var(--mut);font-size:12px;border-top:1px solid var(--line);padding-top:16px}
.empty{color:var(--mut);padding:30px 0}
"""

INDEX_JS = """
let ALL=[], curType='All';
const $=s=>document.querySelector(s);
function render(){
  const q=$('#q').value.trim().toLowerCase();
  const list=ALL.filter(it=>{
    if(curType!=='All'&&it.type!==curType)return false;
    if(!q)return true;
    return (it.title+' '+it.type+' '+(it.summary||'')+' '+(it.body||'')).toLowerCase().includes(q);
  });
  $('#count').textContent=list.length+' items'+(q?' (search: '+$('#q').value.trim()+')':'');
  $('#list').innerHTML=list.slice(0,600).map(it=>
    '<a class="item" href="items/'+it.id+'.html"><div class="meta"><span class="t">'+
    esc(it.type)+'</span> · '+esc(it.date||'')+(it.dur?' · '+Math.round(it.dur)+'s':'')+
    '</div><h3>'+esc(it.title)+'</h3>'+(it.summary?'<p>'+esc(it.summary.slice(0,140))+'</p>':'')+'</a>'
  ).join('')||'<div class="empty">No results.</div>';
}
function esc(s){return (s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
fetch('search-index.json').then(r=>r.json()).then(d=>{ALL=d;render();});
document.addEventListener('input',e=>{if(e.target.id==='q')render();});
document.addEventListener('click',e=>{
  if(e.target.classList.contains('chip')){
    curType=e.target.dataset.t;
    document.querySelectorAll('.chip').forEach(c=>c.classList.toggle('on',c===e.target));
    render();
  }
});
"""


def main():
    only = None
    if len(sys.argv) > 1:
        only = [s.strip() for s in sys.argv[1].split(",") if s.strip()]
    db = sqlite3.connect(os.path.join(HERE, "archive.db"))
    db.row_factory = sqlite3.Row
    rows = db.execute(
        "SELECT id,title,type,date,dur,summary,body,path FROM items ORDER BY date DESC, id DESC"
    ).fetchall()
    if only:
        rows = [r for r in rows if r["type"] in only]
    rows = [r for r in rows if not is_excluded(r)]
    os.makedirs(ITEMS_DIR, exist_ok=True)
    # Remove stale item pages so withdrawn entries leave the deploy bundle too.
    keep = {f"{r['id']}.html" for r in rows}
    removed = 0
    for name in os.listdir(ITEMS_DIR):
        if name.endswith(".html") and name not in keep:
            os.remove(os.path.join(ITEMS_DIR, name))
            removed += 1
    if removed:
        print(f"Removed {removed} stale page(s)")

    types = {}
    for r in rows:
        types[r["type"]] = types.get(r["type"], 0) + 1

    for r in rows:
        dur = f' · {round(r["dur"])}s' if r["dur"] else ""
        if r["type"] in CARD_TYPES:
            one = excerpt(r["summary"] or r["body"], 280)
            m = re.search(r"https?://[^\s)]+", r["body"] or "")
            link_html = (f'<p style="margin-top:18px"><a href="{html.escape(m.group(0))}" '
                         f'target="_blank" rel="noopener" style="color:var(--acc)">'
                         f'→ Original project</a></p>') if m else ""
            body_html = (f'{html.escape(one)}'
                         f'<p style="margin-top:16px;color:var(--mut);font-size:13.5px">'
                         f'Index card only; full text and license live at the original project.</p>'
                         f'{link_html}')
        else:
            raw = (r["body"] or r["summary"] or "").strip()
            body_html = html.escape(raw) or "(no body text)"
        page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(r['title'])} · {html.escape(SITE_TITLE)}</title>
<style>{CSS}</style></head><body><div class="wrap">
<p><a class="back" href="../index.html">← Back to archive</a></p>
<article><h1>{html.escape(r['title'])}</h1>
<div class="meta">{html.escape(r['type'])} · {html.escape(r['date'] or '')}{dur}</div>
<div class="body">{body_html}</div>
</article><footer>{html.escape(SITE_TITLE)} · generated from a local archive</footer>
</div></body></html>"""
        with open(os.path.join(ITEMS_DIR, f"{r['id']}.html"), "w", encoding="utf-8") as f:
            f.write(page)

    index = []
    for r in rows:
        if r["type"] in CARD_TYPES:
            index.append({"id": r["id"], "title": r["title"], "type": r["type"],
                          "date": r["date"], "dur": r["dur"],
                          "summary": excerpt(r["summary"] or r["body"], 280), "body": ""})
        else:
            index.append({"id": r["id"], "title": r["title"], "type": r["type"],
                          "date": r["date"], "dur": r["dur"],
                          "summary": r["summary"] or "",
                          "body": (r["body"] or "")[:4000]})
    with open(os.path.join(OUT, "search-index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False)

    chips = ['<button class="chip on" data-t="All">All</button>'] + [
        f'<button class="chip" data-t="{html.escape(t)}">{html.escape(t)} {n}</button>'
        for t, n in sorted(types.items(), key=lambda kv: -kv[1])
    ]
    home = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(SITE_TITLE)}</title><style>{CSS}</style></head><body><div class="wrap">
<header class="site"><h1>{html.escape(SITE_TITLE)}</h1>
<div class="sub">{' · '.join(sorted(types, key=lambda t: -types[t]))}, {len(rows)} items, newest first.</div></header>
<div class="search"><input id="q" type="search" placeholder="Search titles or text…"></div>
<div class="chips">{''.join(chips)}</div>
<p class="count" id="count"></p><div id="list"></div>
<footer>{html.escape(SITE_TITLE)} · generated from a local archive</footer>
<script>{INDEX_JS}</script>
</div></body></html>"""
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(home)
    print(f"Generated {len(rows)} items, types {types}")


if __name__ == "__main__":
    main()
