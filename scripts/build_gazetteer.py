#!/usr/bin/env python3
"""Build the in-text link gazetteer: which single tokens may be hyperlinked to a
lineage page when they appear inside other articles.

The corpus's own headwords are the dictionary (no external NER). To avoid
flooding, a token is linkable only when it behaves like a PROPER NAME in
running text: measured by its mid-sentence capitalization ratio across the
whole corpus (London is always capitalized mid-sentence; water almost never).
Ambiguity is handled downstream: links point at the lineage page, which lists
every same-named article.

Output: link_tokens.json {TOKEN_UPPER: lineage_key} for tokens that
  - are the first word of a lineage's normalized base headword (or the surname
    of a person headword: 'PRINGLE, SIR JOHN' -> PRINGLE),
  - are >=4 letters, not on the blocklist,
  - appear mid-sentence >=5 times corpus-wide with capitalization ratio >=0.9,
  - belong to a lineage substantial enough to be worth visiting
    (peak >=800 chars or >=3 editions).

Run: python3 scripts/build_gazetteer.py
"""
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

BLOCK = {
    # months, days, honorifics, geography generics, common capitalized openers
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "JUNE", "JULY", "AUGUST",
    "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER", "MONDAY", "TUESDAY",
    "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY", "SAINT", "LORD",
    "LADY", "KING", "QUEEN", "PRINCE", "DUKE", "EARL", "GENERAL", "CAPTAIN",
    "MAJOR", "COLONEL", "DOCTOR", "BISHOP", "POPE", "FATHER", "MOTHER",
    "NORTH", "SOUTH", "EAST", "WEST", "UPPER", "LOWER", "GREAT", "LITTLE",
    "NEW", "OLD", "HIGH", "ROYAL", "HOUSE", "CHURCH", "RIVER", "LAKE",
    "MOUNT", "CAPE", "FORT", "PORT", "ISLE", "ISLAND", "GULF", "GOD", "CHRIST",
    "BIBLE", "PARLIAMENT", "UNIVERSITY", "COLLEGE", "SOCIETY", "ACADEMY",
    "EMPIRE", "REPUBLIC", "STATES", "UNION", "CROWN", "COURT", "BANK", "TOWER",
}
WORD = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’-]*")
MIDSENT = re.compile(r"[a-z,;:]\s+(?:([a-z][a-z'’-]{3,})|([A-Z][A-Za-z'’-]{3,}))\b")


def norm(s):
    s = (s or "").upper().replace("Æ", "AE").replace("Œ", "OE")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if c.isalpha())


def main():
    lineages = [json.loads(l) for l in open("lineages.jsonl")]
    # candidate token -> lineage key (must be unambiguous at token level)
    cand = {}
    clash = set()
    for l in lineages:
        if l["peak_chars"] < 800 and len(l["editions_present"]) < 3:
            continue
        first = norm(re.split(r"[ ,(]", l["display"].strip())[0])
        if len(first) < 4 or first in BLOCK:
            continue
        if first != l["key"] and not l["key"].startswith(first):
            continue
        if first in cand and cand[first] != l["key"]:
            clash.add(first)
            continue
        cand[first] = l["key"]
    for c in clash:
        cand.pop(c, None)
    print(f"{len(cand)} candidate tokens ({len(clash)} token clashes dropped)")

    # corpus pass: mid-sentence capitalization statistics
    lower = defaultdict(int)
    upper = defaultdict(int)
    for path in sorted(Path("article_data").glob("*.jsonl")):
        for line in path.open():
            body = json.loads(line)["body_text"]
            for m in MIDSENT.finditer(body):
                lo, up = m.group(1), m.group(2)
                if lo:
                    t = norm(lo)
                    if t in cand:
                        lower[t] += 1
                elif up:
                    t = norm(up)
                    if t in cand:
                        upper[t] += 1

    out = {}
    for tok, key in cand.items():
        u, lo = upper[tok], lower[tok]
        if u >= 5 and u / max(1, u + lo) >= 0.9:
            out[tok] = key
    json.dump(out, open("link_tokens.json", "w"), ensure_ascii=False)
    print(f"{len(out)} linkable proper-name tokens -> link_tokens.json")
    for probe in ("PRINGLE", "NEWTON", "LONDON", "WATER", "LAVOISIER", "FRANKLIN"):
        print(f"  {probe}: {'LINKABLE -> ' + out[probe] if probe in out else ('candidate, failed ratio' if probe in cand else 'not a candidate')}")


if __name__ == "__main__":
    main()
