#!/usr/bin/env python3
"""Build the work manifest for the semantic-diff enrichment batch.

The killer artifact for this project is a structured diff record per lineage
transition -- "phlogiston framework abandoned; Lavoisier's nomenclature
adopted" -- precomputed and citable. That is an LLM job, but *which*
transitions deserve one is a deterministic question, and answering it first
is what keeps the batch affordable.

The corpus is bimodal (see build_wiki.py sketch()): consecutive versions are
either near-verbatim reprints (Jaccard ~0.95+, stereotype printing) or
genuine rewrites (~0-0.1). Only the rewrites need a model. This script
classifies every consecutive pair and emits the rewrite set with token
estimates.

Output: diff_manifest.jsonl, one row per transition needing a semantic diff.

Usage: python3 scripts/diff_manifest.py [--max-chars 40000]
"""
import argparse
import glob
import json
import os
import re
import struct
import zlib

K = 200          # bottom-k sketch size, matches build_wiki.py
REPRINT = 0.80   # >= this Jaccard: stereotype reprint, no model needed
SEQ = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]
ORD = {e: i for i, e in enumerate(SEQ)}


def sketch(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    if len(words) < 3:
        return b""
    hs = {zlib.crc32(" ".join(words[i:i + 3]).encode()) & 0xFFFFFFFF
          for i in range(len(words) - 2)}
    small = sorted(hs)[:K]
    return struct.pack(f"<{len(small)}I", *small)


def jaccard(a, b):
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
    ap.add_argument("--articles", default="article_data")
    ap.add_argument("--lineages", default="lineages.jsonl")
    ap.add_argument("--out", default="diff_manifest.jsonl")
    ap.add_argument("--min-chars", type=int, default=400,
                    help="skip transitions where both sides are stubs")
    ap.add_argument("--max-chars", type=int, default=40000,
                    help="above this, the batch must chunk by outline section")
    args = ap.parse_args()

    # which refs do we need bodies for? only members of multi-edition lineages
    need, lin_members = set(), []
    for line in open(args.lineages):
        l = json.loads(line)
        ms = [m for m in (l.get("members") or [])
              if not m.get("is_redirect") and (m.get("chars") or 0) >= args.min_chars]
        # one version per edition (the longest), ordered chronologically
        best = {}
        for m in ms:
            e = m.get("eb")
            if e in ORD and (e not in best or (m.get("chars") or 0) > (best[e].get("chars") or 0)):
                best[e] = m
        if len(best) < 2:
            continue
        seq = [best[e] for e in SEQ if e in best]
        lin_members.append((l["key"], l.get("display"), seq))
        need.update(m["ref"] for m in seq)

    print(f"lineages with 2+ substantive versions: {len(lin_members)}")
    print(f"bodies to read: {len(need)}")

    # single pass over article_data, sketching only the refs we need
    sk, chars = {}, {}
    for f in sorted(glob.glob(os.path.join(args.articles, "*.jsonl"))):
        base = os.path.basename(f)
        with open(f) as fh:
            for i, line in enumerate(fh):   # 0-based, matches build_lineages.py
                ref = f"{base}:{i}"
                if ref not in need:
                    continue
                d = json.loads(line)
                b = d.get("body_text") or ""
                sk[ref] = sketch(b)
                chars[ref] = len(b)

    n_rep = n_rew = n_unk = 0
    with open(args.out, "w") as out:
        for key, disp, seq in lin_members:
            for a, b in zip(seq, seq[1:]):
                ra, rb = a["ref"], b["ref"]
                j = jaccard(sk.get(ra, b""), sk.get(rb, b""))
                if j is None:
                    n_unk += 1
                    continue
                if j >= REPRINT:
                    n_rep += 1
                    continue
                n_rew += 1
                ca, cb = chars.get(ra, 0), chars.get(rb, 0)
                out.write(json.dumps({
                    "lineage_key": key, "display": disp,
                    "from_eb": a["eb"], "to_eb": b["eb"],
                    "from_ref": ra, "to_ref": rb,
                    "from_chars": ca, "to_chars": cb,
                    "jaccard": round(j, 4),
                    # rough: ~4 chars/token, both sides in the prompt
                    "est_prompt_tokens": (ca + cb) // 4,
                    "needs_chunking": max(ca, cb) > args.max_chars,
                }) + "\n")

    print(f"\ntransitions: reprint(J>={REPRINT})={n_rep}  "
          f"rewrite={n_rew}  unscorable={n_unk}")
    tot = sum(json.loads(l)["est_prompt_tokens"] for l in open(args.out))
    chunky = sum(json.loads(l)["needs_chunking"] for l in open(args.out))
    print(f"semantic-diff jobs: {n_rew}  (needing outline chunking: {chunky})")
    print(f"estimated prompt tokens: {tot/1e6:.1f}M  -> wrote {args.out}")


if __name__ == "__main__":
    main()
