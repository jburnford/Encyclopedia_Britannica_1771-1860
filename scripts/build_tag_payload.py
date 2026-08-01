#!/usr/bin/env python3
"""Build the domain-tagging batch payload: one row per lineage.

The precision layer over the multi-modal rosters (build_domain_roster.py is
recall-first and over-includes by design). Each lineage gets its display
name, spelling variants, edition span, and the opening of its largest
article; the Nibi batch (run_tag_batch.py) assigns a primary knowledge
domain, optional secondaries, and an entity type.

Entity type matters beyond rosters: Finding 8 showed three statistical gates
could not tell a person from a place (BIE the painter vs BIEL the town) --
a stored entity_type would have caught every one of those false merges.

Usage: python3 scripts/build_tag_payload.py [--out tag_payload.jsonl]
"""
import argparse
import json
import sys

import duckdb


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="britannica.duckdb")
    ap.add_argument("--lineages", default="lineages_v4.jsonl")
    ap.add_argument("--out", default="tag_payload.jsonl")
    ap.add_argument("--excerpt-chars", type=int, default=700)
    args = ap.parse_args()

    con = duckdb.connect(args.db, read_only=True)

    # best member per lineage: prefer non-redirects, then largest
    best = dict(con.execute("""
        SELECT lineage_key, ref FROM (
            SELECT lineage_key, ref,
                   row_number() OVER (PARTITION BY lineage_key
                       ORDER BY is_redirect ASC, chars DESC NULLS LAST) rn
            FROM lineage_members WHERE ref IS NOT NULL)
        WHERE rn = 1""").fetchall())

    # executemany is row-by-row and stalls at scale (see build_store.py);
    # register a DataFrame instead
    import pandas as pd
    con.register("_want", pd.DataFrame({"ref": list(best.values())}))
    openings = dict(con.execute(f"""
        SELECT t.ref, substr(t.body, 1, {args.excerpt_chars})
        FROM article_text t JOIN _want w USING (ref)""").fetchall())

    n = 0
    with open(args.out, "w") as out:
        for line in open(args.lineages):
            l = json.loads(line)
            ref = best.get(l["key"])
            body = (openings.get(ref) or "").strip()
            variants = [v for v in (l.get("name_variants") or [])
                        if v and v != l.get("display")][:4]
            out.write(json.dumps({
                "id": l["key"],
                "display": l.get("display") or l["key"],
                "variants": variants,
                "editions": ",".join(l.get("editions_present") or []),
                "peak_chars": l.get("peak_chars") or 0,
                "excerpt": body,
            }, ensure_ascii=False) + "\n")
            n += 1

    print(f"wrote {n} rows -> {args.out}", file=sys.stderr)
    miss = n - sum(1 for r in best.values() if r in openings)
    print(f"rows without an excerpt: {miss}", file=sys.stderr)


if __name__ == "__main__":
    main()
