"""Per-video briefing pages + the Standards page + sitemap/robots for fulcrumbrief.com (host OK 22 Nov 2026).

Called from build.py. For every video in site.json that has a "code" (its delivery folder name, e.g.
"05_2026-11-20_russia-oil-war"), it writes website/briefing/<slug>/index.html with:
  the embedded video, the live title/summary/chapters (YouTube Data API, read-only), the section-by-section notes,
  the full source list with links (the delivery folder's SOURCES.md, reporting sections only), the corrected
  transcript (captions.en.srt), and VideoObject + chapter (Clip) structured data.
Inputs are only READ from D:/Claude/Ready-to-Upload (never edited). Parsed content is cached in briefings-cache.json,
so the site still builds when D: or the API is unavailable.
"""
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DELIV = "D:/Claude/Ready-to-Upload"
CACHE = os.path.join(HERE, "briefings-cache.json")
FAQ = os.path.join(HERE, "faq.json")  # quick answers per briefing slug (main system, 3 Dec 2026)
e = html.escape
EPS = {}
SKIP_SECTIONS = ("footage", "photo", "music", "sound", "thumbnail")
INTERNAL = re.compile(r"vidiq|claude|\bAI\b|host'?s|bought by", re.I)


def slug_of(code):
    return re.sub(r"^\d+_\d{4}-\d{2}-\d{2}_", "", code)


def secs(ts):
    p = [int(x) for x in ts.split(":")]
    return p[0] * 60 + p[1] if len(p) == 2 else p[0] * 3600 + p[1] * 60 + p[2]


def iso_dur(s):
    return f"PT{s // 60}M{s % 60}S"


# ---------- reading the delivery folder ----------
def parse_description(text):
    """Summary paragraphs, chapters [(sec, label)], and the optional section-by-section notes."""
    lines = text.replace("\r", "").split("\n")
    summary, chapters, notes = [], [], []
    mode = "summary"
    para = []

    def flush(target):
        if para:
            target.append(" ".join(para).strip())
            para.clear()

    for ln in lines:
        s = ln.strip()
        low = s.lower()
        if low.startswith("chapters"):
            flush(summary)
            mode = "chapters"
            continue
        if "section by section" in low:
            mode = "notes"
            continue
        if re.match(r"^(sources|footage|music|video and photos|intro music|fulcrum brief:|#|---|©)", low):
            flush(notes if mode == "notes" else summary)
            mode = "end"
        if mode == "summary" and re.match(r"^0:00\s+\S", s):
            flush(summary)  # chapters without a "Chapters" heading (descriptions from #11 on)
            mode = "chapters"
        if mode == "summary":
            if s:
                para.append(s)
            else:
                flush(summary)
        elif mode == "chapters":
            m = re.match(r"^(\d+:\d{2}(?::\d{2})?)\s+(.+)", s)
            if m:
                chapters.append((secs(m.group(1)), m.group(2)))
            elif chapters and not s:
                mode = "after_chapters"
        elif mode == "notes":
            if s:
                para.append(s)
            else:
                flush(notes)
    flush(summary if mode == "summary" else notes)
    return summary, chapters, notes


def md_inline(s):
    out = e(s)
    out = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", out)
    out = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2" target="_blank" rel="noopener nofollow">\1</a>', out)
    out = re.sub(r'(?<!href=")(https?://[^\s<|)]+)',
                 lambda m: f'<a href="{m.group(1)}" target="_blank" rel="noopener nofollow">{re.sub(r"^https?://(www\.)?", "", m.group(1)).split("/")[0]}</a>', out)
    return out


# Public wording for internal notes in SOURCES.md (credits are never dropped, only reworded).
PUBLIC = [
    (re.compile(r"\s*\(cut out and relit onto the host'?s vidIQ thumbnail\)", re.I), " (thumbnail)"),
    (re.compile(r"the host'?s SZ Whooshes & Risers pack \(bought, no credit needed\)", re.I), "SZ Whooshes & Risers pack (licensed)"),
    (re.compile(r"SZ Whooshes & Risers pack,? \(?bought by the host,? no (?:attribution|credit) needed\)?\.?", re.I), "SZ Whooshes & Risers pack (licensed)."),
    (re.compile(r"`fulcrum-brief-outro\.mp4` uses", re.I), "The channel outro uses"),
    (re.compile(r",? so that credit stays in the description", re.I), ""),
    # Host rule 5 Dec 2026: credits live only on the briefing page, never in YouTube descriptions.
    (re.compile(r"\s*\(credited in the description\)", re.I), ""),
    (re.compile(r"listed here and in the (?:video )?description", re.I), "listed here"),
    (re.compile(r"No intro sting \([^)]*\)\.\s*", re.I), ""),
    (re.compile(r"Built by the host in vidIQ.*$", re.I), "Fulcrum Brief (own design)"),
    (re.compile(r"^`?thumbnail\.png`?:? made by the host with vidIQ.*$", re.I), "Thumbnail: Fulcrum Brief (own design)."),
    (re.compile(r"\bvidIQ\b ?", re.I), ""),
    # Internal paths and notes never reach public pages (host 1 Dec 2026).
    (re.compile(r"\s*\(via `[^`]*`\)", re.I), ""),
    (re.compile(r"from the research file \(`[^`]*`\)", re.I), "from the sources below"),
    (re.compile(r"comes from `[^`]*`", re.I), "comes from the sources below"),
    (re.compile(r"Full fact base with labels \([^)]*\):\s*`[^`]*`\.?\s*", re.I), ""),
    (re.compile(r"\s*\(host rule[^)]*\)", re.I), ""),
    (re.compile(r"per Library/LEDGER\.csv", re.I), "licensed for this video"),
    (re.compile(r"see `Fulcrum-Brief/[^`]*`", re.I), "credited with the photo"),
    (re.compile(r"the host'?s own photo", re.I), "the presenter's own photo"),
    (re.compile(r"the host'?s SZ Whooshes & Risers pack(\s*\((owned|bought[^)]*)\))?", re.I), "SZ Whooshes & Risers pack (licensed)"),
    (re.compile(r"the free library in video-system/assets/sfx", re.I), "free sound-effect libraries"),
    (re.compile(r"\s*\((downloaded; )?final use replaced by a pill\)", re.I), ""),
    (re.compile(r"`?\b[\w.-]+\.(?:mp4|mov|wav|mp3)`?(?:,\s*)?", re.I), ""),
    (re.compile(r"`[^`]*(?:/|\\|\.md|\.csv|\.py|\.json)[^`]*`", re.I), ""),
]
DROP_LINE = re.compile(r"^(\|\s*)?(not used|downloaded, not used)|no intro sting in this video|^\*\*?note"
                       r"|^(-\s*)?\*\*(edit notes?|not in the research file)|script system|the host (also )?read|^website sources page:|social system|no credit lines in the youtube", re.I)


def public(s):
    for rx, rep in PUBLIC:
        s = rx.sub(rep, s)
    return s


def parse_sources(md):
    """All of SOURCES.md as HTML: reporting, quotes, footage, photos, maps, music and sound, every credit and licence."""
    out, table = [], []

    def end_table():
        if not table:
            return
        rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table if not re.match(r"^\|?\s*:?-{3,}", r.strip())]
        head, body = rows[0], rows[1:]
        drop = [i for i, h in enumerate(head) if h.lower() == "file" and len(head) >= 3]
        keep = [i for i in range(len(head)) if i not in drop]
        h = "".join(f"<th>{e(head[i])}</th>" for i in keep)
        b = "".join("<tr>" + "".join(f"<td>{md_inline(public(r[i]).strip() or ('Video footage' if i == keep[0] else ''))}</td>" for i in keep if i < len(r)) + "</tr>" for r in body)
        out.append(f'<div class="tbl"><table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>')
        table.clear()

    intro_done = False
    for ln in md.replace("\r", "").split("\n"):
        s = ln.strip()
        if s.startswith("# "):
            continue
        if s.startswith("## "):
            end_table()
            out.append(f"<h3>{e(re.sub(r'\s*\(.*?\)\s*$', '', s[3:]))}</h3>")
            intro_done = True
            continue
        if DROP_LINE.search(s):
            continue
        if not intro_done:
            if s and not INTERNAL.search(s):
                out.append(f'<p class="muted">{md_inline(public(s))}</p>')
            continue
        if s.startswith("|"):
            table.append(s)
            continue
        end_table()
        if s.startswith(("- ", "* ")):
            out.append(f"<p>• {md_inline(public(s[2:]))}</p>")
        elif s and s != "---":
            out.append(f"<p>{md_inline(public(s))}</p>")
    end_table()
    return "\n".join(out)


