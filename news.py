"""Newsroom: every news post Fulcrum Brief publishes, on the website (host 28 Nov 2026:
"post everything from everywhere that we do on our website").

Source: our Bluesky feed (public API, no login). Every news story goes out there as a full thread, so it is
the most complete text version. Thread parts are joined; images are saved locally to news/img.
Writes /news/index.html and returns the items for the home page. Falls back to newsroom-cache.json.
"""
import datetime
import glob
import html
import json
import os
import re
import runpy
import subprocess
import time

import briefings

e = html.escape
HERE = os.path.dirname(os.path.abspath(__file__))
ACTOR = "fulcrumbrief.bsky.social"
# A Bluesky post can't be edited; where a line went out of date, the newsroom shows the current wording: {post id: (old, new)}.
FIXES = {"3n62zmghda62d": ("Cuba denies it.", "Cuba says it built drones there, strictly for defense.")}  # 2 Jan 2027, `cubadrones`
SKIP = ("card photo", "photo:", "image:", "map:")


def rich(text, facets):
    """Escaped text with Bluesky link facets turned into <a> (facets use UTF-8 byte offsets)."""
    b = text.encode("utf-8")
    links = []
    for f in facets or []:
        for feat in f.get("features", []):
            if feat.get("uri"):
                links.append((f["index"]["byteStart"], f["index"]["byteEnd"], feat["uri"]))
    out, pos = [], 0
    for s, en, uri in sorted(links):
        if s < pos:
            continue
        out.append(e(b[pos:s].decode("utf-8", "ignore")))
        out.append(f'<a href="{e(uri)}" target="_blank" rel="noopener">{e(b[s:en].decode("utf-8", "ignore"))}</a>')
        pos = en
    out.append(e(b[pos:].decode("utf-8", "ignore")))
    return "".join(out)


def batch_sources():
    """{post text: [source urls]} from sources=[...] in the batch files. Since 26 Dec 2026 posts and replies name no
    sources (host), so the newsroom takes them from there."""
    out = {}
    for fp in glob.glob(os.path.join(HERE, "..", "batches", "*_posts.py")):
        if time.time() - os.path.getmtime(fp) > 45 * 86400:
            continue
        try:
            for p in runpy.run_path(fp).get("POSTS", []):
                if p.get("sources"):
                    out[p["text"].strip()] = p["sources"]
        except Exception as ex:  # noqa: BLE001
            print("sources not read:", os.path.basename(fp), ex)
    return out


def fetch(limit=80):
    items = _fetch(limit)
    for n in items:
        if n["id"] in FIXES:
            old, new = FIXES[n["id"]]
            n["body"] = [b.replace(old, new) for b in n["body"]]
            n["html"] = [h.replace(e(old), e(new)) for h in n.get("html") or [e(b) for b in n["body"]]]
    return items


