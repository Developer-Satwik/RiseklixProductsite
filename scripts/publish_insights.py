#!/usr/bin/env python3
"""Render reviewed editorial JSON to the Netlify publishing tree. Pass exact JSON paths."""
import argparse
import datetime as dt
import html
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
BASE = "https://riseklix.com"
TEMPLATE = PUBLIC / "resources/board-ai-visibility-report-example/index.html"
SITEMAP = PUBLIC / "sitemap.xml"
HUB = PUBLIC / "resources/index.html"
TOPICS = {"ai":"AI visibility", "audit":"Audits and checklists", "measure":"Measurement and reporting",
          "buy":"Buying and pricing", "content":"Content and social", "market":"Market research", "industry":"By industry"}
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
WORDS = r"\b[\w]+(?:[’'-][\w]+)*\b"
CSS = r'<script type="application/ld\+json">([\s\S]*?)</script>'

def esc(s):
    return html.escape(str(s), quote=True)

def serialize_schema(graph):
    return '<script type="application/ld+json">'+json.dumps(graph, ensure_ascii=False).replace('<',r'\u003c')+'</script>'

def plain(s):
    return html.unescape(re.sub(r'<[^>]+>', ' ', s))

class Body(HTMLParser):
    allowed = {
        "p", "h2", "h3", "a", "strong", "b", "em", "i", "ul", "ol", "li",
        "table", "caption", "thead", "tbody", "tr", "th", "td", "blockquote",
        "pre", "code", "span", "div", "dl", "dt", "dd", "br", "wbr", "sup", "small"
    }
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.data = []
        self.stack = []
    def handle_data(self, data):
        self.data.append(data)
    def handle_starttag(self, tag, attrs):
        if tag not in self.allowed:
            raise ValueError(f"Unexpected HTML element: {tag}")
        for key, value in attrs:
            if key == "href" and tag == "a":
                if not value or not (value.startswith(("https://", "#")) or (value.startswith("/") and not value.startswith("//"))):
                    raise ValueError(f"Unexpected link: {value}")
                self.links.append(value)
            elif key not in {"scope", "colspan", "rowspan", "class", "rel", "title", "id"}:
                raise ValueError(f"Unexpected attribute: {tag}/{key}")
        if tag not in {"br", "wbr"}:
            self.stack.append(tag)
    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in {"br", "wbr"}:
            self.handle_endtag(tag)
    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError(f"Mismatched closing element: {tag}")

def read_item(path):
    a = json.loads(Path(path).read_text())
    if not SLUG.fullmatch(a["slug"]) or Path(path).stem != a["slug"]:
        raise ValueError("Bad or mismatched slug")
    if a["topic"] == "markets":
        a["topic"] = "market"
    if a["topic"] not in TOPICS:
        raise ValueError(f"Invalid topic {a['topic']}")
    for k in ["published","modified"]:
        dt.date.fromisoformat(a[k])
    if a["modified"] < a["published"]:
        raise ValueError("Date order")
    for k in ["title","desc","h1","lede","body","eyebrow"]:
        if not a[k].strip():
            raise ValueError(f"Missing {k}")
    body = Body()
    body.feed(a["body"])
    body.close()
    if body.stack:
        raise ValueError(f"Unclosed element: {body.stack[-1]}")
    if len({urlsplit(u).netloc for u in body.links if u.startswith("https://")}) == 0:
        raise ValueError("Add primary source links")
    a["words"] = len(re.findall(WORDS, " ".join(body.data)))
    if a["words"] < 2000:
        raise ValueError(f"Article body only {a['words']} words")
    a["links"] = body.links
    return a

def read_time(a):
    return f'{math.ceil((a["words"] + len(re.findall(WORDS,a["lede"])))/225)} min read'

def fmt(s):
    d=dt.date.fromisoformat(s)
    return f"{d.day} {d:%B %Y}"

def card(a):
    u = f'/resources/{a["slug"]}/'
    topic = TOPICS[a["topic"]]
    search = ' '.join([a[k] for k in ("title","desc","h1")] + [topic,a['slug'].replace('-',' ')]).lower()
    return f'<a class="card new" href="{u}" data-topic="{a["topic"]}" data-search="{esc(search)}"><span class="k">{esc(topic)}</span><b>{esc(a["title"])}</b><span class="d">{esc(a["desc"])}</span><span class="m"><span>{read_time(a)}</span><time datetime="{a["modified"]}">{fmt(a["modified"])}</time></span></a>'

