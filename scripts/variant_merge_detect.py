#!/usr/bin/env python3
"""Detect OCR/typographic headword variants that split one topic into two
lineages -- step 4 of the plan's alignment cascade, which was never built.

build_lineages.py only folds a variant name when it is a *pure redirect*
("BURNISLAND. See BURNTISLAND."). It has no fuzzy stage, so an OCR misread of
a substantive headword (BURNTISLAND -> BURNISLAND in the 7th ed.) becomes a
second, spurious single-edition lineage, and the real lineage shows a false
gap. That is the largest single class in gap_queue_EB15.json (253 of 996).

Naive string similarity is far too loose: MILK~MILKY, DACE~DANCE, WASH~WALSH
all pass a 0.88 ratio. Three gates together make it safe:

  1. string similarity >= --ratio
  2. EDITION-DISJOINT -- no edition contains both. A real word and its OCR
     variant never coexist in an edition; MILK and MILKY both run across most
     editions, so this alone kills the bulk of false pairs.
  3. CONTENT agreement -- bottom-k shingle Jaccard between the two lineages'
     nearest-in-time bodies clears --content. Two different words about
     different things will not share text.

Emits candidates ranked by combined evidence; nothing is applied here.

Usage: python3 scripts/variant_merge_detect.py [--ratio 0.85] [--content 0.15]
"""
import argparse
import collections
import difflib
import glob
import json
import os
import re
import struct
import zlib

SEQ = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]
ORD = {e: i for i, e in enumerate(SEQ)}
K = 200


def sketch(text):
    w = re.findall(r"[a-z0-9]+", text.lower())
    if len(w) < 3:
        return b""
    hs = {zlib.crc32(" ".join(w[i:i + 3]).encode()) & 0xFFFFFFFF
          for i in range(len(w) - 2)}
    s = sorted(hs)[:K]
    return struct.pack(f"<{len(s)}I", *s)


def jac(a, b):
    if not a or not b:
        return None
    sa = struct.unpack(f"<{len(a)//4}I", a)
    sb = struct.unpack(f"<{len(b)//4}I", b)
    k = min(len(sa), len(sb), K)
    if not k:
        return None
    u = sorted(set(sa) | set(sb))[:k]
    return len(set(u) & set(sa) & set(sb)) / k


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lineages", default="lineages.jsonl")
    ap.add_argument("--articles", default="article_data")
    ap.add_argument("--ratio", type=float, default=0.85)
    ap.add_argument("--content", type=float, default=0.15)
    ap.add_argument("--out", default="variant_merge_candidates.jsonl")
    args = ap.parse_args()

    lins = {}
    for line in open(args.lineages):
        l = json.loads(line)
        subs = [m for m in (l.get("members") or []) if not m.get("is_redirect")]
        if not subs:
            continue
        lins[l["key"]] = {
            "display": l.get("display"),
            "eds": {m["eb"] for m in subs if m["eb"] in ORD},
            "members": subs,
            "peak": l.get("peak_chars") or 0,
        }

    keys = sorted(lins)
    # bucket to keep the pairwise comparison tractable
    buck = collections.defaultdict(list)
    for k in keys:
        buck[k[:2]].append(k)
        buck["~" + k[:1] + str(len(k))].append(k)   # catches 1st-char OCR slips

    seen, pairs = set(), []
    for group in buck.values():
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if (a, b) in seen:
                    continue
                seen.add((a, b))
                if abs(len(a) - len(b)) > 2:
                    continue
                A, B = lins[a], lins[b]
                if A["eds"] & B["eds"]:          # gate 2: must be disjoint
                    continue
                if not A["eds"] or not B["eds"]:
                    continue
                r = difflib.SequenceMatcher(None, a, b).ratio()
                if r < args.ratio:               # gate 1
                    continue
                pairs.append((a, b, r))

    print(f"pairs passing similarity + edition-disjointness: {len(pairs)}")

    # gate 3: content agreement between nearest-in-time members
    need = set()
    chosen = {}
    for a, b, r in pairs:
        ma = min(lins[a]["members"], key=lambda m: ORD.get(m["eb"], 99))
        mb = min(lins[b]["members"], key=lambda m: ORD.get(m["eb"], 99))
        # pick the pair of members closest in edition order
        best = min(((x, y) for x in lins[a]["members"] for y in lins[b]["members"]
                    if x["eb"] in ORD and y["eb"] in ORD),
                   key=lambda p: abs(ORD[p[0]["eb"]] - ORD[p[1]["eb"]]),
                   default=(ma, mb))
        chosen[(a, b)] = best
        need.add(best[0]["ref"])
        need.add(best[1]["ref"])

    sk = {}
    for f in sorted(glob.glob(os.path.join(args.articles, "*.jsonl"))):
        base = os.path.basename(f)
        with open(f) as fh:
            for i, line in enumerate(fh, 1):
                ref = f"{base}:{i}"
                if ref in need:
                    sk[ref] = sketch(json.loads(line).get("body_text") or "")

    kept = 0
    with open(args.out, "w") as out:
        for a, b, r in sorted(pairs, key=lambda p: -p[2]):
            x, y = chosen[(a, b)]
            j = jac(sk.get(x["ref"], b""), sk.get(y["ref"], b""))
            if j is None or j < args.content:
                continue
            kept += 1
            # the lineage with more editions is the survivor
            keep, drop = (a, b) if len(lins[a]["eds"]) >= len(lins[b]["eds"]) else (b, a)
            out.write(json.dumps({
                "keep_key": keep, "drop_key": drop,
                "keep_display": lins[keep]["display"],
                "drop_display": lins[drop]["display"],
                "string_ratio": round(r, 3), "content_jaccard": round(j, 3),
                "keep_eds": sorted(lins[keep]["eds"], key=lambda e: ORD[e]),
                "drop_eds": sorted(lins[drop]["eds"], key=lambda e: ORD[e]),
                "compared": [x["ref"], y["ref"]],
            }) + "\n")

    print(f"passing content agreement (J>={args.content}): {kept}")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
