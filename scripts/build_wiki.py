#!/usr/bin/env python3
"""Generate the static wiki from article_data/ + lineages.jsonl.

Deterministic, no LLM. Output (wiki/, gitignored — regenerable):
  index.html                      front page, corpus stats
  style.css
  l/<A>/<KEY>.html                lineage pages: per-edition timeline, events,
                                  variants, reprint/revised verdicts (bottom-k
                                  shingle Jaccard between consecutive versions)
  a/<EB>/<identifier>/<line>.html article pages: full text, provenance,
                                  prev/next in volume, lineage backlink,
                                  cross-refs linked to lineages
  ix/az-<A>.html                  A-Z lineage indexes
  ix/new-<EB>.html                topics first appearing in an edition
  ix/dropped.html                 topics dropped (with last edition)
  ix/changed.html                 most-rewritten full-run topics
  ix/treatises.html               treatise-scale texts by edition
  ix/fullrun.html                 topics present in all 8 main editions

Pagefind-ready: article/lineage pages carry data-pagefind-body and
data-pagefind-filter attributes; run `npx pagefind --site wiki` before deploy.

Run: python3 scripts/build_wiki.py [--article-dir article_data]
     [--lineages lineages.jsonl] [--out wiki] [--only EB.x,...]
"""
import argparse
import html
import json
import re
import struct
import unicodedata
import zlib
from collections import defaultdict
from pathlib import Path

import site_design

EDITION_ORDER = ["EB.1", "EB.4", "EB.5", "EB.7", "EB.9", "EB.10", "EB.11",
                 "EB.12", "EB.15", "EB.16"]
EDITION_LABEL = {
    "EB.1": "1st ed. (1771)", "EB.4": "2nd ed. (1778–83)", "EB.5": "3rd ed. (1797)",
    "EB.7": "Suppl. 3rd (1801)", "EB.9": "4th ed. (1810)", "EB.10": "5th ed. (1815)",
    "EB.11": "6th ed. (1823)", "EB.12": "Suppl. 4–6th (1824)",
    "EB.15": "7th ed. (1842)", "EB.16": "8th ed. (1853–60)",
}
# first publication year per edition-unit (JSON-LD datePublished)
EDITION_YEAR = {eb: re.search(r"\d{4}", lbl).group(0)
                for eb, lbl in EDITION_LABEL.items()}
MAIN_EDITIONS = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]
ORD = {eb: i for i, eb in enumerate(EDITION_ORDER)}
K = 256  # bottom-k sketch size

# --deploy: the site is split across five GitHub Pages repos — Pages FAILS the
# build ("Page build failed") once a published site passes ~1GB, and each
# repo's Pagefind index adds ~0.8x its HTML, so article repos must stay under
# ~450MB of HTML. Cross-repo links become
# absolute; links within a repo stay relative so each repo also browses locally.
# canonical custom domain: github.io URLs 301-redirect here, and the redirect
# breaks Pagefind's cross-site index merging and (in some browsers) CORS font
# loading — so bake the canonical host into every cross-repo URL.
SITE_WIKI = "https://jimclifford.ca/britannica-wiki"
SITE_ARTICLES = {
    "EB.1": "https://jimclifford.ca/britannica-articles-1",
    "EB.4": "https://jimclifford.ca/britannica-articles-1",
    "EB.5": "https://jimclifford.ca/britannica-articles-1",
    "EB.7": "https://jimclifford.ca/britannica-articles-1",
    "EB.9": "https://jimclifford.ca/britannica-articles-3",
    "EB.10": "https://jimclifford.ca/britannica-articles-2",
    "EB.11": "https://jimclifford.ca/britannica-articles-2",
    "EB.12": "https://jimclifford.ca/britannica-articles-3",
    "EB.15": "https://jimclifford.ca/britannica-articles-4",
    "EB.16": "https://jimclifford.ca/britannica-articles-4",
}
DEPLOY = False  # set by --deploy

# Editions after the 8th, switched on by --later. Codes are ED<n>, not EB.<n>:
# EB.9 and EB.11 are shelfmarks for the 4th and 6th editions.
LATER = {
    "ED11": {"label": "11th ed. (1910–11)", "short": "11th", "year": "1910",
             "site": "https://jimclifford.ca/britannica-articles-5"},
}
LATER_ON = []
LATER_CSS = """
.notice{border-left:3px solid #B98A2E;padding:.4rem .8rem;margin:.8rem 0;font-size:.92rem}
.article-body img.fig{max-width:100%;height:auto}
.article-body img.glyph{max-height:5em;vertical-align:middle}
.article-body table{display:block;max-width:100%;overflow-x:auto;border-collapse:collapse}
.article-body td,.article-body th{padding:.15rem .5rem;vertical-align:top}
.article-body math[display=block]{overflow-x:auto;overflow-y:hidden;max-width:100%}
.article-body .footnotes{font-size:.9rem}
.article-body h2,.article-body h3{font-size:1.05rem;margin:1.2rem 0 .3rem}
"""
NUM = {8: "eight", 9: "nine", 10: "ten", 11: "eleven"}


def enable_later(codes):
    for eb in codes:
        d = LATER[eb]
        ORD[eb] = len(ORD)
        EDITION_ORDER.append(eb)
        MAIN_EDITIONS.append(eb)
        EDITION_LABEL[eb], ED_SHORT[eb] = d["label"], d["short"]
        EDITION_YEAR[eb], SITE_ARTICLES[eb] = d["year"], d["site"]
        LATER_ON.append(eb)


def span():
    return "1771–1911" if LATER_ON else "1771–1860"


def norm_headword(s: str) -> str:
    s = (s or "").upper()
    s = s.replace("Æ", "AE").replace("Œ", "OE").replace("ß", "SS")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