def replace(s, pattern, value):
    s, n = re.subn(pattern, lambda _:value, s, count=1, flags=re.S)
    if n != 1:
        raise ValueError(f"Template marker missing {pattern}")
    return s

def render(a, template, known, fallback_cards):
    url = BASE + f'/resources/{a["slug"]}/'
    p = template
    head, rest = p.split("</head>",1)
    head = replace(head,r'<title>[^<]+</title>', f'<title>{esc(a["title"])} | Riseklix</title>')
    for marker,k in [('name="description"','desc'),('property="og:title"','title'),
                     ('property="og:description"','desc'),('name="twitter:title"','title'),
                     ('name="twitter:description"','desc')]:
        head = replace(head,fr'<meta {marker} content="[^"]*">',f'<meta {marker} content="{esc(a[k])}">')
    head = replace(head,r'<link rel="canonical" href="[^"]+">',f'<link rel="canonical" href="{url}">')
    head = replace(head,r'<meta property="og:url" content="[^"]+">',f'<meta property="og:url" content="{url}">')
    old = json.loads(re.search(CSS,head).group(1))
    article, crumbs = old["@graph"][:2]
    assert article["@type"] == "Article" and crumbs["@type"] == "BreadcrumbList"
    article.update(headline=a["h1"],description=a["desc"],datePublished=a["published"],dateModified=a["modified"],mainEntityOfPage=url)
    crumbs["itemListElement"][-1].update(name=a["title"],item=url)
    head = replace(head,CSS,serialize_schema({"@context":"https://schema.org","@graph":[article,crumbs]}))
    prefix, main = rest.split('<main id="main">',1)
    _, suffix = main.split('</main>',1)
    count = {}
    toc = []
    def heading(match):
        title=match.group(1)
        clean=plain(title).lower()
        slug=re.sub(r'[^a-z0-9]+','-',clean).strip("-")[:70].rstrip("-") or 'section'
        count[slug]=count.get(slug,0)+1
        ident=slug if count[slug] == 1 else f"{slug}-{count[slug]}"
        toc.append(f'<li><a href="#{ident}">{esc(plain(title))}</a></li>')
        return f'<h2 id="{ident}">{title}</h2>'
    body=re.sub(r'<h2(?: id="[^"]*")?>(.*?)</h2>',heading,a["body"],flags=re.S)
    # Tables that are not already in the site's responsive table wrapper
    # scroll within the article rather than stretching the entire viewport.
    body=re.sub(r'(?<!<div class="twrap">)(?<!<div class="twrap stack">)(<table(?:\s[^>]*)?>.*?</table>)',
                lambda m: '<div class="twrap" tabindex="0" role="region" aria-label="Scrollable table">'+m[1]+'</div>',
                body, flags=re.S)
    if not 3 <= len(toc) <= 15:
        raise ValueError(f"Article should have 3–15 distinct H2 sections, found {len(toc)}")
    facts=''.join(f'<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>' for k,v in a.get("facts",[]))
    trail = f'<nav class="crumbs" aria-label="Breadcrumb"><a href="/">Home</a><span>/</span><a href="/resources/">Insights</a><span>/</span><a href="/resources/#{a["topic"]}">{TOPICS[a["topic"]]}</a></nav>'
    chosen=[]
    for slug in a.get("related",[])+[urlsplit(x).path.strip('/').split('/')[-1] for x in a["links"] if x.startswith("/resources/")]:
        if slug != a["slug"] and slug not in chosen and (slug in known or slug in fallback_cards):
            chosen.append(slug)
    related = ''.join(card(known[x]) if x in known else fallback_cards[x] for x in chosen[:3])
    next_steps={
        "market": ("Deciding whether a market is worth pursuing?", "/market-research/", "See market research"),
        "measure": ("Want help measuring one buyer decision?", "/ai-discovery-study/", "See the AI Discovery Study"),
        "audit": ("Want an independent check before making changes?", "/ai-discovery-study/", "See the AI Discovery Study"),
    }
    label,link,button=next_steps.get(a["topic"],next_steps["measure"])
    if "cta" in a:
        custom = a["cta"]
        if not isinstance(custom, list) or len(custom) != 3 or not all(isinstance(x, str) and x.strip() for x in custom):
            raise ValueError("CTA requires a heading, a local route, and a button label")
        label, link, button = custom
        route = urlsplit(link)
        if not link.startswith("/") or link.startswith("//") or route.query or route.fragment or not (PUBLIC / route.path.lstrip("/") / "index.html").is_file() or ".." in route.path.split("/"):
            raise ValueError(f"Missing or invalid CTA route: {link}")
    label,link,button=esc(label),esc(link),esc(button)
    inner=f'''
<header class="a-hero"><div class="wrap">{trail}
<p class="eyebrow">{esc(a["eyebrow"])}</p>
<h1>{esc(a["h1"])}</h1>
<p class="lede">{esc(a["lede"])}</p>
<div class="byline"><span>By <a href="/authors/satwik-kumar/">Satwik Kumar</a></span><span>Updated {fmt(a["modified"])}</span><span>{read_time(a)}</span></div>
<dl class="facts">{facts}</dl>
</div></header>
<div class="a-body"><div class="wrap a-grid">
<aside class="toc" aria-label="On this page"><h2>On this page</h2><ol>{''.join(toc)}</ol></aside>
<article class="prose">
{body}
</article>
</div></div>
<section class="a-cta"><div class="wrap"><p class="eyebrow">Next step</p><h2>{label}</h2>
<div class="btns"><a class="btn btn-main" href="{link}">{button}</a><a class="btn" href="/resources/">More insights</a></div></div></section>
''' + (f'<section class="related"><div class="wrap"><h2>Keep reading</h2><div class="cards">{related}</div></div></section>\n' if related else '')
    return head + '</head>' + prefix + '<main id="main">' + inner + '</main>' + suffix

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files",nargs="+")
    parser.add_argument("--check",action="store_true",help="validate and preview changes without writing")
    args=parser.parse_args()
    items=[read_item(f) for f in args.files]
    known={a["slug"]:a for a in items}
    if len(known)!=len(items):
        raise ValueError("Duplicate article slug")
    template=TEMPLATE.read_text()
    hub=HUB.read_text()
    sitemap=SITEMAP.read_text()
    hub_match=re.search(r'<div class="cards" id="hub-cards">(.*?)</div>\s*<p class="empty"',hub, re.S)
    if hub_match is None:
        raise ValueError("Archive card list missing")
    chunk=hub_match.group(1)
    card_matches=list(re.finditer(r'<a\b[^>]*href="/resources/([a-z0-9-]+)/"[^>]*>.*?</a>',chunk,re.S))
    fallback = {m.group(1):m.group(0) for m in card_matches}
    old_cards=chunk
    existing=len(card_matches)
    if existing != len(fallback):
        raise ValueError("Duplicate existing archive card")
    delta=0
    files={}
    for a in items:
        path=PUBLIC / "resources" / a["slug"] / "index.html"
        loc=f'{BASE}/resources/{a["slug"]}/'
        if path.exists() and a["slug"] not in fallback:
            raise ValueError(f"Previously unwired article: {a['slug']}")
        for l in a["links"]:
            path_only=urlsplit(l).path
            if l.startswith("/") and not (PUBLIC / path_only.lstrip("/")).exists() and path_only.strip("/").split("/")[-1] not in known:
                raise ValueError(f"Missing local link from {a['slug']}: {l}")
        files[path]=render(a,template,known,fallback)
        if a["slug"] in fallback:
            old_cards=old_cards.replace(fallback[a["slug"]],"",1)
        else:
            delta+=1
        entry=f'  <url><loc>{loc}</loc><lastmod>{a["modified"]}</lastmod></url>\n'
        patro=rf'  <url><loc>{re.escape(loc)}</loc>.*?</url>\n'
        if re.search(patro,sitemap):
            sitemap=replace(sitemap,patro,entry)
        else:
            sitemap=sitemap.replace('</urlset>',entry+'</urlset>',1)
        print(f'{a["slug"]}: {a["words"]} body words, {read_time(a)}, {len(a["links"])} links')
    hub=hub[:hub_match.start(1)]+''.join(map(card,items))+old_cards+hub[hub_match.end(1):]
    hub,n=re.subn(r'(id="hub-count" role="status">)\d+( articles<)',lambda m:m[1]+str(existing+delta)+m[2],hub,count=1)
    if n!=1:
        raise ValueError("Archive count missing")
    sitemap=re.sub(r'(<loc>https://riseklix.com/resources/</loc><lastmod>)[^<]+',lambda m:m[1]+max(a["modified"] for a in items),sitemap,count=1)
    files[HUB]=hub
    files[SITEMAP]=sitemap
    for path,content in files.items():
        if not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
    print(f'Archive: {existing + delta} articles. {"Validated" if args.check else "Wrote"} {len(files)} files.')

if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError) as e:
        sys.exit(str(e))
