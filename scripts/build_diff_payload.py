#!/usr/bin/env python3
"""Materialise the semantic-diff batch payload for transfer to Nibi.

diff_manifest.jsonl names the transitions worth diffing; this pulls the actual
body text for each side so the cluster job needs nothing but this one file.

Long treatises are truncated head+tail rather than dropped: the opening frames
the topic and the ending usually carries the conclusions, and the deterministic
diff (already on the wiki lineage pages) covers the literal word-level change.
The model's job here is the judgement the deterministic layer cannot make --
"phlogiston abandoned, Lavoisier's nomenclature adopted" -- which does not
require every word.

Usage: python3 scripts/build_diff_payload.py [--limit N] [--out diff_payload.jsonl]
"""
import argparse
import collections
import glob
import json
import os


def clip(t, budget):
    """Head+tail clip, marking the elision so the model knows text is missing."""
    if len(t) <= budget:
        return t
    head = int(budget * 0.6)
    tail = budget - head
    return t[:head] + "\n\n[... middle omitted ...]\n\n" + t[-tail:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="diff_manifest.jsonl")
    ap.add_argument("--articles", default="article_data")
    ap.add_argument("--out", default="diff_payload.jsonl")
    ap.add_argument("--side-budget", type=int, default=24000,
                    help="max chars per side (~6k tokens)")
    ap.add_argument("--limit", type=int, default=0,
                    help="only the first N transitions (for a test batch)")
    args = ap.parse_args()

    jobs = [json.loads(l) for l in open(args.manifest)]
    if args.limit:
        # spread the sample across edition pairs rather than taking the head,
        # which would be all A-words from one pair
        by_pair = collections.defaultdict(list)
        for j in jobs:
            by_pair[(j["from_eb"], j["to_eb"])].append(j)
        pick, i = [], 0
        while len(pick) < args.limit:
            added = False
            for p in sorted(by_pair):
                if i < len(by_pair[p]):
                    pick.append(by_pair[p][i])
                    added = True
                    if len(pick) >= args.limit:
                        break
            if not added:
                break
            i += 1
        jobs = pick

    need = {j["from_ref"] for j in jobs} | {j["to_ref"] for j in jobs}
    print(f"transitions: {len(jobs)}   bodies needed: {len(need)}")

    text = {}
    for f in sorted(glob.glob(os.path.join(args.articles, "*.jsonl"))):
        base = os.path.basename(f)
        with open(f) as fh:
            for i, line in enumerate(fh):   # 0-based, matches build_lineages.py
                ref = f"{base}:{i}"
                if ref in need:
                    d = json.loads(line)
                    text[ref] = (d.get("headword") or "", d.get("body_text") or "")

    missing = need - set(text)
    if missing:
        print(f"WARNING: {len(missing)} refs not found in article_data")

    n = 0
    tot = 0
    with open(args.out, "w") as out:
        for j in jobs:
            a = text.get(j["from_ref"])
            b = text.get(j["to_ref"])
            if not a or not b:
                continue
            ta = clip(a[1], args.side_budget)
            tb = clip(b[1], args.side_budget)
            tot += len(ta) + len(tb)
            out.write(json.dumps({
                "id": f'{j["lineage_key"]}|{j["from_eb"]}->{j["to_eb"]}',
                "lineage_key": j["lineage_key"], "display": j["display"],
                "from_eb": j["from_eb"], "to_eb": j["to_eb"],
                "from_headword": a[0], "to_headword": b[0],
                "from_ref": j["from_ref"], "to_ref": j["to_ref"],
                "jaccard": j["jaccard"],
                "from_text": ta, "to_text": tb,
                "clipped": len(a[1]) > args.side_budget or len(b[1]) > args.side_budget,
            }) + "\n")
            n += 1

    mb = os.path.getsize(args.out) / 1e6
    print(f"wrote {n} jobs to {args.out}  ({mb:.1f} MB, ~{tot//4/1e6:.1f}M prompt tokens)")


if __name__ == "__main__":
    main()
