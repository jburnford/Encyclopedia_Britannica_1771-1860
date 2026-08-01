#!/usr/bin/env python3
"""Build a targeted repair queue from cross-edition sandwich gaps.

A lineage present in edition N-1 AND N+1 but absent in N is very unlikely to
be a genuine editorial deletion-and-restoration; it is almost always a parse
miss in N. Measured gap rates (2026-07-31):

    EB.4   7.7%    EB.5   3.9%    EB.9   2.5%
    EB.10  2.1%    EB.11  2.3%    EB.15 10.4%   <-- outlier

EB.15 (7th ed., 1842) runs 4-5x its neighbours, which confounds the genuine
decline in cross-referencing seen in that edition. This script emits the gap
list with the neighbouring editions' evidence and the EB.15 volume the entry
should fall in, so the misses can be hunted directly in the page images.

Usage: python3 scripts/gap_queue_eb15.py [--eb EB.15] [--out gap_queue_<eb>.json]
"""
import argparse
import json
import re

import duckdb

SEQ = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="britannica.duckdb")
    ap.add_argument("--eb", default="EB.15")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out = args.out or f"gap_queue_{args.eb.replace('.', '')}.json"
    con = duckdb.connect(args.db, read_only=True)

    i = SEQ.index(args.eb)
    prev, nxt = SEQ[i - 1], SEQ[i + 1]

    pres = {}
    for eb in (prev, args.eb, nxt):
        pres[eb] = {r[0] for r in con.execute(
            "SELECT DISTINCT lineage_key FROM articles "
            "WHERE eb=? AND lineage_key IS NOT NULL", [eb]).fetchall()}
    gap = sorted((pres[prev] & pres[nxt]) - pres[args.eb])

    disp = dict(con.execute("SELECT key, display FROM lineages").fetchall())
    # alpha ranges of the target edition's volumes, to localise each miss
    vols = con.execute(
        "SELECT volume_num, alpha_range, identifier FROM volumes "
        "WHERE eb=? ORDER BY volume_num", [args.eb]).fetchall()

    # Volume alpha_ranges are truncated ("Navigation-PAN"), so comparing the
    # key against both ends is unreliable: a first-letter fallback put
    # PRINCIPATO in the volume *ending* at PAN (N <= P <= P). Since the
    # volumes tile A-Z in order, the correct volume is simply the last one
    # whose lower bound does not exceed the key.
    starts = []
    for vn, rng, ident in vols:
        if rng and "-" in rng:
            lo = rng.split("-", 1)[0].strip().upper()
            lo = re.sub(r"[^A-Z]", "", lo)
            if lo:
                starts.append((vn, lo, rng, ident))
    starts.sort(key=lambda t: t[0])

    def locate(key):
        """Which volume of the target edition should contain this headword."""
        best = None
        for vn, lo, rng, ident in starts:
            if lo <= key:
                best = {"volume_num": vn, "alpha_range": rng, "identifier": ident}
            else:
                break
        return best

    rows = []
    for k in gap:
        ev = {}
        for eb in (prev, nxt):
            r = con.execute(
                "SELECT headword, type, char_count, printed_page_start, "
                "is_cross_reference FROM articles WHERE eb=? AND lineage_key=? "
                "ORDER BY char_count DESC LIMIT 1", [eb, k]).fetchone()
            if r:
                ev[eb] = {"headword": r[0], "type": r[1], "chars": r[2],
                          "printed_page": r[3], "is_redirect": bool(r[4])}
        # Neighbour records over ~100k chars are usually mega-articles
        # (BRITAIN, ROME) or swallow blobs; either way their size says
        # nothing about the missing EB.15 entry, so cap before ranking.
        sizes = [min(v["chars"] or 0, 100_000) for v in ev.values()]
        rows.append({"key": k, "display": disp.get(k, k),
                     "expected_in": locate(k), "evidence": ev,
                     "rank_size": min(sizes) if sizes else 0,
                     "neighbour_oversized": any(
                         (v["chars"] or 0) > 100_000 for v in ev.values())})

    # a miss that is a substantial article in BOTH neighbours is the highest
    # value to recover; short redirect stubs are the long tail
    rows.sort(key=lambda r: -r["rank_size"])

    json.dump({"eb": args.eb, "prev": prev, "next": nxt,
               "n_gaps": len(rows), "items": rows},
              open(out, "w"), indent=1)

    subst = [r for r in rows if r["rank_size"] >= 1000]
    over = [r for r in rows if r["neighbour_oversized"]]
    print(f"{args.eb}: {len(rows)} sandwich gaps vs {prev}/{nxt}")
    print(f"  substantial in both neighbours (>=1000 chars): {len(subst)}")
    print(f"  with an oversized (>100k) neighbour, check those too: {len(over)}")
    print(f"  wrote {out}\n")
    print("  top 20 by smallest-neighbour size (capped):")
    for r in rows[:20]:
        sz = {e: v["chars"] for e, v in r["evidence"].items()}
        v = r["expected_in"]
        print(f"    {r['display'][:30]:32} {str(sz)[:46]:48} vol {v['volume_num'] if v else '?'}")
    con.close()


if __name__ == "__main__":
    main()
