#!/usr/bin/env python3
"""Cross-edition size-anomaly weld sweep.

Signature learned from CANADA/CANAL (EB.10): a lineage balloons in one
edition (host swallowed a neighbour) while an alphabetically-nearby lineage
is a stub or absent in that same edition (the victim). Both signals together
locate welds regardless of headword shape — including the lowercase-particle
class ("CANAL of COMMUNICATION") that the caps+comma detectors missed.

For each victim (edition chars < VICTIM_FRAC of its other-edition median,
or edition absent while median > MIN_MEDIAN), search the bodies of
same-edition ballooned hosts within alphabetical reach for the victim's
headword at a sentence boundary; report host ref, offset, and sizes.

Output: audit/weld_candidates.jsonl (one candidate per line, human-reviewable)
"""
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]
VICTIM_FRAC = 0.25     # edition copy under a quarter of the sibling median
HOST_RATIO = 1.6       # host edition copy over 1.6x its sibling median
MIN_MEDIAN = 2500      # ignore victims whose normal size is tiny
MIN_EXCESS = 2000      # host must carry at least this much extra text


def norm(s):
    return re.sub(r"[^A-Z]", "", (s or "").upper())


def main():
    lineages = [json.loads(l) for l in open(ROOT / "lineages.jsonl")]

    # victim editions per lineage
    victims = []          # (lineage, eb, median)
    host_ok = {}          # (key, eb) -> excess chars, for ballooned editions
    for l in lineages:
        ce = {eb: c for eb, c in l["chars_by_edition"].items() if eb in MAIN}
        if len(ce) < 3:
            continue
        for eb, c in ce.items():
            sibs = [v for e, v in ce.items() if e != eb]
            med = statistics.median(sibs)
            if med >= MIN_MEDIAN and c < med * VICTIM_FRAC:
                victims.append((l, eb, med))
            if c > med * HOST_RATIO and c - med > MIN_EXCESS:
                host_ok[(l["key"], eb)] = c - med
        # full absence in a middle edition (GAP) is also a victim signal
        present = [eb for eb in MAIN if eb in ce]
        if len(present) >= 3:
            med = statistics.median(ce.values())
            if med >= MIN_MEDIAN:
                fi, li = MAIN.index(present[0]), MAIN.index(present[-1])
                for eb in MAIN[fi:li + 1]:
                    if eb not in ce:
                        victims.append((l, eb, med))

    print(f"victim signals: {len(victims)}   ballooned hosts: {len(host_ok)}")

    # index substantive records per (edition, volume file) with line order
    # so we can search alphabetically-preceding ballooned hosts
    by_key = {l["key"]: l for l in lineages}
    out = []
    seen = set()
    for l, eb, med in victims:
        vkey = l["key"]
        # candidate hosts: ballooned lineages same edition, key alphabetically
        # just before the victim (same first 2 letters, host <= victim)
        for (hkey, heb), excess in host_ok.items():
            if heb != eb or not (hkey[:1] == vkey[:1] and hkey <= vkey):
                continue
            if excess < med * 0.5:
                continue   # host's extra text can't hold the victim
            host = by_key[hkey]
            hm = [m for m in host["members"]
                  if m["eb"] == eb and not m["is_redirect"]]
            if not hm:
                continue
            hm = max(hm, key=lambda m: m["chars"])
            fname, lineno = hm["ref"].split(":")
            r = json.loads(open(ROOT / "article_data" / fname)
                           .readlines()[int(lineno)])
            body = r["body_text"]
            # victim headword (display or key stem) at a sentence boundary
            stem = re.escape(l["display"].split(",")[0].strip())
            pat = re.compile(
                r"[.!?»\)]\s+(" + stem + r"(?:\s+(?:of|in|de|la|von)\s+"
                r"[A-Z][A-Za-z-]{2,})?)[,.]", re.IGNORECASE)
            for m in pat.finditer(body):
                if m.start() < 200:
                    continue
                tok = m.group(1)
                if not tok[:3].isupper():   # printed headwords open in caps
                    continue
                sig = (hm["ref"], vkey)
                if sig in seen:
                    continue
                seen.add(sig)
                out.append({
                    "victim": vkey, "victim_display": l["display"],
                    "victim_median": med,
                    "victim_chars_here": l["chars_by_edition"].get(eb, 0),
                    "eb": eb, "host": hkey, "host_ref": hm["ref"],
                    "host_chars": hm["chars"], "host_excess": excess,
                    "offset": m.start() + len(m.group(0)) - len(tok) - 1,
                    "context": body[max(0, m.start() - 80):m.start() + 160],
                })
                break

    out.sort(key=lambda c: -c["victim_median"])
    with open(ROOT / "audit" / "weld_candidates.jsonl", "w") as fh:
        for c in out:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"weld candidates written: {len(out)}")
    for c in out[:25]:
        print(f'{c["eb"]:6} {c["host"]:<24} swallowed {c["victim"]:<24} '
              f'victim~{c["victim_median"]:.0f}ch host+{c["host_excess"]}ch')


if __name__ == "__main__":
    main()
