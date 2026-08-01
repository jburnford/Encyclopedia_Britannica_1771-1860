#!/usr/bin/env python3
"""Adjudicate sandwich gaps against the RAW OCR, upstream of the parser.

The question for every gap is: did the edition not print this article, or did
the parser fail to find it? The parsed records cannot answer that -- they are
the thing under suspicion. The OCR page text can, because it is one stage
earlier in the pipeline.

Method: for each gap, search the expected volume's pages.jsonl for the
headword in headword position -- an ALL-CAPS run at a sentence/line boundary,
allowing multi-word headwords (the OLYMPIC GAMES case) and not requiring a
trailing delimiter (the rule that made the parser miss it in the first place).

  in_ocr    = the text IS on the page; the parser lost it -> PARSER DEFECT
  not_in_ocr= the edition genuinely does not print it      -> EDITORIAL

Validated against three user page-image checks (2026-07-31):
  OLYMPIC GAMES -> present  (welded into OLYMPIAD)
  PRINCIPATO CITRA -> absent
  ANABLEPS -> absent
  MOVEMENT -> absent (page 594 runs MOUZILLON -> MOXA directly)

Usage: python3 scripts/verify_gaps_ocr.py [--eb EB.15]
"""
import argparse
import collections
import glob
import json
import os
import re
import unicodedata

import duckdb


def norm(s):
    s = (s or "").upper().replace("Æ", "AE").replace("Œ", "OE")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


def headword_pattern(forms):
    """ALL-CAPS run at a line/sentence boundary; multi-word tolerated."""
    pats = []
    for f in forms:
        toks = [t.upper() for t in re.findall(r"[A-Za-z]+", f or "") if len(t) > 1]
        if not toks:
            continue
        # allow OCR to split/join with spaces, hyphens or newline escapes
        body = r"[\s\\n\-]+".join(re.escape(t) for t in toks)
        pats.append(re.compile(r"(?:^|[.;:!?*>\]]|\\n)\s*" + body + r"\b"))
    return pats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="britannica.duckdb")
    ap.add_argument("--queue", default="gap_queue_EB15.json")
    ap.add_argument("--eb", default="EB.15")
    ap.add_argument("--output-dir", default="output")
    ap.add_argument("--out", default="gap_ocr_verdicts_EB15.json")
    args = ap.parse_args()
    con = duckdb.connect(args.db, read_only=True)
    gq = json.load(open(args.queue))

    # group gaps by the volume that should contain them
    by_vol = collections.defaultdict(list)
    unplaced = 0
    for it in gq["items"]:
        v = it.get("expected_in")
        if not v:
            unplaced += 1
            continue
        by_vol[v["identifier"]].append(it)
    print(f"{len(gq['items'])} gaps; {len(by_vol)} volumes; unplaced {unplaced}")

    results = {}
    for ident, items in sorted(by_vol.items()):
        path = os.path.join(args.output_dir, args.eb, ident, "pages.jsonl")
        if not os.path.exists(path):
            hits = glob.glob(os.path.join(args.output_dir, "*", ident, "pages.jsonl"))
            path = hits[0] if hits else None
        if not path:
            for it in items:
                results[it["key"]] = {"ocr": "no_volume", "display": it["display"]}
            continue
        # one big uppercased blob per volume: gaps are rare, volumes are ~880
        # pages, so per-volume load beats per-gap seeking
        blob = []
        with open(path) as fh:
            for line in fh:
                blob.append(line)
        text = "".join(blob).upper()

        for it in items:
            forms = {it["display"]}
            for v in (it.get("evidence") or {}).values():
                if v.get("headword"):
                    forms.add(v["headword"])
            pats = headword_pattern(forms)
            hit = None
            for p in pats:
                m = p.search(text)
                if m:
                    hit = text[max(0, m.start() - 80):m.start() + 200]
                    break
            results[it["key"]] = {
                "display": it["display"],
                "ocr": "in_ocr" if hit else "not_in_ocr",
                "classified": it.get("likely_cause"),
                "rank_size": it["rank_size"],
                "context": hit[:260] if hit else None,
            }
        print(f"  {ident}: {len(items)} gaps checked", flush=True)

    json.dump(results, open(args.out, "w"), indent=1)

    print(f"\n=== OCR adjudication of {len(results)} gaps ===")
    tally = collections.Counter(r["ocr"] for r in results.values())
    for k, v in tally.most_common():
        print(f"  {k:12} {v:5}  ({100*v/len(results):.1f}%)")

    print("\n=== by prior classification ===")
    cross = collections.Counter(
        (r.get("classified"), r["ocr"]) for r in results.values())
    for (c, o), n in sorted(cross.items(), key=lambda x: -x[1]):
        print(f"  {str(c):18} -> {o:12} {n:5}")

    print("\n=== by size band (in_ocr = parser defect) ===")
    bands = [("stub (<200)", 0, 200), ("short (200-1k)", 200, 1000),
             ("substantial (>=1k)", 1000, 10**9)]
    for name, lo, hi in bands:
        sel = [r for r in results.values() if lo <= (r.get("rank_size") or 0) < hi]
        n_in = sum(1 for r in sel if r["ocr"] == "in_ocr")
        if sel:
            print(f"  {name:20} n={len(sel):5}  in_ocr={n_in:5} "
                  f"({100*n_in/len(sel):.1f}%)")


if __name__ == "__main__":
    main()