def parse_srt(text):
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "").strip()):
        ls = block.split("\n")
        if len(ls) >= 3 and "-->" in ls[1]:
            h, m, rest = ls[1].split(" --> ")[0].split(":")
            t = int(h) * 3600 + int(m) * 60 + float(rest.replace(",", "."))
            cues.append((t, re.sub(r"\{[^}]*\}", "", " ".join(ls[2:])).strip()))
    return cues


def transcript_html(cues, chapters, vid, slug):
    """Transcript split under the chapter headings, in readable paragraphs (~4 sentences)."""
    bounds = chapters or [(0, "")]
    parts = []
    for i, (start, label) in enumerate(bounds):
        end = bounds[i + 1][0] if i + 1 < len(bounds) else 10 ** 9
        text = " ".join(c for t, c in cues if start <= t < end)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        sents = re.split(r"(?<=[.!?…])\s+(?=[A-Z\"“])", text)
        paras = [" ".join(sents[k:k + 4]) for k in range(0, len(sents), 4)]
        if label:
            parts.append(f'<h3><a href="https://www.youtube.com/watch?v={vid}&amp;t={start}s" target="_blank" rel="noopener" data-goatcounter-click="yt-section-{slug}">'
                         f'{start // 60}:{start % 60:02d}</a> {e(label)}</h3>')
        parts += [f"<p>{e(p)}</p>" for p in paras]
    return "\n".join(parts)


def live_meta(ids):
    """Title, description, publish date, duration for each id (YouTube Data API, read-only)."""
    sys.path.insert(0, "D:/Claude/Fulcrum-Brief/pipeline")
    import yt_api  # noqa: E402
    r = yt_api.service().videos().list(part="snippet,contentDetails,status", id=",".join(ids)).execute()
    out = {}
    for v in r["items"]:
        m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", v["contentDetails"]["duration"])
        out[v["id"]] = dict(title=v["snippet"]["title"], description=v["snippet"]["description"],
                            published=v["snippet"]["publishedAt"], public=v["status"]["privacyStatus"] == "public",
                            seconds=int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0))
    return out


DATES = os.path.join(HERE, "content-dates.json")  # briefing slug -> fingerprint of its own content + day it last changed


def fingerprint(v, c, faqs):
    """Hash of what a briefing page itself says: title, summary, chapters, sections, sources, transcript, quick answers,
    correction. Layout, tracking and boilerplate every description shares (newsletter line, "watch next") don't count."""
    import hashlib
    skip = re.compile(r"fulcrumbrief\.com/newsletter|free weekly briefing|^\s*(watch next|more on this war|full video|sources for every claim)", re.I)
    txt = lambda ps: [re.sub(r"\s*https?://\S+", "", p).strip() for p in ps or [] if not skip.search(p)]
    own = [c.get("title"), txt(c.get("summary")), c.get("chapters"), txt(c.get("notes")),
           re.sub(r"<[^>]+>", " ", c.get("sources") or "").split(), [t for _, t in c.get("cues") or []], faqs, v.get("correction", "")]
    return hashlib.md5(json.dumps(own, ensure_ascii=False).encode("utf-8")).hexdigest()


def content_dates(pages):
    """Sitemap lastmod = the day the page's own content last changed, never just the build day (main, 27 Dec 2026)."""
    import datetime as _dt
    seen = json.load(open(DATES, encoding="utf-8")) if os.path.exists(DATES) else {}
    today = _dt.date.today().isoformat()
    for v, c in pages:
        slug, pub = slug_of(v["code"]), (c.get("published") or "")[:10]
        fp, old = fingerprint(v, c, faq_for(slug)), seen.get(slug)
        if not old:
            seen[slug] = {"fp": fp, "date": pub or today}
        elif old["fp"] != fp:
            seen[slug] = {"fp": fp, "date": today}
            print("content changed:", slug)
    json.dump(seen, open(DATES, "w", encoding="utf-8"), indent=1)
    return {k: x["date"] for k, x in seen.items()}


