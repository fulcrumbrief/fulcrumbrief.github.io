"""RSS feeds for fulcrumbrief.github.io (29 Nov 2026, discoverability).

/feed.xml       everything: briefings (videos) + news briefs, newest first
/news/feed.xml  news briefs only
Feed readers (Feedly, Inoreader), aggregators and search engines pick sites up through RSS; Google and Bing also
accept a feed as a sitemap that changes daily.
"""
import datetime
import html
import json
import os
from email.utils import format_datetime

e = html.escape
HERE = os.path.dirname(os.path.abspath(__file__))


def _dt(s):
    try:
        d = datetime.datetime.fromisoformat((s or "").replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return datetime.datetime(2026, 11, 1, tzinfo=datetime.timezone.utc)


def _rss(S, title, link, desc, self_url, items):
    body = "\n".join(
        f"""  <item>
    <title>{e(i["title"])}</title>
    <link>{e(i["link"])}</link>
    <guid isPermaLink="{'true' if i.get("permalink", True) else 'false'}">{e(i["guid"])}</guid>
    <pubDate>{format_datetime(i["date"])}</pubDate>
    <description>{e(i["desc"])}</description>
  </item>""" for i in items)
    now = format_datetime(max([i["date"] for i in items] or [datetime.datetime.now(datetime.timezone.utc)]))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>{e(title)}</title>
  <link>{e(link)}</link>
  <description>{e(desc)}</description>
  <language>en-us</language>
  <lastBuildDate>{now}</lastBuildDate>
  <atom:link href="{e(self_url)}" rel="self" type="application/rss+xml"/>
  <image><url>{S["url"]}/logo.png</url><title>{e(title)}</title><link>{e(link)}</link></image>
{body}
</channel>
</rss>
"""


def build(S, BL, NEWS):
    cache_p = os.path.join(HERE, "briefings-cache.json")
    cache = json.load(open(cache_p, encoding="utf-8")) if os.path.exists(cache_p) else {}
    vids = []
    for v in S["videos"]:
        path = BL.get(v["id"])
        if not path:
            continue
        c = cache.get(v["id"], {})
        vids.append({"title": v["title"], "link": S["url"] + path, "guid": S["url"] + path,
                     "date": _dt(c.get("published")), "desc": v.get("blurb", "")})
    news = []
    for n in NEWS:
        first = n["body"][0]
        news.append({"title": first[:110] + ("…" if len(first) > 110 else ""), "link": f'{S["url"]}/news/#n-{n["id"]}',
                     "guid": f'fulcrumbrief-news-{n["id"]}', "permalink": False, "date": _dt(n.get("iso")),
                     "desc": " ".join(n["body"])})
    news.sort(key=lambda i: i["date"], reverse=True)
    allitems = sorted(vids + news, key=lambda i: i["date"], reverse=True)[:50]
    open(os.path.join(HERE, "feed.xml"), "w", encoding="utf-8").write(
        _rss(S, "Fulcrum Brief", S["url"] + "/", S["description"], S["url"] + "/feed.xml", allitems))
    os.makedirs(os.path.join(HERE, "news"), exist_ok=True)
    open(os.path.join(HERE, "news", "feed.xml"), "w", encoding="utf-8").write(
        _rss(S, "Fulcrum Brief · News", S["url"] + "/news/", "Verified war and geopolitics news briefs, and what they mean for you.",
             S["url"] + "/news/feed.xml", news[:50]))
    print(f"feeds: /feed.xml ({len(allitems)} items), /news/feed.xml ({min(len(news), 50)} items)")
