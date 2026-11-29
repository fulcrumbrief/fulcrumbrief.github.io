"""Topic hubs: one page per conflict / theme at /topics/<slug>/ (29 Nov 2026, discoverability).

Each hub gathers every briefing (video), Short and news brief that matches the topic, so Google has one strong page
per broad search ("Ukraine Russia war explained", "Iran Hormuz news"…). Topics live in site.json "topics":
name, text, img, url (Pinterest board), slug, intro, match (regex). A story can sit in several topics.
"""
import html
import json
import os
import re

import briefings

e = html.escape
HERE = os.path.dirname(os.path.abspath(__file__))

CSS = """<style>
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:18px;margin:18px 0 34px}
.card{display:block;background:var(--navy2);border:1px solid var(--slate);border-radius:12px;overflow:hidden;text-decoration:none;color:var(--white)}
.card img{display:block;width:100%;height:auto;aspect-ratio:16/9;object-fit:cover}
.card span{display:block;padding:12px 14px;font:600 19px/1.25 "Barlow Condensed",sans-serif}
.card.short img{aspect-ratio:9/16;height:auto}
.grid.shorts{grid-template-columns:repeat(auto-fill,minmax(180px,1fr))}
.tnews{display:grid;gap:12px;margin:18px 0 34px}
.tnews a{display:block;background:var(--navy2);border:1px solid var(--slate);border-left:4px solid var(--amber);border-radius:10px;padding:12px 16px;color:var(--white);text-decoration:none}
.tnews small{display:block;color:var(--amber);font:600 13px "Barlow Condensed",sans-serif;letter-spacing:.1em;text-transform:uppercase}
.hubnav{display:flex;flex-wrap:wrap;gap:10px;margin:8px 0 26px}
.hubnav a{border:1px solid var(--slate);border-radius:999px;padding:6px 14px;color:var(--steel);text-decoration:none;font:600 15px "Barlow Condensed",sans-serif;letter-spacing:.06em;text-transform:uppercase}
.hubnav a.on{border-color:var(--amber);color:var(--amber)}
h2.sub{font:700 26px "Barlow Condensed",sans-serif;letter-spacing:.06em;text-transform:uppercase;margin:10px 0 0}
</style>"""


def build(S, BL, NEWS):
    """BL: video id -> briefing path; NEWS: newsroom items. Writes the hub pages, adds them to the sitemap,
    returns {slug: path} for the home page."""
    topics = [t for t in S.get("topics", []) if t.get("slug") and t.get("match")]
    out = {}
    for t in topics:
        rx = re.compile(t["match"], re.I)
        vids = [v for v in S["videos"] if rx.search(v["title"] + " " + v.get("blurb", ""))]
        shorts = [s for s in S.get("shorts", []) if rx.search(s["title"])]
        news = [n for n in NEWS if rx.search(" ".join(n.get("body", [])))][:12]
        nav = "".join(f'<a href="/topics/{x["slug"]}/"{" class=on" if x is t else ""}>{e(x["name"])}</a>' for x in topics)
        vcards = "".join(
            f'<a class="card" href="{BL.get(v["id"]) or "https://www.youtube.com/watch?v=" + v["id"]}">'
            f'<img src="/thumbs/{e(v["thumb"])}" alt="{e(v["title"])}" loading="lazy" width="640" height="360">'
            f'<span>{e(v["title"])}</span></a>' for v in vids)
        scards = "".join(
            f'<a class="card short" href="https://www.youtube.com/shorts/{s["id"]}" target="_blank" rel="noopener">'
            f'<img src="/shorts/{s["id"]}.jpg" alt="{e(s["title"])}" loading="lazy" width="360" height="640">'
            f'<span>{e(s["title"])}</span></a>' for s in shorts)
        ncards = "".join(
            f'<a href="/news/#n-{e(n["id"])}"><small>News · {e(n["date"])}</small>'
            f'{e(n["body"][0][:220] + ("…" if len(n["body"][0]) > 220 else ""))}</a>' for n in news)
        body = f"""{CSS}
<span class="kicker">Topic</span>
<h1 class="sec">{e(t["name"])}</h1>
<p class="muted">{e(t["intro"])}</p>
<div class="hubnav">{nav}</div>
{f'<p><a class="btn" href="https://www.youtube.com/playlist?list={e(t["playlist"])}" target="_blank" rel="noopener">Watch the playlist: {e(t["playlist_title"])}</a></p>' if t.get("playlist") else ''}
{f'<h2 class="sub">Briefings</h2><div class="grid">{vcards}</div>' if vcards else ''}
{f'<h2 class="sub">Latest news</h2><div class="tnews">{ncards}</div>' if ncards else ''}
{f'<h2 class="sub">Shorts</h2><div class="grid shorts">{scards}</div>' if scards else ''}
<p class="muted">Maps and explainers on this topic: <a href="{e(t["url"])}" target="_blank" rel="noopener">our Pinterest board</a>. Every claim is sourced; see our <a href="/standards/">standards</a>.</p>"""
        path = f'/topics/{t["slug"]}/'
        items = [{"@type": "ListItem", "position": i + 1, "url": S["url"] + (BL.get(v["id"]) or "/"), "name": v["title"]}
                 for i, v in enumerate(vids)]
        ld = {"@context": "https://schema.org", "@graph": [
            {"@type": "CollectionPage", "name": f'{t["name"]} · Fulcrum Brief', "url": S["url"] + path,
             "description": t["intro"], "about": t["name"], "publisher": {"@id": S["url"] + "/#org"},
             "mainEntity": {"@type": "ItemList", "itemListElement": items}},
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Fulcrum Brief", "item": S["url"] + "/"},
                {"@type": "ListItem", "position": 2, "name": t["name"]}]}]}
        page = briefings.shell(S, f'{t["name"]}: briefings, maps and news · Fulcrum Brief', t["intro"], path, body, ld,
                               f'{S["url"]}/img/{t["img"]}')
        d = os.path.join(HERE, "topics", t["slug"])
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(page)
        out[t["slug"]] = path
    sm = os.path.join(HERE, "sitemap.xml")
    s = open(sm, encoding="utf-8").read()
    for p in out.values():
        if f"{S['url']}{p}<" not in s:
            s = s.replace("</urlset>", f"  <url><loc>{S['url']}{p}</loc></url>\n</urlset>")
    open(sm, "w", encoding="utf-8").write(s)
    print(f"topics: {len(out)} hub pages")
    return out
