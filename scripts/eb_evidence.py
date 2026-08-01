#!/usr/bin/env python3
"""Evidence tools for citing the corpus: read, verify, diff, count.

The report-writing rules these serve (see memory/roadmap): every claim
cites an article version; every quotation is string-verified against the
stored text; every trend claim gets a corpus baseline. These four
subcommands are that protocol as code, and later become the agent's tools.

  article   metadata + treatise outline + section text for one version.
            Sections are located by matching outline labels in the body,
            each with its own NLS page-image deep link.
  quote     verify a quotation against the stored text of a lineage
            (normalized exact match, then fuzzy fallback with a score);
            returns edition, offset, context, and an NLS page link
            estimated from the quote's position in the article.
  worddiff  word-level added/dropped runs between two editions of a
            topic -- makes the quiet edits inside "light revisions"
            visible, which the Jaccard verdict and the LLM summary
            both hide.
  mentions  per-edition mention counts for names/terms across all
            article bodies (word-boundary regex, DuckDB scan), with
            per-10M-char normalization -- reception history as a query.

Examples:
  python3 scripts/eb_evidence.py article THEOLOGY --eb EB.5
  python3 scripts/eb_evidence.py article THEOLOGY --eb EB.5 --section 3
  python3 scripts/eb_evidence.py quote "negative species of philosophy" SCEPTICISM
  python3 scripts/eb_evidence.py worddiff MIRACLES --from-eb EB.4 --to-eb EB.5
  python3 scripts/eb_evidence.py mentions Hume Gibbon Voltaire Paine
"""
import argparse
import difflib
import itertools
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lineage_health import HealthChecker, EB_ORDER, EB_ORDINAL

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARTICLE_DATA = os.path.join(REPO, "article_data")
DB = os.path.join(REPO, "britannica.duckdb")

_HC = None


def hc():
    global _HC
    if _HC is None:
        _HC = HealthChecker()
    return _HC


def read_record(ref):
    """ref is '<file>.jsonl:<n>' with n 0-BASED (build_lineages convention)."""
    fname, _, lineno = ref.rpartition(":")
    with open(os.path.join(ARTICLE_DATA, fname)) as fh:
        line = next(itertools.islice(fh, int(lineno), None))
    return json.loads(line)


def member_for(name, eb):
    """Largest non-redirect member of the lineage in the given edition."""
    key = hc().resolve(name)
    if key is None:
        sys.exit(f"no lineage found for {name!r}")
    l = hc().lineages[key]
    ms = [m for m in l["members"] if m["eb"] == eb and m.get("ref")]
    if not ms:
        have = sorted({m["eb"] for m in l["members"]},
                      key=lambda e: EB_ORDER.index(e) if e in EB_ORDER else 99)
        sys.exit(f"{l['display']} has no record in {eb}; present in "
                 f"{', '.join(have)}")
    ms.sort(key=lambda m: (m.get("type") == "redirect", -(m["chars"] or 0)))
    return key, l, ms[0]


def nls_link(identifier, image_page):
    if not (identifier and image_page):
        return None
    return ("https://digital.nls.uk/encyclopaedia-britannica/archive/"
            f"{identifier}#?c=0&m=0&s=0&cv={int(image_page) - 1}")


