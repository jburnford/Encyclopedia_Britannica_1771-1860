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

EDITION_ORDER = ["EB.1", "EB.4", "EB.5", "EB.7", "EB.9", "EB.10", "EB.11",
                 "EB.12", "EB.15", "EB.16"]
EDITION_LABEL = {
    "EB.1": "1st ed. (1771)", "EB.4": "2nd ed. (1778–83)", "EB.5": "3rd ed. (1797)",
    "EB.7": "Suppl. 3rd (1801)", "EB.9": "4th ed. (1810)", "EB.10": "5th ed. (1815)",
    "EB.11": "6th ed. (1823)", "EB.12": "Suppl. 4–6th (1824)",
    "EB.15": "7th ed. (1842)", "EB.16": "8th ed. (1853–60)",
}
MAIN_EDITIONS = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]
ORD = {eb: i for i, eb in enumerate(EDITION_ORDER)}
K = 256  # bottom-k sketch size

# --deploy: the site is split across three GitHub Pages repos (Pages soft-limits
# a site to ~1GB; article full text alone is 1.5GB). Cross-repo links become
# absolute; links within a repo stay relative so each repo also browses locally.
SITE_WIKI = "https://jburnford.github.io/britannica-wiki"
SITE_ARTICLES = {
    "EB.1": "https://jburnford.github.io/britannica-articles-1",
    "EB.4": "https://jburnford.github.io/britannica-articles-1",
    "EB.5": "https://jburnford.github.io/britannica-articles-1",
    "EB.7": "https://jburnford.github.io/britannica-articles-1",
    "EB.9": "https://jburnford.github.io/britannica-articles-1",
    "EB.10": "https://jburnford.github.io/britannica-articles-2",
    "EB.11": "https://jburnford.github.io/britannica-articles-2",
    "EB.12": "https://jburnford.github.io/britannica-articles-2",
    "EB.15": "https://jburnford.github.io/britannica-articles-2",
    "EB.16": "https://jburnford.github.io/britannica-articles-2",
}
DEPLOY = False  # set by --deploy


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


def esc(s):
    return html.escape(str(s or ""), quote=True)


CSS = """body{font-family:Georgia,serif;max-width:60em;margin:0 auto;padding:1em;color:#222;line-height:1.5}
a{color:#6b3a2a;text-decoration:none}a:hover{text-decoration:underline}
h1,h2{font-weight:normal;border-bottom:1px solid #d8cdc0}
table{border-collapse:collapse;width:100%}td,th{padding:.25em .6em;border-bottom:1px solid #eee;text-align:left;vertical-align:top}
.meta{color:#777;font-size:.9em}.crumb{font-size:.85em;color:#999;margin-bottom:.6em}
.v-reprint{color:#999}.v-revised{color:#a07d2a}.v-substantially{color:#b3541e}.v-rewritten{color:#8c1f1f;font-weight:bold}
.body p{margin:.5em 0}.event{background:#f6f1e7;padding:.1em .4em;border-radius:3px;font-size:.85em}
.num{text-align:right}.small{font-size:.85em}
"""


