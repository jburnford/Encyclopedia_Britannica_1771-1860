#!/usr/bin/env python3
"""Weld detection v2 -- finds absorbed articles the v1 test structurally could not.

v1 (in diagnose_gaps.py) searched the preceding record's body for
    <KEY> followed by a comma/period/paren
which can never match a MULTI-WORD headword: the lineage key for "OLYMPIC
GAMES" is OLYMPIC, and the text reads "OLYMPIC GAMES were solemn games...",
so the delimiter never sits where the pattern expects it. Every multi-word
headword was therefore misfiled as `absent` -- i.e. as genuine editorial
omission -- which is exactly the bucket the EB.15 question turns on.

v2 searches for the neighbouring editions' *display* headword as printed,
anchored to a sentence boundary, and does not require a trailing delimiter.
It also widens the alphabetical window, since a weld can swallow several
entries at once.

Found by user inspection of gap_verify_EB15.html (OLYMPIC GAMES, 2026-07-31).

Usage: python3 scripts/weld_detect_v2.py [--queue gap_queue_EB15.json]
"""
import argparse
import bisect
import collections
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
    ap.add_argument("--window", type=int, default=4,
                    help="how many preceding records to search")
    ap.add_argument("--out", default="weld_candidates_v2.json")
    args = ap.parse_args()
    con = duckdb.connect(args.db, read_only=True)
    gq = json.load(open(args.queue))

    recs = con.execute(
        "SELECT ref, base_headword, headword, char_count FROM articles "
        "WHERE eb=? AND base_headword IS NOT NULL "
        "AND headword NOT LIKE 'DISSERTATION%'", [args.eb]).fetchall()
    # recs rows are (ref, base_headword, headword, char_count)
    tab = sorted(((norm(r[1]), r[0], r[2], r[3]) for r in recs),
                 key=lambda t: t[0])
    skeys = [r[0] for r in tab]

    bodies = {}

    def body(ref):
        if ref not in bodies:
            f, ln = ref.rsplit(":", 1)
            ln = int(ln)
            with open("article_data/" + f) as fh:
                for i, line in enumerate(fh):
                    if i == ln:
                        bodies[ref] = json.loads(line).get("body_text") or ""
                        break
        return bodies.get(ref, "")

    found, counts = [], collections.Counter()
    for item in gq["items"]:
        k = item["key"]
        # the printed forms this article carries in the neighbouring editions
        forms = {item["display"]}
        for v in (item.get("evidence") or {}).values():
            if v.get("headword"):
                forms.add(v["headword"])
        # an all-caps run at a sentence boundary, no trailing delimiter needed
        pats = []
        for f in forms:
            toks = [t for t in re.findall(r"[A-Za-z]+", f) if t]
            if not toks:
                continue
            pats.append(re.compile(
                r"(?:^|[.;:!?]\s+|\n\s*)" +
                r"[\s\-]*".join(re.escape(t.upper()) for t in toks) + r"\b"))
        if not pats:
            continue

        j = bisect.bisect_left(skeys, k)
        hit = None
        for nk, ref, hw, cc in tab[max(0, j - args.window):j]:
            b = body(ref)
            if not b:
                continue
            up = b.upper()
            for p in pats:
                m = p.search(up)
                if m:
                    hit = {"absorber": hw, "absorber_ref": ref,
                           "absorber_chars": cc, "offset": m.start(),
                           "context": b[max(0, m.start() - 60):m.start() + 200]}
                    break
            if hit:
                break
        if hit:
            counts[item.get("likely_cause", "?")] += 1
            found.append({"key": k, "display": item["display"],
                          "was_classified": item.get("likely_cause"),
                          "rank_size": item["rank_size"], **hit})

    json.dump(found, open(args.out, "w"), indent=1)
    print(f"{args.eb}: {len(gq['items'])} gaps re-tested with v2 weld detection")
    print(f"  welds found: {len(found)}")
    print("  previously classified as:")
    for c, n in counts.most_common():
        print(f"    {c:18} {n:5}")
    print(f"\n  wrote {args.out}")
    subst = [f for f in found if f["rank_size"] >= 1000]
    print(f"\n  substantial (>=1000 chars in both neighbours): {len(subst)}")
    for f in sorted(subst, key=lambda r: -r["rank_size"])[:15]:
        print(f"    {f['display'][:30]:32} <- {f['absorber'][:24]:26} "
              f"({f['absorber_chars']:6} chars, was '{f['was_classified']}')")


if __name__ == "__main__":
    main()
