#!/usr/bin/env python3
"""Write small forwarding pages for topic names that were merged into another topic.

Published article pages link to old topic names (HINDUSTAN, now under HINDOSTAN).
Run: python3 scripts/topic_forwards.py --lineages NEW.jsonl --old OLD.jsonl --site <britannica-wiki dir>
"""
import argparse
import json
from pathlib import Path

from build_wiki import SITE_WIKI, esc, norm_headword

ap = argparse.ArgumentParser()
for a in ("--lineages", "--old", "--site"):
    ap.add_argument(a, required=True)
a = ap.parse_args()
new = {l["key"]: l for l in map(json.loads, open(a.lineages))}
alias, holder = {}, {}
for k, l in new.items():
    for v in l.get("name_variants") or []:
        alias.setdefault(norm_headword(v), k)
    for m in l["members"]:
        holder.setdefault(m["ref"], k)
want = set(json.load(open("link_tokens.json")).values())
for l in map(json.loads, open(a.old)):
    want.add(l["key"])
    if l["key"] not in new:
        for m in l["members"]:
            if m["ref"] in holder:
                alias.setdefault(l["key"], holder[m["ref"]])
n, lost = 0, []
for k in sorted(want - set(new)):
    t = alias.get(k)
    if not t:
        lost.append(k)
        continue
    p = Path(a.site) / "l" / k[0] / f"{k}.html"
    if p.exists():
        continue
    p.parent.mkdir(parents=True, exist_ok=True)
    u = f"{SITE_WIKI}/l/{t[0]}/{t}.html"
    p.write_text(f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="robots" content="noindex">'
                 f'<link rel="canonical" href="{u}"><meta http-equiv="refresh" content="0;url=../{t[0]}/{t}.html">'
                 f'<title>{esc(new[t]["display"])}</title><p>See <a href="../{t[0]}/{t}.html">{esc(new[t]["display"])}</a>.</p></html>')
    n += 1
print("forwarding pages", n, "| no target:", lost)