def _fetch(limit=80):
    cache = os.path.join(HERE, "newsroom-cache.json")
    imgdir = os.path.join(HERE, "news", "img")
    os.makedirs(imgdir, exist_ok=True)
    try:
        url = (f"https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor={ACTOR}"
               "&filter=posts_with_replies&limit=100")
        feed = json.loads(subprocess.run(["curl", "-sf", url], capture_output=True, check=True, timeout=30).stdout)["feed"]
        roots, parts = {}, {}
        seen = set()
        for f in feed:
            if f["post"]["uri"] in seen:
                continue
            seen.add(f["post"]["uri"])
            if f.get("reason"):
                continue
            p, rec = f["post"], f["post"]["record"]
            # 9 Dec: the public author feed (posts_and_author_threads / posts_no_replies) silently dropped our
            # 8 Dec BND root post and everything after it; posts_with_replies still lists the replies, whose
            # f["reply"]["root"] carries the root. Take our own roots from there too.
            rt = (f.get("reply") or {}).get("root") or {}
            if rt.get("author", {}).get("handle") == ACTOR and rt.get("uri") and rt["uri"] not in roots                     and not (rt.get("record") or {}).get("reply"):
                feed.append({"post": rt})
            if rec.get("reply"):
                parts.setdefault(rec["reply"]["root"]["uri"], []).append((rec["createdAt"], rec.get("text", ""), rich(rec.get("text", ""), rec.get("facets"))))
                continue
            emb = p.get("embed") or {}
            media = emb.get("media") or {}
            img = ""
            for src in (emb, media):
                if src.get("images"):
                    img = src["images"][0].get("fullsize") or src["images"][0].get("thumb", "")
                    break
                if src.get("thumbnail"):
                    img = src["thumbnail"]
                    break
            rkey = p["uri"].rsplit("/", 1)[1]
            roots[p["uri"]] = dict(id=rkey, text=rec.get("text", ""), html=rich(rec.get("text", ""), rec.get("facets")), created=rec["createdAt"], img=img,
                                   link=f"https://bsky.app/profile/{ACTOR}/post/{rkey}")
        out = []
        srcs = batch_sources()
        for uri, r in roots.items():
            pairs = [(r["text"], r["html"])] + [(t, h) for _, t, h in sorted(parts.get(uri, []))]
            pairs = [(t.strip(), h) for t, h in pairs if t.strip() and not t.strip().lower().startswith(SKIP)]
            body = [t for t, _ in pairs]
            htmls = [h for _, h in pairs]
            if not body:
                continue
            local = ""
            if r["img"]:
                local = f"news/img/{r['id']}.jpg"
                fp = os.path.join(HERE, local)
                if not os.path.exists(fp):
                    subprocess.run(["curl", "-sfL", "-o", fp, r["img"]], timeout=30)
                if not os.path.exists(fp) or os.path.getsize(fp) < 2000:
                    local = ""
            dt = datetime.datetime.fromisoformat(r["created"].replace("Z", "+00:00"))
            out.append(dict(id=r["id"], body=body, html=htmls, img=local, link=r["link"], iso=dt.isoformat(),
                            date=dt.strftime("%b %d, %Y"), sources=srcs.get(r["text"].strip(), [])))
        # posts_with_replies also lists our outreach replies, so 100 items reach back fewer days: keep older
        # briefs from the cache instead of letting them drop off the page.
        if os.path.exists(cache):
            have = {x["id"] for x in out}
            out += [x for x in json.load(open(cache, encoding="utf-8")) if x["id"] not in have]
        out.sort(key=lambda x: x["iso"], reverse=True)
        out = out[:limit]
        if out:
            json.dump(out, open(cache, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            return out
    except Exception as ex:  # noqa: BLE001
        print("newsroom feed not read:", ex)
    return json.load(open(cache, encoding="utf-8")) if os.path.exists(cache) else []


CSS = """<style>
.news{display:grid;gap:22px;margin-top:24px}
.item{display:grid;grid-template-columns:280px 1fr;gap:22px;background:var(--navy2);border:1px solid var(--slate);border-left:4px solid var(--amber);border-radius:12px;overflow:hidden}
.item.noimg{grid-template-columns:1fr}
.item img{display:block;width:100%;height:100%;object-fit:cover}
.item div{padding:18px 22px 18px 0}
.item.noimg div{padding:18px 22px}
.item .lead{font:600 22px/1.3 "Barlow Condensed",sans-serif;margin:6px 0 10px;color:var(--white)}
.item p{margin:0 0 8px;color:var(--steel);font-size:16px}
.item .src{font:600 15px "Barlow Condensed",sans-serif;letter-spacing:.08em;text-transform:uppercase}
@media (max-width:760px){.item{grid-template-columns:1fr}.item div{padding:0 18px 18px}}
</style>"""


def item_html(n):
    hs = n.get("html") or [e(b) for b in n["body"]]
    rest = "".join(f"<p>{h}</p>" for h in hs[1:])
    if n.get("sources"):
        rest += "<p>Sources: " + ", ".join(f'<a href="{e(u)}" target="_blank" rel="noopener">{e(re.sub(r"^www[.]", "", u.split("/")[2]))}</a>'
                                           for u in n["sources"]) + "</p>"
    img = f'<img src="/{n["img"]}" alt="" loading="lazy">' if n["img"] else ""
    return (f'<article class="item{"" if img else " noimg"}" id="n-{e(n["id"])}">{img}<div>'
            f'<span class="kicker">News · {e(n["date"])}</span><p class="lead">{hs[0]}</p>{rest}'
            f'<a class="src" href="/news/{e(n["id"])}/" data-goatcounter-click="news-permalink-{e(n["id"])}">Link to this brief</a> · '
            f'<a class="src" href="{e(n["link"])}" target="_blank" rel="noopener">Discuss on Bluesky →</a></div></article>')


def headline(n, cap=70):
    """Page title for a news brief: its first sentence, cut on a word."""
    first = re.split(r"(?<=[.!?])\s", n["body"][0].strip(), maxsplit=1)[0]
    return first if len(first) <= cap else first[:cap].rsplit(" ", 1)[0] + "…"


def entry_page(S, n):
    """Permanent page for one news brief: /news/<id>/ (id = the Bluesky post key, never changes; 20 Dec 2026,
    so the newsletter can link to a stable URL). Pages stay on the site after the brief drops off /news/."""
    url = f'{S["url"]}/news/{n["id"]}/'
    img = f'{S["url"]}/{n["img"]}' if n["img"] else S["url"] + "/og-image.png"
    ld = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": headline(n, 110), "datePublished": n["iso"],
          "url": url, "mainEntityOfPage": url, "image": [img], "author": {"@type": "Person", "name": S["host"]["name"]},
          "publisher": {"@id": S["url"] + "/#org"}}
    body = f"""{CSS}
<span class="kicker"><a href="/news/">Newsroom</a></span>
<h1 class="sec">{e(headline(n))}</h1>
<div class="news">
{item_html(n)}
</div>
<p class="muted"><a href="/news/" data-goatcounter-click="news-all-from-{e(n["id"])}">All news briefs →</a></p>
{briefings.end_cta("news-" + n["id"])}"""
    desc = " ".join(n["body"])
    desc = desc if len(desc) <= 155 else desc[:155].rsplit(" ", 1)[0] + "…"
    page = briefings.shell(S, f"{headline(n)} | Fulcrum Brief", desc, f"/news/{n['id']}/", body, ld, img)
    d = os.path.join(HERE, "news", n["id"])
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "index.html"), "w", encoding="utf-8").write(page)