def sketch(text: str) -> bytes:
    """Bottom-k sketch of 3-gram word shingles (crc32, sorted). Calibration on
    known pairs: identical print (OCR noise only) J≈0.95; stereotype reprint
    with light touch-ups J≈0.96-0.98; genuine revision/rewrite J≈0-0.1 — the
    corpus is bimodal (reprint vs rewrite), which is itself the finding."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    if len(words) < 3:
        return b""
    hs = set()
    for i in range(len(words) - 2):
        hs.add(zlib.crc32(" ".join(words[i:i + 3]).encode()) & 0xFFFFFFFF)
    smallest = sorted(hs)[:K]
    return struct.pack(f"<{len(smallest)}I", *smallest)


def jaccard(a: bytes, b: bytes):
    if not a or not b:
        return None
    sa = struct.unpack(f"<{len(a)//4}I", a)
    sb = struct.unpack(f"<{len(b)//4}I", b)
    k = min(len(sa), len(sb), K)
    union = sorted(set(sa) | set(sb))[:k]
    if not union:
        return None
    inter = sum(1 for h in union if h in set(sa) and h in set(sb))
    return inter / len(union)


def verdict(j):
    if j is None:
        return ""
    if j >= 0.9:
        return "reprint"
    if j >= 0.6:
        return "revised"
    if j >= 0.2:
        return "substantially revised"
    return "rewritten"


VCLASS = {"reprint": "reprint", "revised": "revised",
          "substantially revised": "subst", "rewritten": "rewritten"}
ED_SHORT = {"EB.1": "1st", "EB.4": "2nd", "EB.5": "3rd", "EB.9": "4th",
            "EB.10": "5th", "EB.11": "6th", "EB.15": "7th", "EB.16": "8th",
            "EB.7": "S1801", "EB.12": "S1824"}


def strip_html(chars_by_ed, vclass_by_ed, redirect_eds, small=False, labels=False):
    """The edition strip: one cell per main edition; height = log article size,
    colour = transition verdict, dashed = redirect-only, empty = absent."""
    import math
    vals = [c for eb, c in chars_by_ed.items() if eb in MAIN_EDITIONS and c and c >= 40]
    maxlog = max((math.log10(max(vals)) if vals else 1), 1)
    cells = []
    for eb in MAIN_EDITIONS:
        c = chars_by_ed.get(eb)
        red = " redir" if eb in redirect_eds else ""
        if not c or c < 40:
            tip = "" if small else f' data-ed="{ED_SHORT[eb]}: {"redirect" if red else "absent"}"'
            cells.append(f'<span class="c v-none{red}"{tip}></span>')
            continue
        h = max(8, round(100 * math.log10(c) / maxlog))
        v = vclass_by_ed.get(eb, "first")
        tip = "" if small else f' data-ed="{ED_SHORT[eb]}: {c:,} chars"'
        cells.append(f'<span class="c v-{v}{red}"{tip}><i style="height:{h}%"></i></span>')
    out = f'<span class="strip{" small" if small else ""}">' + "".join(cells) + "</span>"
    if labels:
        out += ('<div class="striplabels">'
                + "".join(f"<span>{ED_SHORT[eb]}</span>" for eb in MAIN_EDITIONS) + "</div>")
    return out


# in-text linking: proper-name tokens -> lineage pages (build_gazetteer.py).
# First occurrence per article only; never the article's own headword.
LINK_TOKENS = {}
TOPIC_KEYS = set()  # every topic with a page
ALIAS_KEYS = {}  # norm(display/variant) -> lineage key, filled once lineages load
if Path("link_tokens.json").exists():
    LINK_TOKENS = json.load(open("link_tokens.json"))
TOKRE = re.compile(r"[A-Z][A-Za-zÀ-ÿ-]{3,}")


def _link_text(text, self_key, seen, lead, escfn):
    """Link first occurrences of linkable proper names to their lineage pages.
    Runs of consecutive capitalized words are tried longest-suffix-first
    against the display-name alias map, so 'See NOVA SCOTIA' links the whole
    name even though the lineage key is SCOTIA (and the leading 'See' is
    skipped). A run that ends in a single unmatched word falls back to the
    gazetteer tokens — surnames trail given names, and linking 'John' to the
    JOHN lineage helps nobody. `lead` chars are exempt: the headword echo
    that opens every body ('NEW SCOTLAND. See…') must not self-link."""
    matches = list(TOKRE.finditer(text))
    chains, cur = [], []
    for i, m in enumerate(matches):
        cur.append(m)
        nxt = matches[i + 1] if i + 1 < len(matches) else None
        if not (nxt and text[m.end():nxt.start()].strip() == ""):
            chains.append(cur)
            cur = []
    out, last = [], 0
    for ch in chains:
        if ch[0].start() < lead:
            continue
        hit = None
        for j in range(len(ch)):
            joined = norm_headword(" ".join(m.group(0) for m in ch[j:]))
            key = (ALIAS_KEYS.get(joined) if len(ch) - j > 1
                   else LINK_TOKENS.get(joined))
            if key and TOPIC_KEYS and key not in TOPIC_KEYS:
                key = ALIAS_KEYS.get(key)   # gazetteer token for a merged topic
            if key:
                hit = (j, key)
                break
        if not hit:
            continue
        j, key = hit
        if key == self_key or key in seen:
            continue
        seen.add(key)
        s, e = ch[j].start(), ch[-1].end()
        out.append(escfn(text[last:s]))
        out.append(f'<a href="{lineage_url(key, 3, True)}">{escfn(text[s:e])}</a>')
        last = e
    out.append(escfn(text[last:]))
    return "".join(out)


def link_body(text, self_key, seen, lead=0):
    return _link_text(text, self_key, seen, lead, esc)


def link_html(html_body, self_key, seen, lead=0):
    """Run proper-name linking over the text nodes of parser body_html
    (already-escaped HTML with <p>/<i>/<table>/<math> structure). Tags pass
    through untouched; MathML content is never linked."""
    parts = re.split(r"(<[^>]+>)", html_body)
    out, tpos, in_math = [], 0, 0
    for part in parts:
        if part.startswith("<"):
            tag = part[1:-1].split()[0].lower().rstrip("/")
            if tag == "math":
                in_math += 1
            elif tag == "/math":
                in_math = max(0, in_math - 1)
            out.append(part)
            continue
        if in_math:
            out.append(part)
        else:
            out.append(_link_text(part, self_key, seen,
                                  max(0, lead - tpos), lambda s: s))
        tpos += len(part)
    return "".join(out)


FOOTER = ('<footer class="site">Page images digitised by the National Library of '
          'Scotland · Text extraction, article segmentation, and lineage analysis '
          'are this project\'s own · '
          '<a href="ABOUTHREF">About &amp; method</a> · '
          '<a href="https://github.com/jburnford/britannica-wiki/issues">Suggest a correction</a>'
          '</footer>')


LATER_FOOTER = ('<footer class="site">Text transcribed by '
                '<a href="https://en.wikisource.org/wiki/1911_Encyclop%C3%A6dia_Britannica">Wikisource</a> '
                'volunteers, from the <a href="https://britannica11.org/">britannica11.org</a> corpus; '
                'reformatted here · <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>'
                ' · Images: Wikimedia Commons · <a href="ABOUTHREF">About &amp; method</a> · '
                '<a href="https://github.com/jburnford/britannica-wiki/issues">Suggest a correction</a>'
                '</footer>')


def esc(s):
    return html.escape(str(s or ""), quote=True)


def page(title, body_html, depth, pagefind=False, filters=None, home=None, crumb=True,
         canonical=None, description=None, jsonld=None, noindex=False, footer=None):
    rel = "../" * depth
    f = "".join(f' data-pagefind-filter="{k}:{esc(v)}"' for k, v in (filters or {}).items())
    pf = f' data-pagefind-body{f}' if pagefind else ""
    home = home or f"{rel}index.html"
    about = (SITE_WIKI + "/about.html") if DEPLOY else rel + "about.html"
    top = site_design.header(home if crumb else "./", about)
    head_extra = ""
    if noindex:
        head_extra += '<meta name="robots" content="noindex">'
    if canonical:
        head_extra += f'<link rel="canonical" href="{esc(canonical)}">'
    if description:
        head_extra += f'<meta name="description" content="{esc(description)}">'
    if jsonld:
        head_extra += ('<script type="application/ld+json">'
                       + json.dumps(jsonld, ensure_ascii=False) + '</script>')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title>' + head_extra +
            site_design.head_links(rel) + '</head>'
            f'<body>{top}<div class="wrap">'
            f'<main{pf}>{body_html}</main>'
            + (footer or FOOTER).replace("ABOUTHREF", about)
            + '</div></body></html>')


def lineage_url(key, depth, from_article=False):
    if DEPLOY and from_article:
        return f"{SITE_WIKI}/l/{key[0]}/{key}.html"
    return "../" * depth + f"l/{key[0]}/{key}.html"


def article_url(eb, ident, lineno, depth):
    if DEPLOY:
        return f"{SITE_ARTICLES[eb]}/a/{eb}/{ident}/{lineno}.html"
    return "../" * depth + f"a/{eb}/{ident}/{lineno}.html"


def ident_of(ref):
    return ref.split(":")[0].rsplit("_", 1)[-1].split(".jsonl")[0]


# curated teaching page: excerpts frozen in analysis/class_readings.json
# (refs + verbatim quote text), so the page is deterministic and survives
# OCR-repair passes to article_data without silently changing what students
# are assigned. Regenerate the JSON only deliberately.


def build_readings(out):
    """readings.html — course excerpt anthology; returns front-page link html."""
    src = Path("analysis/class_readings.json")
    if not src.exists():
        return ""
    d = json.load(src.open())
    slug = lambda t: re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
    toc, secs = [], []
    for sec in d["sections"]:
        blocks = [f'<h2>{esc(sec["heading"])}</h2>']
        for it in sec["items"]:
            sid = slug(it["title"])
            toc.append(f'<div>{it["num"]}. <a href="#{sid}">{esc(it["title"])}</a></div>')
            exs = []
            for e in it["excerpts"]:
                url = article_url(e["eb"], e["ident"], e["line"], 0)
                note = (f'<span class="exnote">{esc(e["note"])}</span>'
                        if e.get("note") else "")
                exs.append(
                    f'<figure class="excerpt"><blockquote>{esc(e["text"])}</blockquote>'
                    f'<figcaption>{note}{EDITION_LABEL.get(e["eb"], e["eb"])} · '
                    f'<a href="{url}">read the full article</a></figcaption></figure>')
            lins = " · ".join(
                f'<a href="{lineage_url(k, 0)}">{esc(k)}</a>' for k in it["lineages"])
            blocks.append(
                f'<section class="reading" id="{sid}">'
                f'<h3><span class="rnum">{it["num"]:02d}</span>{esc(it["title"])}</h3>'
                f'<p class="hook">{esc(it["hook"])}</p>'
                + "".join(exs)
                + f'<p class="rq"><b>To consider</b> — {esc(it["question"])}</p>'
                + f'<p class="rlinks">Topic history, all editions: {lins}</p></section>')
        secs.append("".join(blocks))
    home = (SITE_WIKI + "/") if DEPLOY else "index.html"
    body = (f'<div class="eyebrow">{esc(d["eyebrow"])}</div>'
            + f'<h1 class="headword">{esc(d["title"])}</h1>'
            + "".join(f'<p class="meta" style="max-width:44rem">{esc(p)}</p>'
                      for p in d["intro"])
            + '<div class="eyebrow">The readings</div>'
            + f'<div class="readings-toc">{"".join(toc)}</div>'
            + "".join(secs)
            + f'<p style="margin-top:3rem"><a href="{home}">'
              '&larr; Back to the encyclopedia</a></p>')
    (out / "readings.html").write_text(
        page(d["title"], body, 0,
             canonical=f"{SITE_WIKI}/readings.html",
             description=("Fifteen classroom readings on the Industrial "
                          "Revolution drawn from the Encyclopædia Britannica, "
                          "1771–1860, with excerpts and links to the full "
                          "articles and page scans.")))
    return '<a href="readings.html">Class readings: the Industrial Revolution</a> · '


def article_reading_order(rows):
    """Place appended recoveries after their source without renumbering URLs."""
    after = defaultdict(list)
    roots = []
    for i, row in enumerate(rows):
        previous = row.get("provenance", {}).get("reading_order_after")
        if previous is None:
            roots.append(i)
        elif type(previous) is not int or not 0 <= previous < i:
            raise ValueError(f"Invalid reading_order_after for article {i}: {previous!r}")
        else:
            after[previous].append(i)
    order = []
    pending = list(reversed(roots))
    while pending:
        i = pending.pop()
        order.append(i)
        pending.extend(reversed(after[i]))
    return order


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--article-dir", default="article_data")
    ap.add_argument("--lineages", default="lineages.jsonl")
    ap.add_argument("--out", default="wiki")
    ap.add_argument("--deploy", action="store_true",
                    help="absolute cross-links for the split GitHub Pages repos")
    ap.add_argument("--later", default="", help="comma list of later editions, e.g. ED11")
    ap.add_argument("--later-dir", default=None, help="article dir for --later editions")
    ap.add_argument("--later-matches", default=None, help="JSON from match_later.py")
    ap.add_argument("--later-review", default=None,
                    help="reviewed pointers and match corrections (review_pointers.py)")
    args = ap.parse_args()
    global DEPLOY
    DEPLOY = args.deploy
    enable_later([c for c in args.later.split(",") if c])
    later = json.load(open(args.later_matches)) if args.later_matches else {}
    later_match, later_topics = later.get("matches", {}), later.get("topics", {})
    review = json.load(open(args.later_review)) if args.later_review else {}
    for ref, fix in review.get("matches", {}).items():
        later_match[ref] = {**later_match.get(ref, {}), **fix}
    later_pointers = review.get("pointers", {})
    out = Path(args.out)
    out.mkdir(exist_ok=True)
    # fonts, stylesheet and script: deploy_wiki.sh copies them to every repo
    (out / "fonts").mkdir(exist_ok=True)
    for f in site_design.FONTS:
        (out / "fonts" / f).write_bytes((Path("wiki-fonts") / f).read_bytes())
    (out / "style.css").write_text(site_design.CSS + (LATER_CSS if LATER_ON else ""))
    (out / "site.js").write_text(site_design.JS)

    lineages = [json.loads(l) for l in open(args.lineages)]
    by_key = {l["key"]: l for l in lineages}
    TOPIC_KEYS.update(by_key)
    # display names + printed variants resolve references like "NOVA SCOTIA"
    # whose lineage key (SCOTIA) keeps only the base headword; ascending sort
    # lets the most substantial lineage win a contested alias, and variants go
    # first so a true display name always overrides a mere redirect variant
    # (SCOTLAND once carried a "NOVA-SCOTIA" redirect — it must not capture
    # the name from the actual NOVA SCOTIA lineage)
    ranked = sorted(lineages, key=lambda l: (len(l["editions_present"]),
                                             l["peak_chars"]))
    for l in ranked:
        for v in (l.get("name_variants") or []):
            a = norm_headword(v)
            if a and a not in by_key:
                ALIAS_KEYS[a] = l["key"]
    for l in ranked:
        a = norm_headword(l["display"])
        if a and a not in by_key:
            ALIAS_KEYS[a] = l["key"]
    # which refs need sketches: any lineage with 2+ substantive members —
    # verdicts need them across editions, thread-splitting needs them within
    # one (the 300-char ABERNETHY town entry must be sketchable to separate
    # it from the 1,900-char ABERNETHY the minister)
    need_sketch = set()
    for l in lineages:
        subs = [m for m in l["members"] if not m["is_redirect"] and m["chars"] > 120]
        if len(subs) >= 2:
            need_sketch.update(m["ref"] for m in subs)

    # ---------- pass 1: article pages + sketches ----------
    sketches, n_pages = {}, 0
    paths = sorted(Path(args.article_dir).glob("*.jsonl"))
    if args.later_dir:
        paths += sorted(Path(args.later_dir).glob("*.jsonl"))
    for path in paths:
        rows = [json.loads(l) for l in path.open()]
        ident = path.name.rsplit("_", 1)[-1].split(".jsonl")[0]
        eb = rows[0]["eb_code"] if rows else "?"
        adir = out / "a" / eb / ident
        adir.mkdir(parents=True, exist_ok=True)
        reading_order = article_reading_order(rows)
        previous_article = dict(zip(reading_order[1:], reading_order[:-1]))
        next_article = dict(zip(reading_order[:-1], reading_order[1:]))
        for i, r in enumerate(rows):
            ref = f"{path.name}:{i}"
            if ref in need_sketch:
                sketches[ref] = sketch(r["body_text"])
            key = norm_headword(r["base_headword"])
            lin = by_key.get(key)
            prev_i, next_i = previous_article.get(i), next_article.get(i)
            prev_a = (f'<a href="{prev_i}.html">‹ {esc(rows[prev_i]["headword"][:34])}</a>'
                      if prev_i is not None else "<span></span>")
            next_a = (f'<a href="{next_i}.html">{esc(rows[next_i]["headword"][:34])} ›</a>'
                      if next_i is not None else "<span></span>")
            folio = (f'<div class="folio">{prev_a}'
                     f'<span class="pg">{EDITION_LABEL.get(eb, eb)} · vol. {r["volume_num"]}'
                     f' · p. {r["printed_page_start"]}</span>{next_a}</div>')
            prov = [esc(r["type"]), f'{r["char_count"]:,} chars']
            if r["is_cross_reference"]:
                prov.append("cross-reference")
            if lin:
                prov.append(f'<a href="{lineage_url(key,3,True)}">lineage ↗</a>')
            # deep link to the page scan in the NLS viewer (cv is the 0-based
            # IIIF canvas index; image_page_start is 1-based METS order).
            # Plain links only — no tile/manifest embedding, out of respect
            # for the library's infrastructure and bot defences.
            nls = None
            if r.get("image_page_start") and r.get("identifier"):
                nls = ("https://digital.nls.uk/encyclopaedia-britannica/archive/"
                       f'{r["identifier"]}#?c=0&m=0&s=0&cv={int(r["image_page_start"]) - 1}')
                prov.append(f'<a href="{nls}">page image at NLS ↗</a>')
            for label, url in r.get("source_links") or []:
                prov.append(f'<a href="{esc(url)}">{esc(label)}</a>')
                nls = nls or url
            if r.get("contributors"):
                prov.append("by " + esc(", ".join(dict.fromkeys(r["contributors"]))))
            xr = ""
            if r.get("cross_refs"):
                links = []
                for t in r["cross_refs"][:30]:
                    tk = norm_headword(t)
                    if tk not in by_key:
                        tk = ALIAS_KEYS.get(tk)
                    links.append(f'<a href="{lineage_url(tk,3,True)}">{esc(t)}</a>'
                                 if tk else esc(t))
                xr = '<p class="meta">Cross-references: ' + " · ".join(links) + "</p>"
            seen_links = set()
            # a redirect stub's "See X" names its own lineage — the one page
            # where a self-link is the point, not noise
            body_self = None if r["is_cross_reference"] else key
            bh = r.get("body_html") or ""
            if eb in LATER:
                paras = bh   # carries the edition's own cross-reference links
            elif "<" in bh:
                # parser HTML keeps the print's paragraphs, italics, tables,
                # and MathML — link its text nodes and render it directly
                paras = link_html(bh, body_self, seen_links,
                                  lead=len(r["headword"]) + 2)
            else:
                paras = "".join(
                    f'<p>{link_body(p, body_self, seen_links, lead=(len(r["headword"]) + 2 if pi == 0 else 0))}</p>'
                    for pi, p in enumerate(p for p in r["body_text"].split("\n")
                                           if p.strip()))
            hw = r["headword"]
            # letter-spacing (with the banner's closing period) suits only the
            # bare treatise-style headword, not qualified forms ('BURNS, ROBERT')
            hcls = ("headword spaced"
                    if len(hw) <= 24 and re.fullmatch(r"[A-ZÆŒ' -]+", hw) else "headword")
            body = (folio
                    + f'<h1 class="{hcls}">{esc(hw)}</h1>'
                    + f'<p class="provenance">{" · ".join(prov)}</p>' + xr
                    + (f'<p class="notice">{esc(r["notice"])}</p>' if r.get("notice") else "")
                    + f'<div class="article-body">{paras}</div>')
            # SEO layer: canonical + description everywhere; noindex the
            # thin pages (stubs under 300 chars and pure redirects) so the
            # property's indexable set is its substantive pages; JSON-LD
            # provenance (digitized primary source) on the indexable ones.
            canonical = f'{SITE_ARTICLES[eb]}/a/{eb}/{ident}/{i}.html'
            thin = r["is_cross_reference"] or r["char_count"] < 300
            desc_src = " ".join(r["body_text"].split())
            desc = (desc_src[:157] + "…") if len(desc_src) > 158 else desc_src
            jsonld = None
            if not thin:
                jsonld = {
                    "@context": "https://schema.org",
                    "@type": "CreativeWork",
                    "name": r["headword"],
                    "url": canonical,
                    "inLanguage": "en",
                    "datePublished": EDITION_YEAR.get(eb),
                    "isPartOf": {"@type": "CreativeWork",
                                 "name": f"Encyclopædia Britannica, "
                                         f"{EDITION_LABEL.get(eb, eb)}"},
                }
                if nls:
                    jsonld["isBasedOn"] = nls
            (adir / f"{i}.html").write_text(
                page(f'{r["headword"]} — {EDITION_LABEL.get(eb, eb)}', body, 3,
                     pagefind=not r["is_cross_reference"],
                     filters={"edition": EDITION_LABEL.get(eb, eb), "type": r["type"]},
                     home=(SITE_WIKI + "/" if DEPLOY else None),
                     canonical=canonical, description=desc,
                     jsonld=jsonld, noindex=thin,
                     footer=LATER_FOOTER if eb in LATER else None))
            n_pages += 1

    # ---------- pass 2: lineage pages ----------
    changed_rank = []
    strips_small = {}          # key -> small strip html, reused by index rows
    strips_big = {}            # front-page specimen only
    for l in lineages:
        key = l["key"]
        ldir = out / "l" / key[0]
        ldir.mkdir(parents=True, exist_ok=True)
        # order members chronologically, pick main member per edition (biggest)
        main = {}
        for m in l["members"]:
            if not m["is_redirect"] and (m["eb"] not in main or m["chars"] > main[m["eb"]]["chars"]):
                main[m["eb"]] = m
        # thread the substantive members: same-name topics run in parallel
        # (ABERNETHY the minister / the surgeon / the Perthshire town) —
        # cluster by text overlap so verdicts compare like with like instead
        # of calling the minister→surgeon transition "rewritten · J 0.00"
        subs = sorted((m for m in l["members"] if not m["is_redirect"]),
                      key=lambda m: (ORD[m["eb"]], -m["chars"]))
        threads, thread_of = [], {}
        if key in later_topics:
            # topics settled by match_later.py: overlap threads with the fragments
            # of one rewritten topic already merged
            byref = {m["ref"]: m for m in subs}
            threads = sorted((sorted((byref[r] for r in t if r in byref),
                                     key=lambda m: ORD[m["eb"]]) for t in later_topics[key]),
                             key=lambda t: (ORD[t[0]["eb"]], -t[0]["chars"]))
            thread_of = {m["ref"]: ti for ti, t in enumerate(threads) for m in t}
        for m in subs:
            if m["ref"] in thread_of:
                continue
            best, bj = None, 0.15   # below this overlap = a new text (other subject, or a rewrite)
            # later editions are rewrites: use the subject match, not phrasing
            lm = later_match.get(m["ref"])
            if lm and lm["to"]:
                best = thread_of.get(lm["to"])
            for ti, t in enumerate(threads if not lm else []):
                if any(x["eb"] == m["eb"] for x in t):
                    continue   # coexisting same-edition entries never share
                j = jaccard(sketches.get(t[-1]["ref"], b""),
                            sketches.get(m["ref"], b""))
                if j is not None and j > bj:
                    best, bj = ti, j
            if best is None:
                threads.append([m])
                best = len(threads) - 1
            else:
                threads[best].append(m)
            thread_of[m["ref"]] = best
        multi = len(threads) > 1
        rows_html = []
        min_j = None
        vclass_by_ed = {}
        prev_by_thread = {}
        for eb in EDITION_ORDER:
            ms = [m for m in l["members"] if m["eb"] == eb]
            if not ms:
                continue
            for m in sorted(ms, key=lambda m: -m["chars"]):
                url = article_url(eb, ident_of(m["ref"]), m["ref"].split(":")[1], 2)
                note = "cross-reference" if m["is_redirect"] else esc(m["type"])
                jtxt = ""
                ti = thread_of.get(m["ref"])
                # verdicts compare consecutive MAIN editions only — a supplement
                # is a different work; comparing the 4th ed. against the 1801
                # Supplement would call every treatise "rewritten".
                if ti is not None and eb in MAIN_EDITIONS:
                    pv = prev_by_thread.get(ti)
                    if pv is not None:
                        j = jaccard(sketches.get(pv["ref"], b""),
                                    sketches.get(m["ref"], b""))
                        if j is not None:
                            v = verdict(j)
                            jtxt = f'<span class="verdict {VCLASS[v]}">{v} · J {j:.2f}</span>'
                            if m is main.get(eb):
                                vclass_by_ed[eb] = VCLASS[v]
                                # nearly all of the 11th is new text; ranking it as
                                # "most rewritten" would bury the earlier story
                                if eb not in LATER:
                                    min_j = j if min_j is None else min(min_j, j)
                    prev_by_thread[ti] = m
                chip = (f'<span class="tchip">{chr(0x2460 + ti) if ti < 20 else ti + 1}</span> '
                        if multi and ti is not None else "")
                trunk = thread_of.get(later_match.get(m["ref"], {}).get("split_of"))
                if trunk is not None:
                    note += f' · branches from {chr(0x2460 + trunk) if trunk < 20 else trunk + 1}'
                lmr = later_match.get(m["ref"], {})
                if lmr.get("to") and lmr.get("status") == "uncertain":
                    note += ' · match uncertain'
                rows_html.append(
                    f'<tr><td>{EDITION_LABEL.get(eb, eb)}</td>'
                    f'<td>{chip}<a href="{url}">{esc(m["headword"][:60])}</a></td>'
                    f'<td>{note}</td><td class="num">{m["chars"]:,}</td>'
                    f'<td>vol. {m["vol"]}, p. {m["page"]}</td><td>{jtxt}</td></tr>')
        if key in later_pointers and "ED11" in LATER_ON:
            # no 11th ed. entry under this name: say where the subject went
            pt = later_pointers[key]
            links = " and ".join(
                f'<a href="{article_url("ED11", ident_of(t["ref"]), t["ref"].split(":")[1], 2)}">'
                f'{esc(t["headword"])}</a>' for t in pt["to"])
            what = ("no entry under this name" if pt["kind"] == "own" else "no separate entry")
            rows_html.append(
                f'<tr><td>{EDITION_LABEL["ED11"]}</td><td>see {links}</td><td>{what}</td>'
                f'<td class="num"></td><td>vol. {pt["to"][0]["vol"]}, p. {pt["to"][0]["page"]}</td>'
                '<td></td></tr>')
        redirect_eds = set(l.get("editions_redirect") or [])
        strips_small[key] = strip_html(l["chars_by_edition"], vclass_by_ed,
                                       redirect_eds, small=True)
        if key == "ELECTRICITY":   # front-page specimen
            strips_big[key] = strip_html(l["chars_by_edition"], vclass_by_ed, redirect_eds)
        glosses = []
        if multi:
            glosses.append(
                f'<div class="gloss"><span class="mono">SAME NAME · '
                f'{len(threads)} TEXTS</span>Rows with the same number (① ② …) '
                'share wording or were matched by subject. A new number can mean a '
                'different subject with the same name, or the same subject '
                'written afresh.</div>')
        for e in l["events"]:
            label = e["event"].replace("_", " ")
            tgt = e.get("target")
            txt = ""
            if e["event"] == "BECOMES_REDIRECT" and tgt:
                t = (f'<a href="../{tgt[0]}/{tgt}.html">{esc(tgt)}</a>'
                     if tgt in by_key else esc(tgt))
                txt = f"The article merges into {t}."
            if LATER_ON and "ED9" not in LATER_ON:
                if e["event"] == "NEW_IN" and e["eb"] == "ED11":
                    txt = ("Not in the 8th edition or earlier. The 9th (1875–89) is not on "
                           "this site yet, so the topic may have first appeared there.")
                elif e["event"] == "DROPPED_AFTER" and e["eb"] == "EB.16":
                    txt = ("No article under this headword in the 11th. It may have been "
                           "renamed, merged, or dropped as early as the 9th (1875–89), which "
                           "is not on this site yet.")
            glosses.append(f'<div class="gloss"><span class="mono">{label} '
                           f'{ED_SHORT.get(e["eb"], e["eb"])}</span>{txt}</div>')
        if l.get("name_variants"):
            glosses.append(f'<div class="gloss"><span class="mono">ALSO PRINTED AS</span>'
                           f'{esc(", ".join(l["name_variants"][:8]))}</div>')
        hcls = ("headword spaced"
                if len(l["display"]) <= 24 and re.fullmatch(r"[A-ZÆŒ' -]+", l["display"])
                else "headword")
        body = (f'<div class="eyebrow">Topic · {len(l["editions_present"])} of {len(MAIN_EDITIONS)} editions'
                f' · peak {l["peak_chars"]:,} chars</div>'
                f'<h1 class="{hcls}">{esc(l["display"])}</h1>'
                f'{strip_html(l["chars_by_edition"], vclass_by_ed, redirect_eds, labels=True)}'
                '<div class="lineage-grid"><div>'
                '<table class="timeline"><tr><th>Edition</th><th>As printed</th><th>Type</th>'
                '<th class="num">Chars</th><th>Location</th><th>vs. previous</th></tr>'
                + "".join(rows_html) + "</table></div>"
                + ("<aside>" + "".join(glosses) + "</aside>" if glosses else "<aside></aside>")
                + "</div>")
        n_eds = len(l["editions_present"])
        (ldir / f"{key}.html").write_text(
            page(l["display"], body, 2, pagefind=True, filters={"kind": "lineage"},
                 canonical=f"{SITE_WIKI}/l/{key[0]}/{key}.html",
                 description=(f'{l["display"]} across the Encyclopædia Britannica, '
                              f'{span()}: {l["n_records"]} printed versions in '
                              f'{n_eds} of {len(MAIN_EDITIONS)} editions, with edition-by-edition '
                              f'size, location, and change history.')))
        if min_j is not None and len(l["editions_present"]) >= 4 and l["peak_chars"] > 5000:
            changed_rank.append((min_j, key, l["display"], l["peak_chars"]))

    # ---------- pass 3: indexes + front page ----------
    ix = out / "ix"
    ix.mkdir(exist_ok=True)

    def ixpage(name, title, rows, eyebrow="Index"):
        body = (f'<div class="eyebrow">{esc(eyebrow)}</div>'
                f'<h1 class="headword">{esc(title)}</h1>' + "".join(rows))
        (ix / f"{name}.html").write_text(page(title, body, 1))

    def ixrow(l, note=None):
        n = note if note is not None else f'{len(l["editions_present"])} eds'
        return (f'<div class="ixrow">{strips_small.get(l["key"], "")}'
                f'<span class="t"><a href="{lineage_url(l["key"],1)}">'
                f'{esc(l["display"][:52])}</a></span>'
                f'<span class="n">{esc(n)}</span></div>')

    for letter in sorted({l["key"][0] for l in lineages}):
        ls = sorted((l for l in lineages if l["key"][0] == letter), key=lambda l: l["key"])
        ixpage(f"az-{letter}", f"Topics — {letter}", [ixrow(l) for l in ls],
               f"{len(ls):,} topics")
    for eb in MAIN_EDITIONS[1:]:
        ls = sorted((l for l in lineages
                     if any(e["event"] == "NEW_IN" and e["eb"] == eb for e in l["events"])
                     and l["peak_chars"] > 2000),
                    key=lambda l: -l["peak_chars"])
        ixpage(f"new-{eb}", f"New in the {EDITION_LABEL[eb]}",
               [ixrow(l, f'{l["peak_chars"]:,} ch') for l in ls], f"{len(ls):,} topics")
    # with the 9th missing, "dropped after the 8th" is not yet a finding
    no9 = bool(LATER_ON) and "ED9" not in LATER_ON
    dropped = sorted((l for l in lineages
                      if any(e["event"] in ("DROPPED_AFTER", "BECOMES_REDIRECT")
                             and not (no9 and e["event"] == "DROPPED_AFTER" and e["eb"] == "EB.16")
                             for e in l["events"])
                      and l["peak_chars"] > 5000), key=lambda l: -l["peak_chars"])
    ixpage("dropped", "Dropped or merged away",
           [ixrow(l, " ".join(("merged" if e["event"] == "BECOMES_REDIRECT" else "dropped")
                              + " after " + ED_SHORT.get(e["eb"], e["eb"])
                              for e in l["events"]
                              if e["event"] in ("DROPPED_AFTER", "BECOMES_REDIRECT"))[:28])
            for l in dropped], f"{len(dropped):,} topics")
    changed_rank.sort()
    changed_keys = {k for _, k, _, _ in changed_rank[:800]}
    ixpage("changed", "Most rewritten",
           [ixrow(by_key[k], f"min J {j:.2f}") for j, k, d, pc in changed_rank[:800]],
           "Lowest text overlap across any transition")
    full = sorted((l for l in lineages if len(l["editions_present"]) == len(MAIN_EDITIONS)),
                  key=lambda l: -l["peak_chars"])
    ixpage("fullrun", f"Present in all {NUM[len(MAIN_EDITIONS)]} editions",
           [ixrow(l, f'{l["peak_chars"]:,} ch') for l in full], f"{len(full):,} topics")
    tre = sorted((l for l in lineages if l["peak_chars"] > 100000), key=lambda l: -l["peak_chars"])
    ixpage("treatises", "Treatise-scale texts",
           [ixrow(l, f'{l["peak_chars"]:,} ch') for l in tre],
           f"{len(tre):,} topics over 100,000 chars")

    # ---------- map (from places.jsonl: the corpus's own printed coordinates) ----------
    map_link = ""
    n_places = 0
    places_path = Path("places.jsonl")
    if places_path.exists():
        pts = [json.loads(l) for l in places_path.open()]
        n_places = len(pts)
        data = [[p["lat"], p["lon"], p["headword"][:40], p["eb"],
                 ident_of(p["ref"]), int(p["ref"].split(":")[1]),
                 p.get("verdict") or p.get("w", ""),
                 p.get("note", ""), p.get("real_lat"), p.get("real_lon")]
                for p in pts]
        (out / "places.json").write_text(json.dumps(data, ensure_ascii=False))
        art_base = {eb: (SITE_ARTICLES[eb] if DEPLOY else ".") for eb in EDITION_ORDER}
        ed_colors = {"EB.1": "#8E2318", "EB.4": "#A85423", "EB.5": "#B98A2E",
                     "EB.9": "#6b7f3d", "EB.10": "#3d7f6f", "EB.11": "#1D4E68",
                     "EB.15": "#4a3d7f", "EB.16": "#26201B",
                     "EB.7": "#8E9AA0", "EB.12": "#8E9AA0"}
        map_body = (
            '<div class="eyebrow">' + f'{len(pts):,} places, as the editions printed them</div>'
            '<h1 class="headword">The Encyclopædia’s World</h1>'
            '<p class="meta">Every point is a coordinate printed in a gazetteer entry '
            '(“W. Long. 69. 48. N. Lat. 46. 55.”) — the world as the '
            'Britannica measured it, not as we do. Toggle editions to watch coverage grow. '
            'Verified misprints (SCARBOROUGH’s transposed latitude would put Yorkshire '
            'on the equator) are plotted at their true position, dashed, with the '
            'coordinate as printed in the popup.</p>'
            '<div id="map" style="height:72vh;border:1px solid var(--rule)"></div>'
            '<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">'
            '<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>'
            '<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css">'
            '<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css">'
            '<script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>'
            '<script>\n'
            f'const ART={json.dumps(art_base)};\n'
            f'const COL={json.dumps(ed_colors)};\n'
            f'const LBL={json.dumps(EDITION_LABEL)};\n'
            'fetch("places.json").then(r=>r.json()).then(pts=>{\n'
            ' const map=L.map("map").setView([30,0],2);\n'
            ' L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",'
            '{attribution:"&copy; OpenStreetMap contributors",maxZoom:12}).addTo(map);\n'
            ' const groups={};\n'
            ' const WNOTE={digit:"⚠ likely misprint — other editions place this elsewhere",'
            'hemi:"⚠ hemisphere flip suspected",differs:"⚠ differs from other editions",'
            'misprint:"⚠ misprint (verified against Wikidata) — plotted at the true position",'
            'different_place:"⚠ a different place of this name",'
            'period:"○ the era’s own reckoning — off by 1.5–4°",unsure:"⚠ unverified"};\n'
            ' for(const [lat,lon,hw,eb,ident,line,w,note,rlat,rlon] of pts){\n'
            '  if(!groups[eb]) groups[eb]=L.markerClusterGroup({maxClusterRadius:38});\n'
            '  const sus=["digit","hemi","differs","misprint","different_place","unsure"].includes(w);\n'
            '  const fix=(w==="misprint"&&rlat!=null);\n'
            '  const m=L.circleMarker(fix?[rlat,rlon]:[lat,lon],'
            '{radius:5,color:COL[eb]||"#26201B",'
            'weight:1.5,fillOpacity:.55,dashArray:sus?"2 3":null});\n'
            '  let extra="";\n'
            '  if(WNOTE[w]) extra+=WNOTE[w]+"<br>";\n'
            '  if(note) extra+="<i>"+note+"</i><br>";\n'
            '  if(fix) extra+=`as printed: lat ${lat}, long ${lon}<br>`;\n'
            '  else if(rlat!=null) extra+=`actually near <a href="https://www.openstreetmap.org/'
            '?mlat=${rlat}&mlon=${rlon}&zoom=6">${rlat}, ${rlon}</a><br>`;\n'
            '  m.bindPopup(`<b>${hw}</b><br>${LBL[eb]||eb}<br>${extra}'
            '<a href="${ART[eb]}/a/${eb}/${ident}/${line}.html">read the article</a>`);\n'
            '  groups[eb].addLayer(m);}\n'
            ' const overlays={};\n'
            ' for(const eb of Object.keys(LBL)){if(groups[eb])overlays[LBL[eb]]=groups[eb];}\n'
            ' for(const eb of ["EB.1","EB.5","EB.11"]) if(groups[eb]) map.addLayer(groups[eb]);\n'
            ' L.control.layers(null,overlays,{collapsed:false}).addTo(map);});\n'
            '</script>')
        (out / "map.html").write_text(
            page("The Encyclopædia’s World — map", map_body, 0))
        map_link = '<a href="map.html">Map of the encyclopædia’s world</a> · '

    # ---------- about & method ----------
    about = (
        '<div class="eyebrow">About this project</div>'
        '<h1 class="headword">About &amp; Method</h1>'
        '<p class="meta">A navigable edition of the Encyclopædia Britannica as '
        'printed in Edinburgh, 1771–1860: ten edition-units, 163 volumes, '
        f'roughly 127,000 pages — {n_pages:,} article pages in '
        f'{len(lineages):,} topic lineages.</p>'
        '<h2>The corpus</h2>'
        '<p>Page images come from the National Library of Scotland’s '
        '<a href="https://data.nls.uk/data/digitised-collections/encyclopaedia-britannica/">'
        'Data Foundry</a>, which digitised the early Britannica and released it '
        'openly. This project uses one copy of each edition: the 1st (1771), '
        '2nd (1778–83), 3rd (1797), Supplement to the 3rd (1801), 4th (1810), '
        '5th (1815), 6th (1823), Supplement to the 4th–6th (1824), 7th (1842) '
        'and 8th (1853–60).</p>'
        + ('<h2>The 11th edition</h2>'
           '<p>The 11th edition (1910–11) was not re-read for this project. Its text was '
           'transcribed by <a href="https://en.wikisource.org/wiki/1911_Encyclop%C3%A6dia_Britannica">'
           'Wikisource</a> volunteers and is taken from the '
           '<a href="https://britannica11.org/">britannica11.org</a> corpus, reused under '
           '<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>; the 11th '
           'edition pages here carry the same licence. About 96% of its pages have been '
           'proofread, and articles that touch unproofread pages say so. The 9th edition '
           '(1875–89) is still to come. Because the 11th was largely rewritten, its articles '
           'are matched to earlier ones by subject rather than by shared phrasing: distinctive '
           'words in the opening lines, dates, and forenames. That matching is automatic '
           '(a rule-based matcher checked by a language model, Qwen 4) and will contain '
           'mistakes; matches where the two disagreed are marked uncertain.</p>' if LATER_ON else "") +
        '<h2>Text extraction</h2>'
        '<p>The NLS released OCR text with its scans, made with the best '
        'technology of the day; eighteenth-century print — the long s, dense '
        'double columns, worn stereotype plates — held it back. The corpus was '
        're-read for this project with Chandra 2, a vision-language OCR model, '
        'on H100 GPUs (Digital Research Alliance of Canada). The page stream '
        'was then segmented into individual articles and cross-references by a '
        'rule-based parser, with repair passes for entries the compositors or '
        'the OCR welded together and for headwords swallowed by column banners. '
        'Every article page links back to its page scan in the NLS viewer, so '
        'any reading here can be checked against the print.</p>'
        '<h2>Lineages</h2>'
        '<p>Articles are grouped across editions by normalised headword into '
        'topic lineages. Consecutive versions are compared with bottom-k '
        'sketches of 3-gram word shingles (Jaccard similarity): J ≥ 0.9 reads '
        'as a reprint, ≥ 0.6 revised, ≥ 0.2 substantially revised, below that '
        'rewritten. The corpus is strongly bimodal — articles were mostly '
        'reprinted or torn up, rarely half-revised — which is itself a finding '
        'about how the Britannica was made. Verdicts compare consecutive main '
        'editions only; the supplements are separate works. Articles under one '
        'headword are grouped by shared wording, or by subject for the 11th, and the '
        'groups are marked ① ② on the lineage page. A new number can mean a '
        'different subject (ABERNETHY the minister, the surgeon, and the '
        'Perthshire town) or the same subject written afresh, so the number '
        'of groups is not a count of subjects.</p>'
        '<h2>The map</h2>'
        '<p>Gazetteer entries close with printed coordinates '
        '(“W. Long. 69. 48. N. Lat. 46. 55.”). These were extracted for '
        f'{n_places:,} places and plotted as printed — the world as the '
        'Britannica measured it, not as we do. Suspect coordinates (editions '
        'disagreeing with each other, or with the place itself) were '
        'adjudicated against Wikidata: verified misprints are plotted at their '
        'true position with the printed figure preserved in the popup, while '
        'period-typical offsets and colonial homonyms stay where the '
        'compositor put them.</p>'
        '<h2>Tools</h2>'
        '<p>The site is static HTML built with Python; search is '
        '<a href="https://pagefind.app/">Pagefind</a>, the map '
        '<a href="https://leafletjs.com/">Leaflet</a>. Large-scale passes — '
        'OCR repair, coordinate adjudication, entity grounding — were run '
        'with Anthropic’s Claude models, as fleets of agents checking suspect '
        'data against Wikidata. Errors that remain are this project’s own: '
        'OCR noise survives in the text and segmentation is imperfect. '
        'Corrections are welcome — '
        '<a href="https://github.com/jburnford/britannica-wiki/issues">file '
        'an issue</a>.</p>'
        '<h2>Credits</h2>'
        '<p>Page images digitised by the National Library of Scotland. Text '
        'extraction, article segmentation, lineage analysis, and the map are '
        'this project’s own. Jim Clifford, 2026.</p>')
    (out / "about.html").write_text(page("About & method", about, 0))

    readings_link = build_readings(out)

    # headword typeahead index: [key, display, n_editions, peak_chars]
    # + one row per redirect variant name pointing at its target lineage
    topics = []
    for l in lineages:
        topics.append([l["key"], l["display"][:48],
                       len(l["editions_present"]), l["peak_chars"]])
        for v in (l.get("name_variants") or [])[:4]:
            topics.append([l["key"], f'{v[:40]} → {l["display"][:30]}',
                           len(l["editions_present"]), l["peak_chars"]])
    (out / "topics.json").write_text(json.dumps(topics, ensure_ascii=False))

    letters = " ".join(f'<a href="ix/az-{c}.html">{c}</a>'
                       for c in sorted({l["key"][0] for l in lineages}))
    news = " · ".join(f'<a href="ix/new-{eb}.html">{EDITION_LABEL[eb]}</a>' for eb in MAIN_EDITIONS[1:])
    elec = by_key.get("ELECTRICITY")
    specimen = ""
    if elec:
        specimen = (
            '<div class="specimen"><div><h2>ELECTRICITY</h2>'
            + f'<a href="{lineage_url("ELECTRICITY", 0)}" style="display:block">'
            + strips_big.get("ELECTRICITY", "") + "</a>"
            + '<div class="striplabels">'
            + "".join(f"<span>{ED_SHORT[eb]}</span>" for eb in MAIN_EDITIONS) + "</div></div>"
            '<div class="note">Each topic wears its history: cell height is article '
            'size, colour is what the edition did to the text. Electricity grows '
            'tenfold, is stereotyped through the 1820s, then rewritten from scratch '
            'for the 7th edition.'
            '<div class="legend"><span class="l0"><b></b>absent</span>'
            '<span class="l5"><b></b>first appearance</span>'
            '<span class="l1"><b></b>reprint</span><span class="l2"><b></b>revised</span>'
            '<span class="l3"><b></b>reworked</span><span class="l4"><b></b>rewritten</span>'
            "</div></div></div>")
    body = ('<header class="site"><h1 class="site-title">Encyclopædia Britannica</h1>'
            f'<p class="site-sub">{NUM[len(EDITION_ORDER)].capitalize()} editions · {span()} · {len(lineages):,} topics'
            f' · {n_pages:,} articles</p></header>'
            + specimen
            + '<div class="eyebrow">Find a topic</div>'
            '<input id="hwq" type="search" placeholder="Headword — TANNING, PHLOGISTON, QUEBEC…" '
            'autocomplete="off">'
            '<div id="hwr"></div>'
            '<script>\n'
            'let TOPICS=null, hwT=null;\n'
            'const hwq=document.getElementById("hwq"), hwr=document.getElementById("hwr");\n'
            'function norm(s){return s.toUpperCase().normalize("NFKD").replace(/[^A-Z]/g,"");}\n'
            'function hwrun(){\n'
            ' const q=norm(hwq.value); if(q.length<2){hwr.innerHTML="";return;}\n'
            ' const pre=[],mid=[];\n'
            ' for(const [k,d,n,pc] of TOPICS){\n'
            '  if(k.startsWith(q))pre.push([k,d,n,pc]); else if(k.includes(q))mid.push([k,d,n,pc]);\n'
            '  if(pre.length>200)break;}\n'
            ' const rank=(a,b)=>b[2]-a[2]||b[3]-a[3];\n'
            ' const rows=pre.sort(rank).concat(mid.sort(rank)).slice(0,15);\n'
            ' hwr.innerHTML=rows.map(([k,d,n,pc])=>`<div class="ixrow">'
            '<span class="t"><a href="l/${k[0]}/${k}.html">${d}</a></span>'
            '<span class="n">${n} eds · ${pc.toLocaleString()} ch</span></div>`).join("")\n'
            '  ||\'<div class="meta" style="padding:.4rem 0">No matching headword — try the full-text search below.</div>\';\n'
            '}\n'
            'hwq.addEventListener("focus",()=>{if(!TOPICS)fetch("topics.json").then(r=>r.json())'
            '.then(t=>{TOPICS=t;hwrun();});});\n'
            'hwq.addEventListener("input",()=>{clearTimeout(hwT);hwT=setTimeout(()=>{'
            'TOPICS?hwrun():null;},120);});\n'
            '</script>'
            f'<div class="eyebrow">Search the full text ({n_pages // 1000:,},000 articles — slower)</div><div id="search"></div>'
            f'<div class="eyebrow">Browse the alphabet</div><p>{letters}</p>'
            f'<div class="eyebrow">Views</div>'
            f'<p>{map_link}{readings_link}<a href="ix/fullrun.html">Present in all {NUM[len(MAIN_EDITIONS)]} editions</a> · '
            f'<a href="ix/treatises.html">Treatise-scale texts</a> · '
            f'<a href="ix/changed.html">Most rewritten</a> · '
            f'<a href="ix/dropped.html">Dropped &amp; merged</a></p>'
            f'<div class="eyebrow">New topics by edition</div><p>{news}</p>'
            f'<link href="pagefind/pagefind-ui.css" rel="stylesheet">'
            f'<script src="pagefind/pagefind-ui.js"></script>'
            f'<script>window.addEventListener("DOMContentLoaded",()=>{{'
            f'if(window.PagefindUI)new PagefindUI({{element:"#search",showSubResults:true'
            + ((',mergeIndex:['
                + ','.join(f'{{bundlePath:"{u}/pagefind/"}}'
                           for u in sorted(set(SITE_ARTICLES.values())))
                + ']')
               if DEPLOY else "")
            + f'}});}});</script>')
    dataset_ld = {
        "@context": "https://schema.org",
        "@type": "Dataset",
        "name": "Encyclopædia Britannica 1771–1860: a ten-edition digital corpus",
        "description": (
            "A navigable full-text corpus of the Encyclopædia Britannica as "
            "printed in Edinburgh, 1771–1860: ten edition-units, 163 volumes, "
            f"{n_pages:,} articles threaded into {len(lineages):,} cross-edition "
            "topic lineages. OCR re-read from the National Library of "
            "Scotland's page scans with a vision-language model; every article "
            "links to its source page image."),
        "url": SITE_WIKI + "/",
        "inLanguage": "en",
        "temporalCoverage": "1771/1860",
        "isBasedOn": ("https://data.nls.uk/data/digitised-collections/"
                      "encyclopaedia-britannica/"),
        "creator": {"@type": "Person", "name": "Jim Clifford",
                    "affiliation": {"@type": "Organization",
                                    "name": "University of Saskatchewan"}},
        "keywords": ["Encyclopædia Britannica", "history of knowledge",
                     "18th century", "19th century", "digital humanities",
                     "historical corpus"],
    }
    (out / "index.html").write_text(
        page(f"Encyclopædia Britannica {span()}", body, 0, crumb=False,
             canonical=SITE_WIKI + "/", jsonld=dataset_ld,
             description=(f"The Encyclopædia Britannica of {span()} as a navigable "
                          f"corpus: {NUM[len(EDITION_ORDER)]} editions and supplements, "
                          f"{n_pages // 1000},000 articles, {len(lineages) // 1000},000 topic "
                          "histories, full-text search, and links to page scans.")))
    if LATER_ON and DEPLOY and Path("tube_map.json").exists():
        import front_page   # the editions as a tube map
        ix_path = out / "index.html"
        ix_path.write_text(front_page.assemble(ix_path.read_text(),
                                               json.load(open("tube_map.json"))))
    print(f"article pages: {n_pages:,}   lineage pages: {len(lineages):,}   "
          f"sketches: {len(sketches):,}   changed-ranked: {len(changed_rank):,}")


if __name__ == "__main__":
    main()