def gather(S):
    cache = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
    vids = [v for v in S["videos"] if v.get("code")]
    try:
        meta = live_meta([v["id"] for v in vids])
    except Exception as ex:  # noqa: BLE001
        print("briefings: API not reached, using cache:", ex)
        meta = {}
    for v in vids:
        d = os.path.join(DELIV, v["code"])
        c = cache.get(v["id"], {})
        try:
            m = meta.get(v["id"])
            desc = m["description"] if m else open(os.path.join(d, "description-live.txt"), encoding="utf-8").read()
            summary, chapters, notes = parse_description(desc)
            # the description's own newsletter line stays on YouTube; our pages have the Saturday Letter box instead (1 Jan 2027)
            summary = [x for x in summary if not re.match(r"\s*(free weekly briefing, every saturday|the saturday letter\b)|.*fulcrumbrief\.com/newsletter", x, re.I)]
            # site.json "page_text" {old: new}: dated updates on our page while the YouTube description waits for the host (1 Jan 2027)
            for a, b in (v.get("page_text") or {}).items():
                if not any(a in x for x in summary):
                    print("WARN page_text not found:", v["code"], a[:60])
                summary = [x.replace(a, b) for x in summary]
            c.update(summary=summary, chapters=chapters, notes=notes,
                     sources=parse_sources(open(os.path.join(d, "SOURCES.md"), encoding="utf-8").read()))
            srt = os.path.join(d, "captions.en.srt")
            if os.path.exists(srt):
                c["cues"] = parse_srt(open(srt, encoding="utf-8").read())
            if m:
                c.update(title=m["title"], published=m["published"], seconds=m["seconds"], public=m["public"])
        except OSError as ex:
            print("briefings: delivery folder not read for", v["code"], ex)
        cache[v["id"]] = c
    json.dump(cache, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    return [(v, cache[v["id"]]) for v in vids if cache[v["id"]].get("summary") and cache[v["id"]].get("public", True)]



# ---------- site analytics (host OK 29 Nov 2026) ----------
def analytics_head(S):
    """GoatCounter (cookie-free, no consent banner) + Google Search Console verification.
    Both stay off until the codes are set in site.json ("goatcounter", "gsc_verify")."""
    out = [f'<link rel="alternate" type="application/rss+xml" title="Fulcrum Brief" href="{S["url"]}/feed.xml">']
    out.append('<meta name="robots" content="max-image-preview:large, max-snippet:-1, max-video-preview:-1">')
    if S.get("gsc_verify"):
        out.append(f'<meta name="google-site-verification" content="{e(S["gsc_verify"])}">')
    if S.get("bing_verify"):
        out.append(f'<meta name="msvalidate.01" content="{e(S["bing_verify"])}">')
    if S.get("goatcounter"):
        out.append(f'<script data-goatcounter="https://{e(S["goatcounter"])}.goatcounter.com/count" async src="//gc.zgo.at/count.js"></script>')
    return chr(10).join(out)


# ---------- free weekly newsletter (host 20 Dec 2026, via main) ----------
# Secondary to YouTube everywhere: smaller, navy/slate, always after the YouTube buttons. Never in YouTube descriptions.
NL_FORM = "6556d6aa-8776-4d7e-83aa-9deedbdab4ef"
# Positioning set by main 1 Jan 2027 (host: the old promo line sounded lame). Never again: "wars, weapons and spies",
# "war tech and spy stories", "weekly briefing" as its name, "every claim sourced" about the letter.
NL_NAME = "The Saturday Letter"
NL_HOOK = "The part of the war nobody puts on a map."
NL_LINE = f"{NL_HOOK} One private letter from Damyan, every Saturday. Free."


# Checklist offer (manager check 23 Dec 2026). ON since 23 Dec: main confirmed the PDF link is in the live welcome email.
# Set False if that email or the PDF ever goes down. Plain text in the same style as NL_LINE: never louder than the YouTube button.
CHECKLIST_OFFER_ON = True
CHECKLIST_OFFER = "Get the free 72-hour household checklist"


def newsletter_box(where, small=False, view_ev="", click_ev=""):
    """The beehiiv sign-up box. `where` names the page for GoatCounter (newsletter-signup-view-<where> / -click-<where>)."""
    ev = (f' data-nl-view="{e(view_ev)}"' if view_ev else "") + (f' data-nl-click="{e(click_ev)}"' if click_ev else "")
    return (f'<div class="nl{" nl-s" if small else ""}" data-nl="{e(where)}"{ev}>'
            f'<span class="nl-k">{e(NL_NAME)}</span><p>{f"<b>{e(CHECKLIST_OFFER)}.</b> " if CHECKLIST_OFFER_ON else ""}{e(NL_LINE)}</p>'
            f'<script async src="https://subscribe-forms.beehiiv.com/v3/loader.js" data-beehiiv-form="{NL_FORM}"></script></div>')


# Once per page, right before </body>: GoatCounter events for the box (the form is an iframe, so a click is read as
# the page losing focus to that iframe) + beehiiv's UTM attribution script.
NL_TAIL = """<script>
(function(){var bs=document.querySelectorAll('.nl[data-nl]');if(!bs.length)return;
function gc(p){var n=0;(function go(){if(window.goatcounter&&window.goatcounter.count){window.goatcounter.count({path:p,title:p,event:true})}else if(n++<20){setTimeout(go,500)}})()}
bs.forEach(function(b){var v=b.getAttribute('data-nl-view')||'newsletter-signup-view-'+b.getAttribute('data-nl');if(!('IntersectionObserver' in window)){gc(v);return}
var io=new IntersectionObserver(function(es){es.forEach(function(x){if(x.isIntersecting){gc(v);io.disconnect()}})},{threshold:0.5});io.observe(b)});
var done={};window.addEventListener('blur',function(){setTimeout(function(){var a=document.activeElement;if(!a||a.tagName!=='IFRAME')return;
var b=a.closest('.nl[data-nl]');if(!b)return;var w=b.getAttribute('data-nl-click')||'newsletter-signup-click-'+b.getAttribute('data-nl');if(!done[w]){done[w]=1;gc(w)}},0)});
})();
</script>
<script type="text/javascript" async src="https://subscribe-forms.beehiiv.com/attribution.js"></script>"""

NL_CSS = (".nl{background:#0F1D2C;border:1px solid #1E3148;border-left:4px solid #1E3148;border-radius:12px;padding:14px 18px 10px;max-width:520px;margin-top:22px}"
          ".nl-k{display:block;color:#9FB0C3;font:600 14px 'Barlow Condensed',sans-serif;letter-spacing:.14em;text-transform:uppercase}"
          ".nl p{margin:4px 0 6px;color:#9FB0C3;font-size:15px;line-height:1.4}"
          ".nl p b{display:block;color:#E8E6E1;font-weight:600}.nl iframe{max-width:100%}.nl-s{max-width:460px}.nl-s p{font-size:14px}"
          ".endcta{margin-top:40px;padding-top:26px;border-top:1px solid #1E3148}.endcta .btns{display:flex;flex-wrap:wrap;gap:10px}")


def end_cta(where, watch=None):
    """End of a briefing or news page: the YouTube buttons first, the small newsletter box under them."""
    w = (f'<a class="btn" href="{e(watch)}" target="_blank" rel="noopener" data-goatcounter-click="yt-watch-end-{e(where)}">Watch on YouTube</a>'
         if watch else "")
    return (f'<section class="endcta"><div class="btns">{w}<a class="btn sub" href="https://www.youtube.com/@FulcrumBrief?sub_confirmation=1" '
            f'target="_blank" rel="noopener" data-goatcounter-click="yt-sub-end-{e(where)}">Subscribe on YouTube<small>It\'s free</small></a></div>'
            f'{newsletter_box(where, small=True)}</section>')

# ---------- page shell ----------
def shell(*a, **k):
    """Every page goes through here. Old links inside live YouTube descriptions still say fulcrumbrief.github.io
    (descriptions stay as they are, host rule); show the new domain on the site (moved 3 Dec 2026)."""
    page = _shell(*a, **k).replace("fulcrumbrief.github.io", "fulcrumbrief.com")
    if 'class="nl' in page and "attribution.js" not in page:
        page = page.replace("</body>", NL_TAIL + "\n</body>", 1)
    return page


def meta_desc(S, path, desc):
    """Short meta/og description (Bing flag, main 14 Dec 2026): site.json "meta_desc" {path: text} wins; visible text and schema unchanged."""
    d = (S.get("meta_desc") or {}).get(path) or desc
    if len(html.unescape(d)) > 160:
        print(f"WARN meta description {len(html.unescape(d))} chars > 160: {path}")
    return d


def _shell(S, title, desc, path, body, ld, og_image):
    url = f'{S["url"]}{path}'
    desc = meta_desc(S, path, desc)
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url}">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/page.css?v={CSSV}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Fulcrum Brief">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{og_image}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:site" content="@FulcrumBrief">
<meta name="theme-color" content="#0B1622">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
{analytics_head(S)}
</head>
<body>
<nav><div class="wrap">
  <a class="brand" href="/"><img src="/favicon.svg" alt="Fulcrum Brief logo">Fulcrum <b>Brief</b></a>
  <div class="links"><a href="/briefings/">Briefings</a><a href="/news/">News</a><a href="/podcast/">Podcast</a><a href="/#topics">Topics</a><a href="/#about">About</a></div>
  <a class="btn sub" href="https://www.youtube.com/@FulcrumBrief?sub_confirmation=1" target="_blank" rel="noopener">Subscribe<small>It's free</small></a>
</div></nav>
<main class="wrap page">
{body}
</main>
<footer><div class="wrap">
  <span>© 2026 Fulcrum Brief · The pivot points of global power</span>
  <span><a href="/">Home</a> · <a href="/newsletter/">Newsletter</a> · <a href="/standards/">Standards &amp; corrections</a> · <a href="/press/">Press</a> · <a href="mailto:{S["contact"]["email"]}">Contact</a></span>