def untonight(items):
    """Muse sync 22 Dec: a mirrored post that said "Tonight 3 PM ET" reads stale the day after. From the next day (US
    Eastern), say the date instead: "Dec 21, 3 PM ET". The Bluesky original stays as it is."""
    import datetime as _d
    et = _d.timezone(_d.timedelta(hours=-5))
    today = _d.datetime.now(et).date()
    for n in items:
        day = _d.datetime.fromisoformat(n["iso"]).astimezone(et)
        if day.date() >= today:
            continue
        lab = day.strftime("%b ") + str(day.day)
        for k in ("body", "html"):
            n[k] = [re.sub(r"\b[Tt]onight(,| at)? (\d{1,2}(?::\d\d)? ?[AP]M ET)", lambda m: f"{lab}, {m.group(2)}", x) for x in n.get(k, [])]
    return items


def build(S):
    items = untonight(fetch())
    links = " · ".join(f'<a href="{p["url"]}" target="_blank" rel="noopener">{e(p["name"])}</a>' for p in S["profiles"])
    body = f"""{CSS}
<span class="kicker">Newsroom</span>
<h1 class="sec">Latest <span>news</span></h1>
<p class="muted">Every news brief we publish across our pages, in one place. Follow us on {links}.</p>
<div class="news">
{chr(10).join(item_html(n) for n in items) or '<p class="muted">News is on its way.</p>'}
</div>
{briefings.end_cta("news")}"""
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "Fulcrum Brief newsroom",
          "url": S["url"] + "/news/", "publisher": {"@id": S["url"] + "/#org"}}
    page = briefings.shell(S, "Newsroom · Fulcrum Brief", "Every Fulcrum Brief news brief: verified war and geopolitics news, and what it means for you.",
                           "/news/", body, ld, S["url"] + "/og-image.png")
    os.makedirs(os.path.join(HERE, "news"), exist_ok=True)
    open(os.path.join(HERE, "news", "index.html"), "w", encoding="utf-8").write(page)
    # add /news/ to the sitemap written by briefings
    sm = os.path.join(HERE, "sitemap.xml")
    t = open(sm, encoding="utf-8").read()
    if "/news/" not in t:
        t = t.replace("</urlset>", f"  <url><loc>{S['url']}/news/</loc></url>\n</urlset>")
        open(sm, "w", encoding="utf-8").write(t)
    # one permanent page per brief; old folders are never deleted, so every page ever linked keeps working
    for n in items:
        entry_page(S, n)
    ids = sorted(x for x in os.listdir(os.path.join(HERE, "news")) if os.path.isfile(os.path.join(HERE, "news", x, "index.html")))
    t = open(sm, encoding="utf-8").read()
    add = "".join(f"  <url><loc>{S['url']}/news/{i}/</loc></url>\n" for i in ids if f"/news/{i}/<" not in t)
    if add:
        open(sm, "w", encoding="utf-8").write(t.replace("</urlset>", add + "</urlset>"))
    # news briefs from the last 2 days also go in the Google News sitemap (written by briefings just before)
    import datetime as _d
    nsm = os.path.join(HERE, "news-sitemap.xml")
    now = _d.datetime.now(_d.timezone.utc)
    rows = [f"  <url><loc>{S['url']}/news/{n['id']}/</loc><news:news><news:publication><news:name>Fulcrum Brief</news:name>"
            f"<news:language>en</news:language></news:publication><news:publication_date>{n['iso']}</news:publication_date>"
            f"<news:title>{e(headline(n, 110))}</news:title></news:news></url>\n"
            for n in items if now - _d.datetime.fromisoformat(n["iso"]) <= _d.timedelta(days=2)]
    if rows and os.path.exists(nsm):
        t = open(nsm, encoding="utf-8").read()
        open(nsm, "w", encoding="utf-8").write(t.replace("</urlset>", "".join(rows) + "</urlset>"))
    print(f"newsroom: {len(items)} items, {len(ids)} permanent news pages")
    return items
