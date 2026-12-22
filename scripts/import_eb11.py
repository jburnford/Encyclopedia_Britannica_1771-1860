#!/usr/bin/env python3
"""Import the 11th edition (1910-11) from the britannica11.org corpus.

Source: britannica11 articles.jsonl (CC BY-SA 4.0; text from Wikisource).
Output: one JSONL per volume in the article_data record schema, plus fields the
site needs for this edition (source_links, notice, contributors, attribution).

Edition code is ED11. NOT EB.11: that NLS shelfmark is the 6th edition.

Run: python3 scripts/import_eb11.py --articles articles.jsonl \
        --ws-index <dir of Wikisource idxNN.html> --lineages lineages_v4.jsonl \
        --out <dir>        (needs pandoc)
"""
import argparse
import html
import json
import re
import subprocess
import unicodedata
import urllib.parse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CODE = "ED11"
PANDOC = ["pandoc", "-f", "commonmark+pipe_tables+footnotes+tex_math_dollars+raw_html",
          "-t", "html", "--mathml", "--wrap=none"]
IMG = re.compile(r"!\[([^\]]*)\]\((.+?\.(?:jpe?g|png|svg|gif))\)", re.I)
XREF = re.compile(r"\[([^\[\]]*)\]\(([\w-]+)\.json\)")
OKTAG = re.compile(r"<(/?)(sub|sup|table|tr|td|th|caption|br|b|i)((?:\s[^<>]*)?)/?>", re.I)
SPAN = re.compile(r'\b(colspan|rowspan)="?(\d+)"?', re.I)
TABLE = re.compile(r"<table\b.*?</table>", re.S | re.I)
ROMAN = r"(?:X{0,3}(?:IX|IV|V?I{1,3}|V|X))"
NOT_FORENAME = {"THE", "OF", "AND", "OR", "IN", "LAW", "SEE", "BATTLE", "SIEGE", "TREATY"}


def norm(s):  # same key as build_lineages.norm_headword
    s = (s or "").upper().replace("Æ", "AE").replace("Œ", "OE").replace("ß", "SS")
    s = unicodedata.normalize("NFKD", s)
    return re.sub(r"[^A-Z]", "", "".join(c for c in s if not unicodedata.combining(c)))


def commons_img(m):
    alt, name = m[1], m[2].strip()
    q = urllib.parse.quote(name.replace(" ", "_"))
    svg = name.lower().endswith(".svg")
    src = f"https://commons.wikimedia.org/wiki/Special:FilePath/{q}" + ("" if svg else "?width=500")
    alt = "" if alt == name else html.escape(alt, quote=True)
    img = f'<img class="{"glyph" if svg else "fig"}" loading="lazy" src="{src}" alt="{alt}">'
    return img if svg else f'<a class="figlink" href="https://commons.wikimedia.org/wiki/File:{q}">{img}</a>'


def clean_tag(m):
    if m[2].lower() == "br":
        return "<br>"
    attrs = "" if m[1] else "".join(f' {a.lower()}="{n}"' for a, n in SPAN.findall(m[3]))
    return f"<{m[1]}{m[2].lower()}{attrs}>"


def to_html_source(md, url_of):
    """Escape stray '<', keep a small tag whitelist, resolve links and images."""
    keep = []

    def stash(s):
        keep.append(s)
        return f"\x02{len(keep) - 1}\x03"
    md = IMG.sub(lambda m: stash(commons_img(m)), md)
    math = re.compile(r"\$\$.+?\$\$|(?<![\\\w$])\$(?=\S)[^$\n]*?(?<=\S)\$(?!\d)", re.S)
    md = math.sub(lambda m: stash(m[0]), md)
    md = OKTAG.sub(lambda m: stash(clean_tag(m)), md)
    md = md.replace("<", "&lt;")

    def link(m):
        u = url_of.get(m[2])
        return f"[{m[1]}]({u})" if u else m[1]
    md = XREF.sub(link, md)
    md = re.sub("\x02(\\d+)\x03", lambda m: keep[int(m[1])], md)

    def table(m):  # CommonMark leaves markdown inside HTML blocks untouched
        t = re.sub(r"\[([^\[\]]*)\]\((\.\./[^)\s]+)\)", r'<a href="\2">\1</a>', m[0])
        t = re.sub(r"\[\^(\w+)\]", lambda n: (in_table.add(n[1]), f"<sup>[{n[1]}]</sup>")[1], t)
        t = re.sub(r"\*\*([^*<>]+)\*\*", r"<b>\1</b>", t)
        t = re.sub(r"\*([^*<>]+)\*", r"<i>\1</i>", t)
        return "\n\n" + re.sub(r"\n\s*\n", "\n", t) + "\n\n"
    in_table = set()
    md = TABLE.sub(table, md)
    # pandoc drops notes nothing cites; keep those cited only inside HTML tables
    for n in sorted(in_table, key=lambda x: (len(x), x)):
        if not re.search(rf"\[\^{n}\](?!:)", md):
            md = re.sub(rf"^\[\^{n}\]:[ \t]*", f"<sup>[{n}]</sup> ", md, flags=re.M)
    return md


def plain(md):
    t = IMG.sub(" ", md)
    t = re.sub(r"\[([^\[\]]*)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^\|(?:\s*:?-+:?\s*\|)+\s*$", "", t, flags=re.M)
    t = OKTAG.sub("", t)
    t = re.sub(r"^\[\^[^\]]+\]:", "", t, flags=re.M)
    t = re.sub(r"\[\^[^\]]+\]", "", t)
    t = re.sub(r"^#+ ", "", t, flags=re.M).replace("|", " ").replace("*", "")
    return "\n".join(x for x in (re.sub(r"[ \t]+", " ", l).strip() for l in t.split("\n")) if x)