</div></footer>
</body>
</html>
'''


def faq_for(slug):
    try:
        return json.load(open(FAQ, encoding="utf-8")).get(slug, [])
    except (OSError, ValueError):
        return []


def llms_txt(S, pages):
    """llms.txt: a plain index for AI crawlers and answer engines (main system, 3 Dec 2026)."""
    out = ["# Fulcrum Brief", "", "> The pivot points of global power. War and conflict, and what they do to your money and your "
           "life: hour-by-hour scenarios built on published war games, official documents and named sources. Every claim is "
           "checked; full sources are listed on each briefing page.", "",
           f"- Standards and corrections: {S['url']}/standards/", f"- Podcast (audio edition of every briefing): {S['url']}/podcast/", f"- Press and partners: {S['url']}/press/", f"- All briefings: {S['url']}/briefings/", f"- Newsroom (every news brief has its own page, /news/<id>/): {S['url']}/news/", "- YouTube channel: https://www.youtube.com/@FulcrumBrief", f"- {NL_NAME} (free newsletter, every Saturday): {S['url']}/newsletter/", "",
           "## Briefings (one per video, with transcript, chapters and full sources)", ""]
    for v, c in pages:
        title = c.get("title") or v["title"]
        first = (c.get("summary") or [""])[0]
        out.append(f"- [{title}]({S['url']}/briefing/{slug_of(v['code'])}/): {first[:220].rsplit(' ', 1)[0]}...")
        out += [f"  - Q: {f['q']}" for f in faq_for(slug_of(v["code"]))]
    out += ["", "## Topics", ""] + [f"- {t['name']}: {S['url']}/topics/{t['slug']}/" for t in S["topics"] if t.get("slug")] + [f"- News: {S['url']}/news/", ""]
    return chr(10).join(out)


def host_ld(S):
    h = S["host"]
    return {"@type": "Person", "@id": S["url"] + "/#host", "name": h["name"], "url": S["url"] + "/#about", "jobTitle": "Host",
            "worksFor": {"@id": S["url"] + "/#org"}, "sameAs": h.get("sameAs", [])}


APPLE = "https://podcasts.apple.com/us/podcast/fulcrum-brief/id6842406114"
SPOTIFY = "https://open.spotify.com/show/3FlHJCaYQfZxDOiTN8zBvw"


def podcast_eps():
    """slug -> episode (title, mp3, duration, pubDate) from podcast.xml (written by main's podcast.py)."""
    try:
        x = open(os.path.join(HERE, "podcast.xml"), encoding="utf-8").read()
    except OSError:
        return {}
    eps = {}
    for it in re.findall(r"<item>(.*?)</item>", x, re.S):
        link = re.search(r"<link>https?://[^<]*/briefing/([^/<]+)/</link>", it)
        mp3 = re.search(r'<enclosure url="([^"]+)"', it)
        if not (link and mp3):
            continue
        title = re.search(r"<title>(.*?)</title>", it, re.S)
        dur = re.search(r"<itunes:duration>([\d:]+)</itunes:duration>", it)
        pub = re.search(r"<pubDate>(.*?)</pubDate>", it)
        secs_ = 0
        if dur:
            for part in dur.group(1).split(":"):
                secs_ = secs_ * 60 + int(part)
        slug = link.group(1)
        eps[slug] = {"title": html.unescape(title.group(1)) if title else "", "mp3": mp3.group(1),
                     "seconds": secs_, "pub": pub.group(1) if pub else ""}
        # On-site players need audio/mpeg: GitHub release assets come as application/octet-stream + nosniff,
        # which Chrome refuses to play (Muse browser check 8 Dec 2026). Keep a copy under /audio/ (GitHub Pages
        # serves audio/mpeg); the feed keeps the release URLs for Spotify/Apple.
        local = os.path.join(HERE, "audio", slug + ".mp3")
        if not os.path.exists(local):
            try:
                import urllib.request
                os.makedirs(os.path.dirname(local), exist_ok=True)
                with urllib.request.urlopen(mp3.group(1), timeout=120) as r:
                    data = r.read()
                if len(data) > 100_000 and (data[:3] == b"ID3" or data[:2] in (bytes([255, 251]), bytes([255, 243]))):
                    open(local, "wb").write(data)
                    print("audio: cached", slug, len(data) // 1024, "KB")
            except Exception as ex:  # noqa: BLE001
                print("audio: could not cache", slug, ex)
        if os.path.exists(local):
            eps[slug]["play"] = f"/audio/{slug}.mp3"
    return eps


def listen_buttons(slug):
    return (f'<a class="btn ghost" href="{SPOTIFY}" target="_blank" rel="noopener" data-goatcounter-click="pod-spotify-{slug}">Spotify</a>'
            f'<a class="btn ghost" href="{APPLE}" target="_blank" rel="noopener" data-goatcounter-click="pod-apple-{slug}">Apple Podcasts</a>'
            f'<a class="btn ghost" href="/podcast/" data-goatcounter-click="pod-all-{slug}">All episodes</a>')


def listen_block(slug, ep):
    """Audio edition block near the top of every briefing page (main/Muse 8 Dec 2026: podcast discovery)."""
    if ep:
        mins = max(1, round(ep["seconds"] / 60)) if ep["seconds"] else None
        head = f"Listen: ~{mins} min audio edition" if mins else "Listen: the audio edition"
        player = f'<audio controls preload="none" src="{e(ep.get("play") or ep["mp3"])}" data-goatcounter-click="pod-play-{slug}"></audio>'
    else:
        head, player = "Listen: the audio edition", '<p class="muted">The audio edition of this briefing is on the podcast feed.</p>'
    return (f'<section class="listen" id="listen"><span class="kicker">{head}</span>{player}'
            f'<div class="listen-btns">{listen_buttons(slug)}</div>'
            '<p class="muted small">No time to watch? The same briefing, read by the host, on your commute.</p></section>')



def keep_watching(S, v):
    """Next briefing (the one before it, else the newest) + its topic hubs, on every page (Muse site audit 8 Dec 2026)."""
    vids = [x for x in S["videos"] if x.get("code")]
    i = next((k for k, x in enumerate(vids) if x["id"] == v["id"]), 0)
    nxt = vids[i + 1] if i + 1 < len(vids) else (vids[0] if vids[0]["id"] != v["id"] else None)
    hubs = [t for t in S.get("topics", []) if t.get("slug") and t.get("match")
            and re.search(t["match"], v["title"] + " " + v.get("blurb", ""), re.I)]
    if not nxt and not hubs:
        return ""
    out = '<section class="keep"><h2>Keep watching</h2>'
    if nxt:
        out += (f'<p>Watch next: <a href="/briefing/{slug_of(nxt["code"])}/" data-goatcounter-click="next-{slug_of(v["code"])}">'
                f'{e(nxt["title"])}</a></p>')
    if hubs:
        out += "<p>More on this war: " + " · ".join(
            f'<a href="/topics/{t["slug"]}/" data-goatcounter-click="topic-{t["slug"]}-from-{slug_of(v["code"])}">{e(t["name"])}</a>' for t in hubs) + "</p>"
    return out + "</section>"



def path_of(v):
    return f"/briefing/{slug_of(v['code'])}/"


def share_block(S, path, title, slug):
    import urllib.parse as _u
    url = S["url"] + path
    q = _u.quote
    links = [("WhatsApp", f"https://wa.me/?text={q(title + ' ' + url)}"),
             ("Facebook", f"https://www.facebook.com/sharer/sharer.php?u={q(url)}"),
             ("X", f"https://x.com/intent/post?text={q(title)}&url={q(url)}"),
             ("Email", f"mailto:?subject={q(title)}&body={q(url)}")]
    return ('<div class="share"><h2>Share</h2>' + "".join(
        f'<a href="{e(h)}" target="_blank" rel="noopener" data-goatcounter-click="share-{n.lower()}-{slug}">{n}</a>' for n, h in links) + "</div>")


def briefing_page(S, v, c):
    vid = v["id"]
    title = c.get("title") or v["title"]
    secs_total = c.get("seconds") or 0
    chapters = [tuple(x) for x in c.get("chapters", [])]
    if not chapters:  # cached pages parsed before the fix: pull "0:00 label 1:23 label" runs out of the summary
        for para_ in list(c.get("summary", [])):
            found = re.findall(r"(\d+:\d{2}(?::\d{2})?)\s+(.+?)(?=\s+\d+:\d{2}(?::\d{2})?\s|$)", para_)
            if para_.strip().startswith("0:00") and len(found) >= 3:
                chapters = [(secs(a), b.strip()) for a, b in found]
                c = dict(c, summary=[x for x in c["summary"] if x is not para_])
                break
    # Drop the repeated "Every claim is checked..." sentence from summaries (host 1 Dec 2026: said too often; the standards page covers it).
    summary = [p for p in (re.sub(r"\s*Every claim is checked[^.]*\.", "", x, flags=re.I).strip() for x in c["summary"]) if p]
    summary = [re.sub(r"\s*https?://\S+", "", re.sub(r"\s*(Watch next|More on this war|Full video|Sources for every claim):.*$", "", p_, flags=re.I)).strip()
               for p_ in summary]
    summary = [p_ for p_ in summary if p_] or [title]
    desc = summary[0][:300].rsplit(" ", 1)[0] + "…" if len(summary[0]) > 300 else summary[0]
    pub = (c.get("published") or "")[:10]
    thumb = f"https://i.ytimg.com/vi/{vid}/maxresdefault.jpg"
    clips = []
    for i, (st, label) in enumerate(chapters):
        en = chapters[i + 1][0] if i + 1 < len(chapters) else secs_total or st + 60
        clips.append({"@type": "Clip", "name": label, "startOffset": st, "endOffset": en,
                      "url": f"https://www.youtube.com/watch?v={vid}&t={st}s"})
    transcript_text = " ".join(t for _, t in c.get("cues", []))
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "VideoObject", "name": title, "description": " ".join(summary)[:4900], "thumbnailUrl": [thumb],
         "uploadDate": c.get("published") or pub, "duration": iso_dur(secs_total) if secs_total else None,
         "embedUrl": f"https://www.youtube-nocookie.com/embed/{vid}", "contentUrl": f"https://www.youtube.com/watch?v={vid}",
         "publisher": {"@id": S["url"] + "/#org"}, "creator": {"@type": "Person", "@id": S["url"] + "/#host", "name": S["host"]["name"], "url": S["url"] + "/#about"},
         "hasPart": clips, "transcript": transcript_text[:20000] or None, "inLanguage": "en"},
        host_ld(S),
        {"@type": "NewsMediaOrganization", "@id": S["url"] + "/#org", "name": "Fulcrum Brief", "url": S["url"],
         "logo": S["url"] + "/logo.png", "correctionsPolicy": S["url"] + "/standards/#corrections",
         "verificationFactCheckingPolicy": S["url"] + "/standards/", "ethicsPolicy": S["url"] + "/standards/"},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Fulcrum Brief", "item": S["url"] + "/"},
            {"@type": "ListItem", "position": 2, "name": title}]}]}
    ld["@graph"][0] = {k: val for k, val in ld["@graph"][0].items() if val}
    faqs = faq_for(slug_of(v["code"]))
    if faqs:
        ld["@graph"].append({"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faqs]})
    quick = ('<section id="quick-answers" class="qa"><h2>Quick answers</h2>' + "".join(
        f"<h3>{e(f['q'])}</h3><p>{e(f['a'])}</p>" for f in faqs) + "</section>") if faqs else ""
    chap = "".join(f'<li><a href="https://www.youtube.com/watch?v={vid}&amp;t={st}s" target="_blank" rel="noopener" data-goatcounter-click="yt-chapter-{slug_of(v['code'])}">'
                   f'<span>{st // 60}:{st % 60:02d}</span>{e(label)}</a></li>' for st, label in chapters)
    notes = "".join(f"<p>{e(p)}</p>" for p in c.get("notes", []))
    trans = transcript_html(c.get("cues", []), chapters, vid, slug_of(v["code"]))
    # Public correction (site.json, per video): shown above the transcript; the spoken words are kept as said.
    corr_note = f'<p class="correction"><strong>{e(v["correction"])}</strong> <a href="/standards/#corrections">Corrections log</a></p>' if v.get("correction") else ""
    # Publication line like a news outlet (host 1 Dec 2026): US date and time in ET, machine-readable <time>.
    stamp = ""
    if c.get("published"):
        import datetime as _dt, zoneinfo as _zi
        t = _dt.datetime.fromisoformat(c["published"].replace("Z", "+00:00")).astimezone(_zi.ZoneInfo("America/New_York"))
        h = t.hour % 12 or 12
        label = f'{t:%B} {t.day}, {t.year} · {h}:{t:%M} {"a.m." if t.hour < 12 else "p.m."} ET'
        stamp = f'<time datetime="{t.isoformat()}">Published {label}</time>'
    body = f'''<article>
  <a class="back" href="/#briefings">← All briefings</a>
  <span class="kicker">Briefing{f" · {secs_total // 60} min" if secs_total else ""}</span>
  <h1>{e(title)}</h1>
  <p class="byline">By <a href="/#about">{e(S["host"]["name"])}</a>{" · " + stamp if stamp else ""}</p>
  <div class="player"><iframe src="https://www.youtube-nocookie.com/embed/{vid}" title="{e(title)}" loading="lazy" allowfullscreen
    allow="accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"></iframe></div>
  {listen_block(slug_of(v['code']), EPS.get(slug_of(v['code'])))}
  {quick}
  <div class="cols">
    <div>
      <h2>The briefing</h2>
      {"".join(f"<p>{e(p)}</p>" for p in summary)}
      {f"<h2>Section by section</h2>{notes}" if notes else ""}
    </div>
    <aside>
      <h2>Chapters</h2>
      <ol class="chap">{chap}</ol>
      <a class="btn" href="https://www.youtube.com/watch?v={vid}" target="_blank" rel="noopener" data-goatcounter-click="yt-watch-{slug_of(v['code'])}">Watch on YouTube</a>
      <a class="btn ghost" href="https://www.youtube.com/@FulcrumBrief?sub_confirmation=1" target="_blank" rel="noopener" data-goatcounter-click="yt-sub-{slug_of(v['code'])}">Subscribe on YouTube</a>
      {share_block(S, path_of(v), title, slug_of(v['code']))}
    </aside>
  </div>
  {keep_watching(S, v)}
  <section id="sources"><h2>Sources &amp; resources</h2>
    <p class="muted">Every report, document, quote, photo, clip, map and piece of music used in this video, with its licence. Spotted an error? <a href="/standards/#corrections">Tell us</a> and we will correct it in public.</p>
    {c.get("sources", "")}</section>
  {corr_note}{f'<section id="transcript"><details><summary><h2>Full transcript</h2></summary>{trans}</details></section>' if trans else ""}
  {end_cta(slug_of(v['code']), f'https://www.youtube.com/watch?v={vid}')}
