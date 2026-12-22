#!/usr/bin/env python3
"""Combine Python and Qwen topic matches into the file build_wiki.py reads.

Python and Qwen agree: accepted. They differ: a second, reasoning Qwen pass decides
and the match is marked "uncertain" (about 1 in 5 of these were wrong on labelled
cases). If all three differ, no match is made. One 11th article per older topic.

Run: python3 scripts/resolve_matches.py m4.json q4_all.jsonl q4_tiebreak.jsonl final.json
"""
import json
import sys
from collections import Counter, defaultdict

J = json.load(open(sys.argv[1]))
A, B = ({r["ref"]: r["to"] for r in map(json.loads, open(f))} for f in sys.argv[2:4])
topic = {r: (k, i) for k, ts in J["topics"].items() for i, t in enumerate(ts) for r in t}
out, c = {}, Counter()
for ref, m in J["matches"].items():
    p, a = m["to"] or m.get("split_of"), A.get(ref)
    tp, ta = topic.get(p), topic.get(a)
    r = {"to": m["to"], "score": m["score"], "status": "agreed"}
    if m.get("split_of"):
        r["split_of"] = m["split_of"]
    if tp != ta:
        b = B.get(ref)
        tb = topic.get(b)
        r = {"to": b if tb in (tp, ta) else None, "score": m["score"], "status": "uncertain"}
        if tb == tp and m.get("split_of"):
            r = {"to": None, "split_of": m["split_of"], "score": m["score"], "status": "uncertain"}
        c["all three differ" if tb not in (tp, ta) else "tie-break: python" if tb == tp else "tie-break: qwen"] += 1
    out[ref] = r
claims = defaultdict(list)
for ref, r in out.items():
    if r["to"]:
        claims[topic[r["to"]]].append(ref)
for t, refs in claims.items():
    refs.sort(key=lambda x: (out[x]["status"] != "agreed", -out[x]["score"]))
    for x in refs[1:]:
        out[x].update(to=None, status="uncertain")
        c["second claim on a topic dropped"] += 1
c["matched, agreed"] = sum(bool(r["to"]) and r["status"] == "agreed" for r in out.values())
c["matched, uncertain"] = sum(bool(r["to"]) and r["status"] == "uncertain" for r in out.values())
c["separate topic"] = sum(not r["to"] for r in out.values())
json.dump({"matches": out, "topics": J["topics"]}, open(sys.argv[4], "w"))
print(json.dumps(c, indent=1))