def pandoc(src):
    r = subprocess.run(PANDOC, input=src, capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError(r.stderr[:300])
    return r.stdout


def ws_pages(d):
    """(volume, printed page) -> (djvu page, proofread level) from saved index pages."""
    out = {}
    for f in sorted(Path(d).glob("idx*.html")):
        v = int(re.search(r"(\d+)", f.name)[1])
        for a, lab in re.findall(r"(<a [^>]*>)([^<]*)", f.read_text()):
            n = re.search(r"djvu/(\d+)", a)
            if n and "EB1911" in a and lab.strip().isdigit():
                q = re.search(r"quality(\d)", a)
                out.setdefault((v, int(lab)), (int(n[1]), int(q[1]) if q else None))
    return out


class Keys:
    """Resolve an 11th-edition title to the lineage key editions 1-8 already use."""

    def __init__(self, path):
        self.keys, cand = set(), defaultdict(Counter)
        for l in map(json.loads, open(path)):
            self.keys.add(l["key"])
            for h in [l["display"]] + [m["headword"] for m in l["members"] if not m["is_redirect"]]:
                cand[norm(h)][l["key"]] += 1
                m = re.match(r"(.+?),?\s+S(?:AIN)?T\.?$", h, re.I)   # "ANDREWS, St"
                if m:
                    cand["ST" + norm(m[1])][l["key"]] += 1
        self.alias = {a: next(iter(c)) for a, c in cand.items() if len(c) == 1}

    def base(self, title):
        t = re.sub(r"\([^)]*\)", " ", title).strip()
        pre = t.split(",")[0].strip()
        full = norm(pre)
        if full in self.keys:
            return pre
        if "," not in t and self.alias.get(full):
            return self.alias[full]
        m = re.match(rf"(.+?)\s+{ROMAN}\.?$", pre)
        if m and norm(m[1]) in self.keys:
            return m[1]
        return pre


def main():
    ap = argparse.ArgumentParser()
    for a in ("--articles", "--ws-index", "--lineages", "--out"):
        ap.add_argument(a, required=True)
    ap.add_argument("--jobs", type=int, default=12)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    K, WS = Keys(a.lineages), ws_pages(a.ws_index)
    vols = defaultdict(list)
    for r in map(json.loads, open(a.articles)):
        vols[r["volume"]].append(r)
    url_of, title_of = {}, {}
    for v, rows in vols.items():
        # order within a page is not recorded in the source; use the alphabet
        rows.sort(key=lambda r: (r["page_start"] or 0, r["type"] == "plate", norm(r["title"])))
        for i, r in enumerate(rows):
            url_of[r["id"]] = f"../ed11v{v:02d}/{i}.html"
            title_of[r["id"]] = r["title"]
    stats = Counter()

    def convert(r):
        v, p0 = r["volume"], r["page_start"] or 0
        p1 = max(p0, r.get("page_end") or p0)
        plate = r["type"] == "plate"
        text = plain(r["markdown"])
        body = pandoc(to_html_source(r["markdown"], url_of))
        redirect = (not plate and len(text) < 200 and
                    bool(re.match(r"(?:[^.]{0,90}[.,;:]\s*)?\(?see\b", text, re.I)))
        # a redirect needs a target; the display text is a fallback
        refs = [title_of.get(x["to"], x["display"]) for x in r["xrefs"]] if redirect else []
        redirect = redirect and bool(refs)
        pages = [(v, p) for p in range(p0, p1 + 1)]
        un = [p for _, p in pages if WS.get((v, p), (0, 3))[1] in (1, 2)]
        notice = None
        if un:
            notice = ("Not yet proofread: volunteers at Wikisource have not checked "
                      + ("the page this article is on" if len(pages) == 1 else
                         "any of this article’s pages" if len(un) == len(pages) else
                         f"{len(un)} of the {len(pages)} pages this article runs across")
                      + ", so expect some transcription errors.")
        dj = WS.get((v, p0), (None,))[0]
        links = [["page scan at Wikisource ↗",
                  f"https://en.wikisource.org/wiki/Page:EB1911_-_Volume_{v:02d}.djvu/{dj}"]] if dj else []
        links.append(["britannica11.org ↗", r["url"]])
        stats["plates" if plate else "redirects" if redirect else "articles"] += 1
        stats["with notice"] += bool(un)
        stats["no scan link"] += not dj
        return {
            "headword": r["title"], "base_headword": "" if plate else K.base(r["title"]),
            "qualifier": None, "type": "plate" if plate else "article",
            "detected_by": "britannica11", "is_cross_reference": redirect,
            "volume_num": v, "eb_code": CODE, "identifier": f"ed11v{v:02d}",
            "alpha_range": None, "printed_page_start": p0, "printed_page_end": p1,
            "image_page_start": None, "image_page_end": None,
            "body_text": text, "body_html": body, "cross_refs": refs[:3],
            "char_count": len(text), "source_links": links, "notice": notice,
            "contributors": [c["name"] for c in r.get("contributors") or [] if c.get("name")],
            "provenance": {"source": "britannica11.org", "source_id": r["id"],
                           "licence": "CC BY-SA 4.0"},
        }
    with ThreadPoolExecutor(a.jobs) as ex:
        for v, rows in sorted(vols.items()):
            recs = list(ex.map(convert, rows))
            arts = [norm(r["title"]) for r in rows if r["type"] != "plate"]
            name = f"{CODE}_ed11_v{v:02d}_{arts[0][:12]}-{arts[-1][:12]}_ed11v{v:02d}.jsonl"
            with open(out / name, "w") as f:
                for r in recs:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            print(name, len(recs), flush=True)
    print(dict(stats))


if __name__ == "__main__":
    main()