def page(title, body_html, depth, pagefind=False, filters=None, home=None):
    rel = "../" * depth
    f = "".join(f' data-pagefind-filter="{k}:{esc(v)}"' for k, v in (filters or {}).items())
    pf = f' data-pagefind-body{f}' if pagefind else ""
    home = home or f"{rel}index.html"
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title>'
            f'<link rel="stylesheet" href="{rel}style.css"></head>'
            f'<body><div class="crumb"><a href="{home}">Encyclopaedia Britannica 1771–1860</a></div>'
            f'<main{pf}>{body_html}</main></body></html>')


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--article-dir", default="article_data")
    ap.add_argument("--lineages", default="lineages.jsonl")
    ap.add_argument("--out", default="wiki")
    ap.add_argument("--deploy", action="store_true",
                    help="absolute cross-links for the split GitHub Pages repos")
    args = ap.parse_args()
    global DEPLOY
    DEPLOY = args.deploy
    out = Path(args.out)
    out.mkdir(exist_ok=True)
    (out / "style.css").write_text(CSS)

    lineages = [json.loads(l) for l in open(args.lineages)]
    by_key = {l["key"]: l for l in lineages}
    # which refs need sketches (members of multi-edition lineages, substantive)
    need_sketch = set()
    for l in lineages:
        subs = [m for m in l["members"] if not m["is_redirect"] and m["chars"] > 300]
        if len({m["eb"] for m in subs}) >= 2:
            need_sketch.update(m["ref"] for m in subs)

    # ---------- pass 1: article pages + sketches ----------
    sketches, n_pages = {}, 0
    for path in sorted(Path(args.article_dir).glob("*.jsonl")):
        rows = [json.loads(l) for l in path.open()]
        ident = path.name.rsplit("_", 1)[-1].split(".jsonl")[0]
        eb = rows[0]["eb_code"] if rows else "?"
        adir = out / "a" / eb / ident
        adir.mkdir(parents=True, exist_ok=True)
        for i, r in enumerate(rows):
            ref = f"{path.name}:{i}"
            if ref in need_sketch:
                sketches[ref] = sketch(r["body_text"])
            key = norm_headword(r["base_headword"])
            lin = by_key.get(key)
            crumbs = []
            if lin:
                crumbs.append(f'<a href="{lineage_url(key,3,True)}">lineage: {esc(lin["display"])}</a>')
            if i > 0:
                crumbs.append(f'<a href="{i-1}.html">&larr; {esc(rows[i-1]["headword"][:40])}</a>')
            if i + 1 < len(rows):
                crumbs.append(f'<a href="{i+1}.html">{esc(rows[i+1]["headword"][:40])} &rarr;</a>')
            xr = ""
            if r.get("cross_refs"):
                links = []
                for t in r["cross_refs"][:30]:
                    tk = norm_headword(t)
                    links.append(f'<a href="{lineage_url(tk,3,True)}">{esc(t)}</a>'
                                 if tk in by_key else esc(t))
                xr = '<p class="meta">Cross-references: ' + " · ".join(links) + "</p>"
            paras = "".join(f"<p>{esc(p)}</p>" for p in r["body_text"].split("\n") if p.strip())
            body = (f'<h1>{esc(r["headword"])}</h1>'
                    f'<p class="meta">{EDITION_LABEL.get(eb, eb)} · vol. {r["volume_num"]}'
                    f' · pp. {r["printed_page_start"]}–{r["printed_page_end"]}'
                    f' · {r["char_count"]:,} chars · {esc(r["type"])}'
                    + (" · cross-reference" if r["is_cross_reference"] else "") + "</p>"
                    + f'<p class="small">{" · ".join(crumbs)}</p>' + xr
                    + f'<div class="body">{paras}</div>')
            (adir / f"{i}.html").write_text(
                page(f'{r["headword"]} — {EDITION_LABEL.get(eb, eb)}', body, 3,
                     pagefind=not r["is_cross_reference"],
                     filters={"edition": EDITION_LABEL.get(eb, eb), "type": r["type"]},
                     home=(SITE_WIKI + "/" if DEPLOY else None)))
            n_pages += 1

    # ---------- pass 2: lineage pages ----------
    changed_rank = []
    for l in lineages:
        key = l["key"]
        ldir = out / "l" / key[0]
        ldir.mkdir(parents=True, exist_ok=True)
        # order members chronologically, pick main member per edition (biggest)
        main = {}
        for m in l["members"]:
            if not m["is_redirect"] and (m["eb"] not in main or m["chars"] > main[m["eb"]]["chars"]):
                main[m["eb"]] = m
        rows_html, prev = [], None
        min_j = None
        for eb in EDITION_ORDER:
            ms = [m for m in l["members"] if m["eb"] == eb]
            if not ms:
                continue
            for m in sorted(ms, key=lambda m: -m["chars"]):
                url = article_url(eb, ident_of(m["ref"]), m["ref"].split(":")[1], 2)
                note = "cross-reference" if m["is_redirect"] else esc(m["type"])
                jtxt = ""
                # verdicts compare consecutive MAIN editions only — a supplement
                # is a different work; comparing the 4th ed. against the 1801
                # Supplement would call every treatise "rewritten".
                if m is main.get(eb) and eb in MAIN_EDITIONS and prev is not None:
                    j = jaccard(sketches.get(prev["ref"], b""), sketches.get(m["ref"], b""))
                    if j is not None:
                        v = verdict(j)
                        jtxt = f'<span class="v-{v.split()[0]}">{v} (J={j:.2f})</span>'
                        min_j = j if min_j is None else min(min_j, j)
                rows_html.append(
                    f'<tr><td>{EDITION_LABEL.get(eb, eb)}</td>'
                    f'<td><a href="{url}">{esc(m["headword"][:60])}</a></td>'
                    f'<td>{note}</td><td class="num">{m["chars"]:,}</td>'
                    f'<td>vol. {m["vol"]}, p. {m["page"]}</td><td>{jtxt}</td></tr>')
                if m is main.get(eb) and eb in MAIN_EDITIONS:
                    prev = m
        events = " ".join(
            f'<span class="event">{e["event"].replace("_", " ")} {EDITION_LABEL.get(e["eb"], e["eb"])}'
            + (f' → {esc(e.get("target") or "")}' if e.get("target") else "") + "</span>"
            for e in l["events"])
        variants = (f'<p class="meta">Name variants: {esc(", ".join(l["name_variants"]))}</p>'
                    if l.get("name_variants") else "")
        body = (f'<h1>{esc(l["display"])}</h1>'
                f'<p class="meta">{len(l["editions_present"])}/8 main editions · peak {l["peak_chars"]:,} chars</p>'
                + (f"<p>{events}</p>" if events else "") + variants
                + '<table><tr><th>Edition</th><th>As printed</th><th>Type</th>'
                  '<th class="num">Chars</th><th>Location</th><th>vs. previous</th></tr>'
                + "".join(rows_html) + "</table>")
        (ldir / f"{key}.html").write_text(
            page(l["display"], body, 2, pagefind=True, filters={"kind": "lineage"}))
        if min_j is not None and len(l["editions_present"]) >= 4 and l["peak_chars"] > 5000:
            changed_rank.append((min_j, key, l["display"], l["peak_chars"]))

    # ---------- pass 3: indexes + front page ----------
    ix = out / "ix"
    ix.mkdir(exist_ok=True)

    def ixpage(name, title, rows, header):
        body = f"<h1>{esc(title)}</h1><table><tr>{header}</tr>" + "".join(rows) + "</table>"
        (ix / f"{name}.html").write_text(page(title, body, 1))

    def lrow(l, extra=""):
        return (f'<tr><td><a href="{lineage_url(l["key"],1)}">{esc(l["display"][:50])}</a></td>'
                f'<td class="num">{len(l["editions_present"])}</td>'
                f'<td class="num">{l["peak_chars"]:,}</td>{extra}</tr>')

    for letter in sorted({l["key"][0] for l in lineages}):
        ls = sorted((l for l in lineages if l["key"][0] == letter), key=lambda l: l["key"])
        ixpage(f"az-{letter}", f"Topics — {letter}", [lrow(l) for l in ls],
               "<th>Topic</th><th class=num>Eds</th><th class=num>Peak chars</th>")
    for eb in MAIN_EDITIONS[1:]:
        ls = sorted((l for l in lineages
                     if any(e["event"] == "NEW_IN" and e["eb"] == eb for e in l["events"])
                     and l["peak_chars"] > 2000),
                    key=lambda l: -l["peak_chars"])
        ixpage(f"new-{eb}", f"New topics in the {EDITION_LABEL[eb]}", [lrow(l) for l in ls],
               "<th>Topic</th><th class=num>Eds</th><th class=num>Peak chars</th>")
    dropped = sorted((l for l in lineages
                      if any(e["event"] in ("DROPPED_AFTER", "BECOMES_REDIRECT") for e in l["events"])
                      and l["peak_chars"] > 5000), key=lambda l: -l["peak_chars"])
    ixpage("dropped", "Topics dropped or merged away",
           [lrow(l, f'<td>{esc(" ".join(e["event"].replace("_"," ")+" "+e["eb"] for e in l["events"] if e["event"] in ("DROPPED_AFTER","BECOMES_REDIRECT")))}</td>')
            for l in dropped],
           "<th>Topic</th><th class=num>Eds</th><th class=num>Peak chars</th><th>Fate</th>")
    changed_rank.sort()
    ixpage("changed", "Most rewritten topics (min Jaccard across transitions)",
           [f'<tr><td><a href="{lineage_url(k,1)}">{esc(d[:50])}</a></td>'
            f'<td class="num">{j:.2f}</td><td class="num">{pc:,}</td></tr>'
            for j, k, d, pc in changed_rank[:800]],
           "<th>Topic</th><th class=num>min J</th><th class=num>Peak chars</th>")
    full = sorted((l for l in lineages if len(l["editions_present"]) == 8),
                  key=lambda l: -l["peak_chars"])
    ixpage("fullrun", "Topics present in all 8 main editions", [lrow(l) for l in full],
           "<th>Topic</th><th class=num>Eds</th><th class=num>Peak chars</th>")
    tre = sorted((l for l in lineages if l["peak_chars"] > 100000), key=lambda l: -l["peak_chars"])
    ixpage("treatises", "Treatise-scale texts (peak > 100k chars)", [lrow(l) for l in tre],
           "<th>Topic</th><th class=num>Eds</th><th class=num>Peak chars</th>")

    letters = " ".join(f'<a href="ix/az-{c}.html">{c}</a>'
                       for c in sorted({l["key"][0] for l in lineages}))
    news = " · ".join(f'<a href="ix/new-{eb}.html">{EDITION_LABEL[eb]}</a>' for eb in MAIN_EDITIONS[1:])
    body = (f"<h1>Encyclopaedia Britannica, 1771–1860</h1>"
            f"<p>{len(lineages):,} topics traced across 10 edition-units "
            f"({n_pages:,} articles). Generated from the NLS digitised corpus.</p>"
            f"<h2>Browse</h2><p>{letters}</p>"
            f'<p><a href="ix/fullrun.html">Full-run topics</a> · '
            f'<a href="ix/treatises.html">Treatises</a> · '
            f'<a href="ix/changed.html">Most rewritten</a> · '
            f'<a href="ix/dropped.html">Dropped &amp; merged</a></p>'
            f"<h2>New topics by edition</h2><p>{news}</p>"
            f'<h2>Search</h2><div id="search"></div>'
            f'<link href="pagefind/pagefind-ui.css" rel="stylesheet">'
            f'<script src="pagefind/pagefind-ui.js"></script>'
            f'<script>window.addEventListener("DOMContentLoaded",()=>{{'
            f'if(window.PagefindUI)new PagefindUI({{element:"#search",showSubResults:true'
            + (f',mergeIndex:[{{bundlePath:"{sorted(set(SITE_ARTICLES.values()))[0]}/pagefind/"}},'
               f'{{bundlePath:"{sorted(set(SITE_ARTICLES.values()))[1]}/pagefind/"}}]'
               if DEPLOY else "")
            + f'}});}});</script>')
    (out / "index.html").write_text(page("Encyclopaedia Britannica 1771–1860", body, 0))
    print(f"article pages: {n_pages:,}   lineage pages: {len(lineages):,}   "
          f"sketches: {len(sketches):,}   changed-ranked: {len(changed_rank):,}")


if __name__ == "__main__":
    main()
