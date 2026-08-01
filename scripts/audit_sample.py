#!/usr/bin/env python3
"""Draw a random batch of article records for parse-quality AUDIT (read-only).

For each sampled record it writes a compact "audit card" containing the record
plus its IN-SEQUENCE neighbours (previous and next article in reading order,
which may live at the end/start of an adjacent volume file of the same edition),
with bodies truncated to head+tail. That lets the auditor judge whether each
article was cleanly parsed AND split at the right boundary, without loading the
mega-records in full.

Coverage accumulates across runs via audit/audit_seen.txt, so looping the
sampler keeps drawing NEW records (sampling without replacement) until exhausted
— giving an unbiased, growing estimate of the corpus-wide error rate.

Nothing is edited. Output: audit/audit_batch.jsonl (one card per line).
"""
import argparse
import glob
import json
import os
import random
import re
from collections import defaultdict

ART = "article_data"
AUD = "audit"
HEAD, TAIL, NEI = 650, 450, 220   # truncation budgets
MID_CAPS = re.compile(
    r"(?<=[a-z][.;])\s+([A-Z][A-Z&'-]{3,}"
    r"(?:\s+(?:and|or|of)\s+[A-Z][A-Z&'-]{2,})?),\s+[a-z]")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=100, help="records per batch")
    ap.add_argument("--seed", type=int, default=None, help="optional RNG seed")
    args = ap.parse_args()
    os.makedirs(AUD, exist_ok=True)

    seen_path = f"{AUD}/audit_seen.txt"
    seen = set()
    if os.path.exists(seen_path):
        seen = {l.strip() for l in open(seen_path) if l.strip()}

    # per-edition reading-order sequence of (file, line); reading order == sorted
    # filename then line. Neighbours are adjacent within the same edition only
    # (a new edition restarts the alphabet, so cross-edition neighbours are None).
    files = defaultdict(list)
    for jf in sorted(glob.glob(f"{ART}/EB.*.jsonl")):
        eb = os.path.basename(jf).split("_")[0]
        files[eb].append(jf)

    edseq = defaultdict(list)        # eb -> [(file, line), ...]
    posidx = {}                      # (file, line) -> (eb, idx_within_edition)
    allpos = []
    for eb, jfs in files.items():
        for jf in jfs:
            with open(jf) as fh:
                n = sum(1 for _ in fh)
            for ln in range(n):
                key = (jf, ln)
                posidx[key] = (eb, len(edseq[eb]))
                edseq[eb].append(key)
                allpos.append(key)

    pool = [(jf, ln) for (jf, ln) in allpos if f"{jf}:{ln}" not in seen]
    if not pool:
        print("audit pool EXHAUSTED — every record has been sampled.")
        return
    if args.seed is not None:
        random.seed(args.seed)
    sampled = random.sample(pool, min(args.n, len(pool)))

    # collect the lines we must read (sampled + their neighbours), grouped by file
    triples, need = [], set()
    for key in sampled:
        eb, idx = posidx[key]
        seq = edseq[eb]
        prev = seq[idx - 1] if idx > 0 else None
        nxt = seq[idx + 1] if idx + 1 < len(seq) else None
        triples.append((prev, key, nxt))
        for k in (prev, key, nxt):
            if k:
                need.add(k)

    byfile = defaultdict(set)
    for (jf, ln) in need:
        byfile[jf].add(ln)
    cache = {}
    for jf, lns in byfile.items():
        mx = max(lns)
        with open(jf) as fh:
            for i, l in enumerate(fh):
                if i in lns:
                    cache[(jf, i)] = json.loads(l)
                if i >= mx:
                    break

    def card(rec, mode):
        if rec is None:
            return None
        b = rec.get("body_text", "") or ""
        cc = rec.get("char_count", len(b))
        d = {"headword": rec.get("base_headword"), "raw_headword": rec.get("headword"),
             "eb": rec.get("eb_code"), "char_count": cc,
             "detected_by": rec.get("detected_by"),
             "is_xref": rec.get("is_cross_reference"), "type": rec.get("type")}
        if mode == "prev":
            d["body_tail"] = b[-NEI:]
        elif mode == "next":
            d["body_head"] = b[:NEI]
        else:
            d["body_head"] = b[:HEAD]
            d["body_tail"] = b[-TAIL:]
            mid = b[HEAD:-TAIL] if cc > HEAD + TAIL + 50 else ""
            d["midbody_caps_candidates"] = MID_CAPS.findall(mid)[:8]
        return d

    out = open(f"{AUD}/audit_batch.jsonl", "w")
    for prev, key, nxt in triples:
        c = {"file": os.path.basename(key[0]), "line": key[1],
             "this": card(cache.get(key), "this"),
             "prev": card(cache.get(prev), "prev") if prev else None,
             "next": card(cache.get(nxt), "next") if nxt else None,
             "prev_note": None if prev else "edition-start (no previous article)",
             "next_note": None if nxt else "edition-end (no next article)"}
        out.write(json.dumps(c, ensure_ascii=False) + "\n")
    out.close()

    with open(seen_path, "a") as fh:
        for (jf, ln) in sampled:
            fh.write(f"{jf}:{ln}\n")
    print(f"wrote {AUD}/audit_batch.jsonl: {len(sampled)} cards | "
          f"coverage {len(seen) + len(sampled)}/{len(allpos)} records "
          f"({100 * (len(seen) + len(sampled)) / len(allpos):.2f}%)")


if __name__ == "__main__":
    main()