</article>'''
    path = f"/briefing/{slug_of(v['code'])}/"
    return path, shell(S, f"{title} | Fulcrum Brief", desc, path, body, ld, thumb)


def standards_page(S):
    st = S["standards"]
    corr = st.get("corrections", [])
    corr_html = ("<ul>" + "".join((f"<li><b>{e(x['date'])}</b> · " + (f"<a href=\"{e(x['url'])}\">{e(x['video'])}</a>" if x.get('url') else f"<b>{e(x['video'])}</b>") + f": {e(x['text'])}</li>") for x in corr) + "</ul>"
                 if corr else "<p>No corrections so far. If we get something wrong, it is logged here with the date and what changed.</p>")
    blocks = "".join(f'<div class="std"><h2>{e(b["h"])}</h2>' + "".join(f"<p>{e(p)}</p>" for p in b["p"]) + "</div>" for b in st["sections"])
    tc = st.get("trailer_credits", [])  # trusted HTML from site.json (our own credit lines with licence links)
    trailer_html = ('<div class="std" id="trailer-credits"><h2>Channel trailer: credits</h2>'
                    '<p>Credits for the Fulcrum Brief channel trailer on YouTube.</p>'
                    + "".join(f"<p><b>{e(k)}:</b> {v}</p>" for k, v in tc) + "</div>") if tc else ""
    body = f'''<article>
  <span class="kicker">Standards &amp; corrections</span>
  <h1>How we check what we publish</h1>
  <p class="lead">{e(st["intro"])}</p>
  {blocks}
  {trailer_html}
  <div class="std" id="corrections"><h2>Corrections</h2>
    <p>{e(st["corrections_policy"])}</p>
    <p><a class="btn" href="mailto:{S["contact"]["email"]}?subject=Correction">Report an error</a></p>
    <h3>Corrections log</h3>{corr_html}</div>
