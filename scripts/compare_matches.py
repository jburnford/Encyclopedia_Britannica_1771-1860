#!/usr/bin/env python3
"""Compare match_later.py decisions with Qwen's, at topic level.

Writes disagree.json: the 11th articles where the two pick different older topics.
Run: python3 scripts/compare_matches.py m4.json q4_all.jsonl disagree.json
"""
import json
import sys
from collections import Counter

M = json.load(open(sys.argv[1]))
Q = {r["ref"]: r for r in map(json.loads, open(sys.argv[2]))}
topic = {r: (k, i) for k, ts in M["topics"].items() for i, t in enumerate(ts) for r in t}
c, dis = Counter(), []
for ref, m in M["matches"].items():
    p = m["to"] or m.get("split_of")
    q = Q[ref]["to"]
    a, b = topic.get(p), topic.get(q)
    if a == b:
        c["agree: match" if a else "agree: separate"] += 1
        continue
    kind = "python match, qwen none" if not b else "qwen match, python none" if not a else "different topics"
    c[kind] += 1
    dis.append({"ref": ref, "kind": kind, "python": p, "qwen": q, "score": m["score"], "qwen_reason": Q[ref]["reason"]})
json.dump(dis, open(sys.argv[3], "w"), indent=0, ensure_ascii=False)
print(dict(c), "| disagreements", len(dis))