def norm_text(s):
    """Normalization for quote matching: case, ligatures, long-s residue,
    curly quotes, all whitespace runs -> single space."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = (s.replace("ſ", "s").replace("æ", "ae").replace("œ", "oe")
         .replace("’", "'").replace("‘", "'")
         .replace("“", '"').replace("”", '"')
         .replace("-\n", "").replace("­", ""))
    s = re.sub(r"\s+", " ", s)
    return s.lower()


# --------------------------------------------------------------------------
def locate_sections(body, outline):
    """Best-effort char offsets for outline labels in the body text."""
    nb = norm_text(body)
    # map normalized offsets back to raw offsets
    raw_pos, positions = 0, []
    # build the same normalization walk to translate offsets: cheap proxy --
    # normalized text length tracks raw closely enough to bisect via search
    out = []
    search_from = 0
    for sec in outline:
        lab = norm_text(sec.get("label") or "")
        pos = nb.find(lab, search_from) if lab else -1
        if pos == -1 and lab:
            # tolerate OCR drift: try the first 40 chars of the label
            pos = nb.find(lab[:40], search_from)
        out.append(pos)
        if pos != -1:
            search_from = pos + 1
    return out, nb


def cmd_article(args):
    key, l, m = member_for(args.name, args.eb)
    d = read_record(m["ref"])
    body = d.get("body_text") or ""
    outline = d.get("outline") or []
    print(f"{d.get('headword')}  [{EB_ORDINAL.get(args.eb, args.eb)} ed., "
          f"{args.eb}]  lineage {key}")
    print(f"ref {m['ref']}  type {d.get('type')}  "
          f"{len(body):,} chars  printed pp. {d.get('printed_page_start')}"
          f"-{d.get('printed_page_end')}")
    link = nls_link(d.get("identifier"), d.get("image_page_start"))
    if link:
        print(f"NLS: {link}")
    health = hc().check(key)
    if health["verdict"] != "clean":
        print(f"HEALTH: {health['verdict'].upper()} -- "
              f"{[i['check'] for i in health['issues']]} "
              "(run lineage_health.py before citing)")

    if not outline:
        n = args.max_chars
        print(f"\n(no outline; first {n} chars)\n")
        print(body[:n])
        return

    offs, nb = locate_sections(body, outline)
    if args.section is None:
        print(f"\noutline ({len(outline)} sections; * = located in text):")
        for i, (sec, off) in enumerate(zip(outline, offs)):
            mark = "*" if off != -1 else " "
            print(f"  {i:3} {mark} L{sec.get('level')} p.{sec.get('printed_page')}"
                  f"  {sec.get('label')[:90]}")
        print("\nuse --section N for a section's text")
        return

    i = args.section
    if not (0 <= i < len(outline)):
        sys.exit(f"section out of range 0-{len(outline)-1}")
    sec = outline[i]
    start = offs[i]
    if start == -1:
        link = nls_link(d.get("identifier"), sec.get("image_page"))
        sys.exit(f"could not locate section label in body text; "
                 f"read the page image instead: {link}")
    nxt = next((o for o in offs[i + 1:] if o != -1), len(nb))
    # offsets are in normalized space; slice the normalized text (whitespace
    # differences only -- fine for reading, NOT the raw source for quoting)
    text = nb[start:nxt]
    print(f"\nSECTION {i}: {sec.get('label')}")
    print(f"printed p.{sec.get('printed_page')}  "
          f"NLS: {nls_link(d.get('identifier'), sec.get('image_page'))}")
    print(f"({len(text):,} chars normalized)\n")
    print(text[:args.max_chars])


# --------------------------------------------------------------------------
def cmd_quote(args):
    key = hc().resolve(args.name)
    if key is None:
        sys.exit(f"no lineage found for {args.name!r}")
    l = hc().lineages[key]
    q = norm_text(args.quote)
    ebs = [args.eb] if args.eb else [e for e in EB_ORDER
                                     if e in (l.get("editions_present") or [])]
    best = None
    for eb in ebs:
        try:
            _, _, m = member_for(args.name, eb)
        except SystemExit:
            continue
        d = read_record(m["ref"])
        body = d.get("body_text") or ""
        nb = norm_text(body)
        pos = nb.find(q)
        if pos != -1:
            frac = pos / max(len(nb), 1)
            p0, p1 = d.get("image_page_start"), d.get("image_page_end")
            page = (int(p0 + frac * (p1 - p0)) if p0 and p1 else p0)
            ctx = nb[max(0, pos - 120):pos + len(q) + 120]
            print(f"VERIFIED exact (normalized) in {eb} "
                  f"({EB_ORDINAL.get(eb, eb)} ed.), ref {m['ref']}")
            print(f"offset {pos:,}/{len(nb):,} "
                  f"(~{frac:.0%} through the article)")
            print(f"NLS (page estimated from offset): "
                  f"{nls_link(d.get('identifier'), page)}")
            print(f"\ncontext: ...{ctx}...")
            return
        # fuzzy fallback: best matching window
        sm = difflib.SequenceMatcher(None, q, nb, autojunk=False)
        blk = sm.find_longest_match(0, len(q), 0, len(nb))
        score = blk.size / max(len(q), 1)
        if best is None or score > best[0]:
            best = (score, eb, m, d, nb, blk)
    if best is None:
        sys.exit("no text found in any edition")
    score, eb, m, d, nb, blk = best
    ctx = nb[max(0, blk.b - 100):blk.b + blk.size + 100]
    print(f"NOT verified. best partial match: {score:.0%} of the quote, "
          f"in {eb} ({EB_ORDINAL.get(eb, eb)} ed.), ref {m['ref']}")
    print(f"matched fragment context: ...{ctx}...")
    print("\nDo not cite this quotation without reading the page image.")
    sys.exit(2)


# --------------------------------------------------------------------------
def cmd_worddiff(args):
    _, _, m1 = member_for(args.name, args.from_eb)
    _, _, m2 = member_for(args.name, args.to_eb)
    b1 = norm_text(read_record(m1["ref"]).get("body_text") or "").split()
    b2 = norm_text(read_record(m2["ref"]).get("body_text") or "").split()
    if max(len(b1), len(b2)) > 120_000:
        print(f"note: {len(b1):,} vs {len(b2):,} words -- this may take "
              "a minute", file=sys.stderr)
    sm = difflib.SequenceMatcher(None, b1, b2, autojunk=True)
    same = sum(b.size for b in sm.get_matching_blocks())
    print(f"{args.name}: {args.from_eb} ({len(b1):,} words) -> "
          f"{args.to_eb} ({len(b2):,} words); "
          f"{same/max(len(b1),1):.0%} of earlier retained")
    n_shown = 0
    C = args.context
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if (i2 - i1) < args.min_run and (j2 - j1) < args.min_run:
            continue
        pre = " ".join(b1[max(0, i1 - C):i1])
        if tag in ("delete", "replace") and (i2 - i1) >= args.min_run:
            frag = " ".join(b1[i1:min(i2, i1 + args.max_words)])
            more = f" [...{i2-i1-args.max_words} more]" if i2 - i1 > args.max_words else ""
            print(f"\n-- DROPPED @w{i1} ({i2-i1} words)  ...{pre} |")
            print(f"   {frag}{more}")
            n_shown += 1
        if tag in ("insert", "replace") and (j2 - j1) >= args.min_run:
            frag = " ".join(b2[j1:min(j2, j1 + args.max_words)])
            more = f" [...{j2-j1-args.max_words} more]" if j2 - j1 > args.max_words else ""
            print(f"\n++ ADDED @w{j1} ({j2-j1} words)  ...{pre} |")
            print(f"   {frag}{more}")
            n_shown += 1
        if n_shown >= args.max_runs:
            print(f"\n(stopped at {args.max_runs} runs; raise --max-runs)")
            break


# --------------------------------------------------------------------------
def cmd_mentions(args):
    import duckdb
    con = duckdb.connect(DB, read_only=True)
    sizes = dict(con.execute(
        "SELECT eb, sum(char_count) FROM articles GROUP BY eb").fetchall())
    ebs = [e for e in EB_ORDER if e in sizes]
    extra = sorted(e for e in sizes if e not in EB_ORDER)
    if args.all_units:
        ebs += extra
    hdr = f"{'term':<16}" + "".join(f"{EB_ORDINAL.get(e, e):>9}" for e in ebs)
    print(hdr + ("   (per-10M-char rate below counts)" if not args.raw else ""))
    for term in args.terms:
        flags = "" if args.case_sensitive else "(?i)"
        pat = flags + r"\b" + re.escape(term) + r"\b"
        rows = dict(con.execute(
            """SELECT eb, sum(len(regexp_extract_all(body, ?)))
               FROM article_text GROUP BY eb""", [pat]).fetchall())
        counts = [int(rows.get(e) or 0) for e in ebs]
        print(f"{term:<16}" + "".join(f"{c:>9,}" for c in counts))
        if not args.raw:
            rates = [c / (sizes[e] / 1e7) for c, e in zip(counts, ebs)]
            print(f"{'  rate':<16}" + "".join(f"{r:>9.1f}" for r in rates))
    con.close()


# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("article", help="read one version, by outline section")
    a.add_argument("name")
    a.add_argument("--eb", required=True)
    a.add_argument("--section", type=int, default=None)
    a.add_argument("--max-chars", type=int, default=6000)
    a.set_defaults(fn=cmd_article)

    q = sub.add_parser("quote", help="verify a quotation against the corpus")
    q.add_argument("quote")
    q.add_argument("name")
    q.add_argument("--eb", default=None)
    q.set_defaults(fn=cmd_quote)

    w = sub.add_parser("worddiff", help="word-level diff between editions")
    w.add_argument("name")
    w.add_argument("--from-eb", required=True)
    w.add_argument("--to-eb", required=True)
    w.add_argument("--min-run", type=int, default=4)
    w.add_argument("--context", type=int, default=8)
    w.add_argument("--max-words", type=int, default=80)
    w.add_argument("--max-runs", type=int, default=40)
    w.set_defaults(fn=cmd_worddiff)

    m = sub.add_parser("mentions", help="per-edition mention counts")
    m.add_argument("terms", nargs="+")
    m.add_argument("--case-sensitive", action="store_true")
    m.add_argument("--raw", action="store_true", help="counts only, no rates")
    m.add_argument("--all-units", action="store_true",
                   help="include supplement edition-units")
    m.set_defaults(fn=cmd_mentions)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
