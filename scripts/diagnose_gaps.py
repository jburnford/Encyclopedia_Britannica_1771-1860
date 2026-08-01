#!/usr/bin/env python3
"""Classify sandwich-gap items by likely cause, so repair effort is aimed right.

A lineage missing from edition N but present in N-1 and N+1 has three very
different causes, needing three different fixes:

  variant_spelling  the article IS in N, under an OCR/typographic variant that
                    normalised to a different lineage key. Not a parse miss at
                    all -- an ALIGNMENT miss. Fix in build_lineages.py (fuzzy
                    match / variant table), not in the parser.
  weld              the text is in N, absorbed into the alphabetically
                    preceding record, with its lemma still in headword
                    position. Fix by splitting (absorbed_detect.py ->
                    apply_absorbed_splits.py).
  absent            no trace at the right alphabetical slot while its
                    neighbours are present. Either a genuine editorial
                    omission in N, or a miss needing page-image inspection.

Ordering matters: variant_spelling is tested first because a variant that also
sorts next to a big record would otherwise be misfiled as a weld.

Usage: python3 scripts/diagnose_gaps.py [--queue gap_queue_EB15.json]
"""
import argparse
import bisect
import collections
import difflib
import json
import re
import unicodedata

import duckdb


def norm(s):
    s = (s or "").upper().replace("Æ", "AE").replace("Œ", "OE")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="britannica.duckdb")
    ap.add_argument("--queue", default="gap_queue_EB15.json")
    ap.add_argument("--eb", default="EB.15")
    ap.add_argument("--ratio", type=float, default=0.88,
                    help="SequenceMatcher ratio for a variant-spelling match")
    args = ap.parse_args()
    con = duckdb.connect(args.db, read_only=True)
    gq = json.load(open(args.queue))

    recs = con.execute(
        "SELECT ref, base_headword, headword, char_count FROM articles "
        "WHERE eb=? AND base_headword IS NOT NULL "
        "AND headword NOT LIKE 'DISSERTATION%'", [args.eb]).fetchall()
    tab = sorted(((norm(b), ref, hw, cc) for ref, b, hw, cc in recs),
                 key=lambda r: r[0])
    skeys = [r[0] for r in tab]
    by_prefix = collections.defaultdict(list)
    for k in skeys:
        by_prefix[k[:2]].append(k)

    bodies = {}

    def body(ref):
        if ref not in bodies:
            f, ln = ref.rsplit(":", 1)
            ln = int(ln)
            with open("article_data/" + f) as fh:
                for i, line in enumerate(fh):   # 0-based
                    if i == ln:
                        bodies[ref] = json.loads(line).get("body_text") or ""
                        break
        return bodies.get(ref, "")

    counts = collections.Counter()
    for item in gq["items"]:
        k = item["key"]
        cause, detail = "absent", None

        # 1. variant spelling already present in this edition
        cands = [x for x in by_prefix.get(k[:2], [])
                 if abs(len(x) - len(k)) <= 2 and x != k
                 and difflib.SequenceMatcher(None, k, x).ratio() >= args.ratio]
        if cands:
            cause, detail = "variant_spelling", cands[:3]
        else:
            # 2. welded into the alphabetically preceding record
            j = bisect.bisect_left(skeys, k)
            for nk, ref, hw, cc in tab[max(0, j - 2):j]:
                b = re.sub(r"[^A-Za-z(,. ]", " ", body(ref)).upper()
                if re.search(r"\b" + re.escape(k) + r"\s*[,.(]", b):
                    cause = "weld"
                    detail = {"absorber": hw, "chars": cc, "ref": ref}
                    break
        item["likely_cause"] = cause
        item["cause_detail"] = detail
        counts[cause] += 1
        if item["rank_size"] >= 1000:
            counts[cause + "_substantial"] += 1

    json.dump(gq, open(args.queue, "w"), indent=1)

    n = len(gq["items"])
    print(f"{args.eb}: {n} sandwich gaps classified\n")
    print(f"{'cause':18} {'all':>6} {'>=1000 chars':>14}")
    for c in ("variant_spelling", "weld", "absent"):
        print(f"{c:18} {counts[c]:6} {counts[c+'_substantial']:14}")
    print(f"\nwrote diagnosis back into {args.queue}")
    print("\nNote: variant_spelling is a fuzzy test and over-triggers on real "
          "distinct words (MILK~MILKY, DACE~DANCE). Treat it as an upper "
          "bound and confirm before bulk-applying.")


if __name__ == "__main__":
    main()