</article>'''
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "name": "Standards & corrections", "url": S["url"] + "/standards/", "about": {"@id": S["url"] + "/#org"}},
        {"@type": "NewsMediaOrganization", "@id": S["url"] + "/#org", "name": "Fulcrum Brief", "url": S["url"],
         "correctionsPolicy": S["url"] + "/standards/#corrections", "verificationFactCheckingPolicy": S["url"] + "/standards/",
         "ethicsPolicy": S["url"] + "/standards/", "email": S["contact"]["email"]}]}
    return "/standards/", shell(S, "Standards & corrections | Fulcrum Brief", st["intro"], "/standards/", body, ld, S["url"] + "/og-cover.png")


PAGE_CSS = '''@font-face{font-family:"Barlow Condensed";font-weight:700;font-display:swap;src:url(/fonts/BarlowCondensed-Bold.ttf)}
@font-face{font-family:"Barlow Condensed";font-weight:600;font-display:swap;src:url(/fonts/BarlowCondensed-SemiBold.ttf)}
@font-face{font-family:"Barlow";font-weight:400;font-display:swap;src:url(/fonts/Barlow-Regular.ttf)}
@font-face{font-family:"Barlow";font-weight:500;font-display:swap;src:url(/fonts/Barlow-Medium.ttf)}
:root{--navy:#0B1622;--navy2:#0F1D2C;--slate:#1E3148;--amber:#F2A900;--white:#E8E6E1;--steel:#9FB0C3}
*{box-sizing:border-box}
body{margin:0;background:var(--navy);color:var(--white);font:400 17px/1.65 Barlow,system-ui,sans-serif}
a{color:var(--amber)}
.wrap{max-width:1120px;margin:0 auto;padding:0 20px}
nav{position:sticky;top:0;z-index:10;background:#0B1622;border-bottom:1px solid var(--slate)}
nav .wrap{display:flex;align-items:center;gap:22px;height:64px}
nav .brand{flex-shrink:0;white-space:nowrap;display:flex;align-items:center;gap:10px;text-decoration:none;color:var(--white);font:700 22px "Barlow Condensed",sans-serif;letter-spacing:.08em;text-transform:uppercase}
nav .brand img{width:30px;height:30px}
nav .brand b{color:var(--amber)}
nav .links{display:flex;gap:26px;margin-left:auto}
nav .links a{text-decoration:none;color:var(--steel);font:600 16px "Barlow Condensed",sans-serif;letter-spacing:.1em;text-transform:uppercase}
nav .links a:hover{color:var(--amber)}
.btn{display:inline-block;background:var(--amber);color:var(--navy);text-decoration:none;font:700 18px "Barlow Condensed",sans-serif;letter-spacing:.08em;text-transform:uppercase;padding:11px 24px;border-radius:999px;white-space:nowrap}
.btn.sub{display:inline-flex;flex-direction:column;align-items:center;line-height:1.05;padding:8px 26px}.btn.sub small{font:500 12px Barlow,sans-serif;letter-spacing:.03em;text-transform:none;opacity:.85;margin-top:3px}
.page{padding:34px 20px 20px}
.back{display:inline-block;margin-bottom:18px;color:var(--steel);text-decoration:none;font:600 15px "Barlow Condensed",sans-serif;letter-spacing:.1em;text-transform:uppercase}
.kicker{display:block;color:var(--amber);font:600 15px "Barlow Condensed",sans-serif;letter-spacing:.14em;text-transform:uppercase}
h1{font:700 clamp(36px,5vw,58px)/1.05 "Barlow Condensed",sans-serif;margin:8px 0 10px}
h2{font:700 28px "Barlow Condensed",sans-serif;letter-spacing:.06em;text-transform:uppercase;margin:34px 0 12px}
h3{font:700 22px "Barlow Condensed",sans-serif;margin:26px 0 8px}
h3 a{text-decoration:none;margin-right:8px}
.byline,.muted{color:var(--steel)}
.byline a{color:var(--white)}
.lead{color:var(--steel);font-size:20px;max-width:760px}
.player{position:relative;aspect-ratio:16/9;margin:22px 0 4px;border-radius:14px;overflow:hidden;background:#000;box-shadow:0 20px 60px rgba(0,0,0,.45)}
.player iframe{position:absolute;inset:0;width:100%;height:100%;border:0}
.cols{display:grid;grid-template-columns:1.6fr 1fr;gap:44px}
.cols p{max-width:72ch}
aside{position:sticky;top:84px;align-self:start;background:var(--navy2);border:1px solid var(--slate);border-radius:14px;padding:4px 22px 24px}
.chap{list-style:none;padding:0;margin:0 0 20px}
.chap a{display:flex;gap:12px;padding:7px 0;border-bottom:1px solid var(--slate);color:var(--white);text-decoration:none;font-size:16px}
.chap a:hover{color:var(--amber)}
.chap span{color:var(--amber);font:600 16px "Barlow Condensed",sans-serif;min-width:42px}
.tbl{overflow-x:auto;margin:10px 0 18px}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--slate);vertical-align:top}
th{color:var(--steel);font:600 14px "Barlow Condensed",sans-serif;letter-spacing:.1em;text-transform:uppercase}
.qa{margin:28px 0;padding:20px 24px;border-left:3px solid var(--amber);background:#1A2120}.qa h3{margin:14px 0 4px;font-size:1.05rem}.qa p{margin:0}
details summary{cursor:pointer;list-style:none}
details summary h2{display:inline-block}
details summary h2:after{content:" +";color:var(--amber)}
details[open] summary h2:after{content:" −"}
#transcript p{color:#cfd3d6;max-width:78ch}
.std{background:var(--navy2);border:1px solid var(--slate);border-radius:14px;padding:4px 26px 18px;margin:20px 0}
.std p{color:#cfd3d6;max-width:78ch}
footer{padding:40px 0 44px;color:var(--steel);font-size:14px;border-top:1px solid var(--slate);margin-top:50px}
footer .wrap{display:flex;justify-content:space-between;gap:20px;flex-wrap:wrap}
footer a{color:var(--steel)}
@media (max-width:980px){nav .links{display:none} nav .btn{margin-left:auto} .cols{grid-template-columns:1fr} aside{position:static}}
.share{margin-top:18px}.share h2{font-size:18px;margin:0 0 8px}.share a{display:inline-block;margin:0 8px 8px 0;padding:6px 12px;border:1px solid #9FB0C3;border-radius:999px;color:#E8E6E1;text-decoration:none;font-size:14px}.share a:hover{border-color:#F2A900;color:#F2A900}aside .btn{display:block;text-align:center;margin-top:10px}
.search{display:block;margin:18px 0}.search span{display:block;font-size:14px;color:#9FB0C3;margin-bottom:6px}.search input{width:100%;max-width:520px;padding:12px 14px;font-size:18px;background:#1E3148;color:#E8E6E1;border:1px solid #9FB0C3;border-radius:10px}.alist{list-style:none;padding:0}.alist li a{display:flex;gap:16px;padding:12px 0;border-bottom:1px solid #1E3148;text-decoration:none;color:inherit}.alist img{width:160px;height:90px;border-radius:6px;flex-shrink:0}.alist small{display:block;color:#9FB0C3}.alist b{display:block;font:700 22px/1.2 'Barlow Condensed',sans-serif;color:#E8E6E1}.alist em{display:block;font-style:normal;color:#9FB0C3;font-size:15px}.alist a:hover b{color:#F2A900}
.keep{border-top:3px solid #F2A900;margin:32px 0 8px;padding-top:6px}.keep p{margin:6px 0}
.listen{background:var(--navy2);border:1px solid var(--slate);border-radius:14px;padding:16px 22px;margin:22px 0}
.listen audio,.ep audio{width:100%;margin:10px 0 4px;display:block}
.listen-btns{display:flex;flex-wrap:wrap;gap:10px;margin-top:10px}
.btn.ghost{background:var(--navy);color:var(--amber);border:2px solid var(--amber);padding:8px 20px;font-size:16px}
.btn.ghost:hover{background:var(--amber);color:var(--navy)}
.small{font-size:15px}
.eps .ep{border-top:1px solid var(--slate);padding:14px 0}.eps .ep h3{margin:0 0 4px}.eps .ep h3 a{color:var(--white);text-decoration:none}.eps .ep h3 a:hover{color:var(--amber)}
'''
PAGE_CSS += NL_CSS  # newsletter box + end-of-page CTA (20 Dec 2026)


def write_news_sitemap(S, news):
    """Google News sitemap (3 Dec 2026): briefings published in the last 2 days (Google ignores older ones).
    An empty urlset is valid between releases."""
    import datetime as _d
    now = _d.datetime.now(_d.timezone.utc)
    rows = []
    for path, pub, title in news:
        if not pub:
            continue
        t = _d.datetime.fromisoformat(pub.replace("Z", "+00:00"))
        if t > now or now - t > _d.timedelta(days=2):
            continue
        rows.append(f"  <url><loc>{S['url']}{path}</loc><news:news><news:publication><news:name>Fulcrum Brief</news:name>"
                    f"<news:language>en</news:language></news:publication>"
                    f"<news:publication_date>{t.isoformat()}</news:publication_date>"
                    f"<news:title>{e(title)}</news:title></news:news></url>")
    open(os.path.join(HERE, "news-sitemap.xml"), "w", encoding="utf-8").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">\n' + "\n".join(rows) + "\n</urlset>\n")



def _eplen(ep):
    return f'<span class="muted small">{round(ep["seconds"] / 60)} min</span>' if ep.get("seconds") else ""


def podcast_page(S, eps, pages):
    titles = {slug_of(v["code"]): (c.get("title") or v["title"]) for v, c in pages}
    order = sorted(eps.items(), key=lambda kv: __import__("email.utils").utils.parsedate_to_datetime(kv[1]["pub"]) if kv[1]["pub"] else 0, reverse=True)
    items = "".join(
        f'<div class="ep"><h3><a href="/briefing/{s_}/">{e(titles.get(s_) or ep["title"])}</a></h3>'
        f'{_eplen(ep)}'
        f'<audio controls preload="none" src="{e(ep.get("play") or ep["mp3"])}" data-goatcounter-click="pod-play-{s_}"></audio></div>'
        for s_, ep in order)
    body = f'''<article>
  <span class="kicker">Podcast</span>
  <h1>Fulcrum Brief, the audio edition</h1>
  <p>Every briefing as an audio episode, read by {e(S["host"]["name"])}: the war, the clock, and what it means for your household. Free on Spotify and Apple Podcasts, or play any episode right here.</p>
  <div class="listen-btns">{listen_buttons("podcast-page").split('<a class="btn ghost" href="/podcast/"')[0]}<a class="btn ghost" href="/podcast.xml" data-goatcounter-click="pod-rss">RSS feed</a></div>
  <section class="eps">{items}</section>
</article>'''
    ld = {"@context": "https://schema.org", "@type": "PodcastSeries", "name": "Fulcrum Brief", "url": S["url"] + "/podcast/",
          "webFeed": S["url"] + "/podcast.xml", "sameAs": [SPOTIFY, APPLE], "author": {"@id": S["url"] + "/#host"}}
    return "/podcast/", shell(S, "Fulcrum Brief Podcast: the audio edition | Fulcrum Brief",
                              "Every Fulcrum Brief briefing as an audio episode, read by the host. Free on Spotify and Apple Podcasts.",
                              "/podcast/", body, ld, S["url"] + "/img/podcast-cover.jpg")

# Host privacy (CLAUDE.md: "based in Eastern Europe" / "on NATO's eastern flank" only; never the country or "Black Sea region").
# Spoken lines in old transcripts are rewritten here so no page, feed or llms.txt ever shows them.
PRIVATE = [
    ("I'm asking from Bulgaria, on NATO's eastern edge.", "I'm asking from NATO's eastern flank."),
    ("I live in Bulgaria, on NATO's Black Sea region on NATO's flank.", "I live on NATO's eastern flank."),
    ("from the Black Sea region, where I live.", "from NATO's eastern flank, where I live."),
]


# Internal production notes that leaked from SOURCES.md / transcripts into public pages (Muse site audit 8 Dec 2026).
CLEAN = [
    (r'<p class="muted">[^<]*Bulgarian time</p>\s*', ''),
    (r'\s*A new tracker was due on Mon 16 Nov; re-check it before publishing\.', ''),
    (r'Labels follow the research file: ', 'Labels: '),
    (r'\s*The full fact base, with labels \(VERIFIED / SINGLE-SOURCE\), is in \.', ''),
    (r'This file lists every claim', 'This page lists every claim'),
    (r'; not named on air, flagged in the metadata', '; not named on air'),
    (r'Listen to the first sentence again\. again\.', 'Listen to the first sentence again.'),
    (r'the research file', 'our research notes'),
    (r'\(via research file\)', '(our research notes)'),
]


def private(t):
    for a, b in PRIVATE:
        t = t.replace(a, b).replace(a.replace("'", "&#x27;"), b.replace("'", "&#x27;"))
    for a, b in CLEAN:
        t = re.sub(a, b, t)
    return t



def newsletter_page(S):
    """/newsletter/: the address every video description and spoken line points to (host OK 20 Dec 2026, via main)."""
    url = S["url"] + "/newsletter/"
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": f"{NL_NAME} | Fulcrum Brief", "url": url,
          "description": NL_LINE,
          "publisher": {"@id": S["url"] + "/#org"}, "isPartOf": {"@id": S["url"] + "/#website"}}
    body = f"""<style>.nlpage{{max-width:640px;margin:20px auto 0;text-align:left}}.nlpage h1{{font:700 clamp(40px,6vw,60px)/1.05 'Barlow Condensed',sans-serif;text-transform:uppercase;margin:8px 0 14px}}
.nlpage .lead{{color:#E8E6E1;font-size:22px;line-height:1.35;margin:0 0 14px}}.nlpage ul{{color:#E8E6E1;font-size:18px;line-height:1.5;padding-left:20px;margin:0 0 6px}}.nlpage .nl{{max-width:none;border-left-color:#F2A900}}
.nlpage .nl-k,.nlpage .nl p{{display:none}}.nlpage .nl{{padding-top:16px}}.nlpage .yt{{margin-top:26px;color:#9FB0C3;font-size:15px}}.nlpage .yt .btn{{margin-top:8px}}</style>
<div class="nlpage">
<span class="kicker">Fulcrum Brief · Newsletter</span>
<h1>{e(NL_NAME)}</h1>
<p class="lead">{e(NL_HOOK)}</p>
<ul>
{f"<li><b>{e(CHECKLIST_OFFER)}</b>, one page, in your welcome email.</li>" if CHECKLIST_OFFER_ON else ""}
<li>What happened this week, where I think it goes next, and one five-minute thing worth doing at home.</li>
<li>It's an email, not a web page. You won't find it anywhere else.</li>
<li>Signed by me, not a newsroom. Hit reply and it reaches me. Free, and you can unsubscribe any time.</li>
</ul>
{newsletter_box("newsletter-page", view_ev="newsletter-page-signup-view", click_ev="newsletter-page-signup-click")}
<p class="yt">Rather watch? New full briefings every Mon, Wed and Fri at 3 PM ET.<br>
<a class="btn sub" href="https://www.youtube.com/@FulcrumBrief?sub_confirmation=1" target="_blank" rel="noopener" data-goatcounter-click="yt-sub-newsletter-page">Subscribe on YouTube<small>It's free</small></a></p>
<p class="muted" style="margin-top:22px"><a href="/briefings/">All briefings</a> · <a href="/news/">Newsroom</a> · <a href="/podcast/">Podcast</a> · <a href="/standards/">How we check our facts</a></p>
</div>"""
    return "/newsletter/", shell(S, f"{NL_NAME} | Fulcrum Brief",
                                 NL_LINE,
                                 "/newsletter/", body, ld, S["url"] + "/og-image.png")


def press_page(S, pages):
    """/press/ (host OK 8 Dec 2026): who we are, approved bio + photo, how we work, logos, contact. Only material already public."""
    n = len(pages)
    mail = S["contact"]["email"]
    facts = [("Format", "Hour-by-hour war scenarios and explainers, about 12 minutes, with maps and sourced numbers"),
             ("Coverage", "Wars and conflicts worldwide, and what they mean for ordinary households in the US, UK, Canada, Australia and Europe"),
             ("Started", "8 November 2026"),
             ("Published", f"{n} full briefings so far, several new ones every week"),
             ("Where", "YouTube, the podcast (Spotify, Apple Podcasts), fulcrumbrief.com and social media")]
    rows = "".join(f"<tr><th>{e(a)}</th><td>{e(b)}</td></tr>" for a, b in facts)
    how = ["Every claim, quote and number is shown with its named source, on screen and on the video's briefing page.",
           "Claims rest on two independent sources or a primary source; one-source claims are labelled as such.",
           "Scenarios are labelled as scenarios: analysis, not predictions.",
           "Quotes are shown word for word, in the language they were said in, with a faithful translation.",
           "Mistakes are corrected in public, in a dated corrections log.",
           "No casualties or graphic combat footage. No sponsors at the moment; any future sponsorship will be disclosed."]
    dl = [("/press/fulcrum-brief-logo-for-dark-bg.png", "Logo for dark backgrounds (PNG)"),
          ("/press/fulcrum-brief-logo-for-light-bg.png", "Logo for light backgrounds (PNG)"),
          ("/press/fulcrum-brief-mark-for-dark-bg.svg", "Globe mark for dark backgrounds (SVG)"),
          ("/press/fulcrum-brief-mark-for-light-bg.svg", "Globe mark for light backgrounds (SVG)"),
          ("/img/host.webp", f"Photo of {S['host']['name']} (WebP)")]
    body = f'''<article class="press">
  <span class="kicker">Press</span>
  <h1>Fulcrum Brief: press and partners</h1>
  <p>{e(S["description"])}</p>
  <div class="tbl"><table><tbody>{rows}</tbody></table></div>
  <div class="cols">
    <div>
      <h2>The host</h2>
      {"".join(f"<p>{e(x)}</p>" for x in S["host"]["bio"])}
    </div>
    <aside><img src="/img/host.webp" alt="{e(S['host']['name'])}" width="313" height="562" loading="lazy" style="max-width:100%;height:auto"></aside>
  </div>
  <h2>How we work</h2>
  <ul>{"".join(f"<li>{e(x)}</li>" for x in how)}</ul>
  <p>The full rules and the corrections log: <a href="/standards/">Standards &amp; corrections</a>.</p>
  <h2>Logos and photo</h2>
  <p>Free to use when writing about Fulcrum Brief. Please don't change the colours or crop the logo.</p>
  <ul>{"".join(f'<li><a href="{u}" download data-goatcounter-click="press-dl">{e(t)}</a></li>' for u, t in dl)}</ul>
  <h2>Contact</h2>
  <p>Interviews, podcast guest spots, quotes and partnerships: <a href="mailto:{mail}" data-goatcounter-click="press-mail">{mail}</a>.</p>
</article>'''
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "AboutPage", "name": "Fulcrum Brief: press and partners", "url": S["url"] + "/press/", "about": {"@id": S["url"] + "/#org"}},
        {"@type": "NewsMediaOrganization", "@id": S["url"] + "/#org", "name": "Fulcrum Brief", "url": S["url"], "logo": S["url"] + "/logo.png",
         "email": mail, "foundingDate": "2026-11-08", "sameAs": [x["url"] for x in S["profiles"]]}]}
    return "/press/", shell(S, "Press and partners | Fulcrum Brief", "Who Fulcrum Brief is, how we work, the host, logos and press contact.",
                            "/press/", body, ld, S["url"] + "/og-cover.png")



def archive_page(S, pages):
    """/briefings/ (Muse browser check 8 Dec 2026): every briefing in one list, newest first, with a search filter."""
    rows = []
    for v, c in pages:
        title = c.get("title") or v["title"]
        mins = (c.get("seconds") or 0) // 60
        rows.append(f'''<li data-q="{e((title + " " + v.get("blurb", "")).lower())}"><a href="/briefing/{slug_of(v["code"])}/" data-goatcounter-click="archive-{slug_of(v["code"])}">
      <img src="https://i.ytimg.com/vi/{v["id"]}/mqdefault.jpg" alt="{e(title)}" width="160" height="90" loading="lazy">
      <span><small>{e(v.get("date", ""))}{f" · {mins} min" if mins else ""}</small><b>{e(title)}</b><em>{e(v.get("blurb", ""))}</em></span></a></li>''')
    body = f'''<article class="archive">
  <span class="kicker">Archive</span>
  <h1>All briefings</h1>
  <p class="muted">Every full Fulcrum Brief video with its sources, chapters, transcript and audio edition. Newest first.</p>
  <label class="search"><span>Search the briefings</span><input type="search" id="q" placeholder="Try: Iran, Taiwan, power grid, oil" autocomplete="off"></label>
  <ol class="alist" id="alist">{"".join(rows)}</ol>
  <p class="muted" id="none" hidden>No briefing matches that yet.</p>
</article>
<script>
(function(){{var q=document.getElementById("q"),li=[].slice.call(document.querySelectorAll("#alist li")),n=document.getElementById("none");
q.addEventListener("input",function(){{var w=q.value.toLowerCase().trim().split(/\s+/),k=0;li.forEach(function(x){{var ok=w.every(function(t){{return x.dataset.q.indexOf(t)>-1}});x.hidden=!ok;if(ok)k++}});n.hidden=k>0;}});}})();
</script>'''
    items = [{"@type": "ListItem", "position": i + 1, "url": S["url"] + f"/briefing/{slug_of(v['code'])}/", "name": c.get("title") or v["title"]}
             for i, (v, c) in enumerate(pages)]
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "All briefings · Fulcrum Brief", "url": S["url"] + "/briefings/",
          "publisher": {"@id": S["url"] + "/#org"}, "mainEntity": {"@type": "ItemList", "itemListElement": items}}
    return "/briefings/", shell(S, "All briefings | Fulcrum Brief", "Every Fulcrum Brief briefing in one list: war scenarios and explainers with sources, transcripts and audio.",
                                "/briefings/", body, ld, S["url"] + "/og-cover.png")


def build_all(S):
    pages = gather(S)
    global EPS
    EPS = podcast_eps()
    open(os.path.join(HERE, "page.css"), "w", encoding="utf-8").write(PAGE_CSS)
    written, links, news = [], {}, []
    changed = content_dates(pages)
    for v, c in pages:
        path, page = briefing_page(S, v, c)
        out = os.path.join(HERE, path.strip("/").replace("/", os.sep))
        os.makedirs(out, exist_ok=True)
        open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(private(page))
        written.append((path, max((c.get("published") or "")[:10], changed[slug_of(v["code"])])))
        news.append((path, c.get("published") or "", c.get("title") or ""))
        links[v["id"]] = path
    path, page = standards_page(S)
    os.makedirs(os.path.join(HERE, "standards"), exist_ok=True)
    open(os.path.join(HERE, "standards", "index.html"), "w", encoding="utf-8").write(page)
    path, page = podcast_page(S, EPS, pages)
    os.makedirs(os.path.join(HERE, "podcast"), exist_ok=True)
    open(os.path.join(HERE, "podcast", "index.html"), "w", encoding="utf-8").write(page)
    path, page = archive_page(S, pages)
    os.makedirs(os.path.join(HERE, "briefings"), exist_ok=True)
    open(os.path.join(HERE, "briefings", "index.html"), "w", encoding="utf-8").write(page)
    path, page = press_page(S, pages)
    os.makedirs(os.path.join(HERE, "press"), exist_ok=True)
    open(os.path.join(HERE, "press", "index.html"), "w", encoding="utf-8").write(page)
    path, page = newsletter_page(S)
    os.makedirs(os.path.join(HERE, "newsletter"), exist_ok=True)
    open(os.path.join(HERE, "newsletter", "index.html"), "w", encoding="utf-8").write(page)
    urls = [("/", ""), ("/newsletter/", ""), ("/standards/", ""), ("/podcast/", ""), ("/press/", ""), ("/briefings/", "")] + written
    sm = "\n".join(f"  <url><loc>{S['url']}{p}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</url>" for p, d in urls)
    open(os.path.join(HERE, "sitemap.xml"), "w", encoding="utf-8").write(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sm}\n</urlset>\n')
    open(os.path.join(HERE, "robots.txt"), "w", encoding="utf-8").write(f"User-agent: *\nAllow: /\nSitemap: {S['url']}/sitemap.xml\nSitemap: {S['url']}/news-sitemap.xml\n")
    write_news_sitemap(S, news)
    open(os.path.join(HERE, "llms.txt"), "w", encoding="utf-8").write(private(llms_txt(S, pages)))
    print(f"briefings: {len(written)} briefing pages, standards page, sitemap ({len(urls)} urls)")
    return links


import hashlib as _hl  # noqa: E402
CSSV = _hl.md5(PAGE_CSS.encode("utf-8")).hexdigest()[:8]  # cache-buster for /page.css
