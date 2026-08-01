#!/usr/bin/env python3
"""Guard against a mispaired diff payload.

The refs in lineages.jsonl are 0-based line indices. Reading article_data with
a 1-based loop still "finds" every ref -- it just returns the neighbouring
record -- so a mispaired payload looks completely normal and would have been
discovered only in the model's output, after the GPU time was spent.

Check: each side's fetched headword must normalise to the transition's lineage
key, or to a name variant of it. A payload where this fails wholesale is
off-by-one; a few failures are legitimate (inverted compounds, qualifiers).

Usage: python3 scripts/verify_payload.py diff_payload.jsonl
"""
import json
import re
import sys
import unicodedata


def norm(s):
    s = (s or "").upper().replace("Æ", "AE").replace("Œ", "OE").replace("ß", "SS")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "diff_payload.jsonl"
    variants = {}
    for line in open("lineages.jsonl"):
        l = json.loads(line)
        for v in (l.get("name_variants") or []):
            variants.setdefault(norm(v), set()).add(l["key"])

    n = ok = 0
    bad = []
    for line in open(path):
        r = json.loads(line)
        k = r["lineage_key"]
        for side in ("from", "to"):
            n += 1
            h = norm(r[f"{side}_headword"])
            # a headword matches if it normalises to the key, contains it, or
            # is a registered variant of it (LOYOLA (Ignatius) -> LOYOLA)
            if h == k or k in h or h in k or k in variants.get(h, ()):
                ok += 1
            elif len(bad) < 15:
                bad.append((r["id"], side, r[f"{side}_headword"], k))

    pct = 100 * ok / max(n, 1)
    print(f"{path}: {n} sides checked, {ok} consistent ({pct:.1f}%)")
    for i, s, h, k in bad:
        print(f"   MISMATCH {i}  {s}_headword={h!r} but lineage_key={k!r}")
    if pct < 90:
        print("\nFAIL: payload looks off-by-one or otherwise mispaired.")
        sys.exit(1)
    print("PASS")


if __name__ == "__main__":
    main()
