#!/usr/bin/env python3
"""Identify articles the Chandra 2 parser SWALLOWED (missed the headword, welding
the article onto the previous record), cross-verified against the OLMoCR corpus.

Signal (high-confidence, conservative):
  1. OLMoCR has a SUBSTANTIAL article (word_count >= MIN_WC) for some headword.
  2. Chandra 2 has NO substantial record for that normalized headword in ANY
     edition (max char_count < STUB_CC) — so it is missing/stub everywhere.
  3. The OLMoCR article's opening text is found VERBATIM inside a large Chandra
     body (a plausible absorber), at offset >= MIN_OFF (i.e. welded mid-record,
     not the record's own start).

Only (3) — an exact text match inside a Chandra body — promotes a candidate, so
spelling-variant and editorial-absence false positives are filtered out. Output
is a review list (swallowed_candidates.json); nothing is edited.

Note on edition mapping: OLMoCR folds the supplements into its main editions
while Chandra keeps EB.7/EB.12 separate, so the search is CORPUS-WIDE rather than
year-matched (e.g. the 1823 supplement DRY-ROT is swallowed in Chandra's EB.12).
"""
import json
import glob
import re
import bisect

OLM = "/home/jic823/1815EncyclopediaBritannicaNLS/data/export"
MIN_WC = 150         # OLMoCR article must be substantial (focus)
STUB_CC = 300        # Chandra has no real record for the headword anywhere
MIN_OFF = 60         # welded mid-record, not the record's own opening
LO, HI = 3000, 120000  # absorber range (exclude mega-treatises for speed)
OPEN_LEN = 45        # distinctive opening fingerprint


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def nws(s):
    return re.sub(r"\s+", " ", s or "").strip()


def main():
    maxcc = {}
    parts, starts, meta, pos = [], [], [], 0
    for jf in sorted(glob.glob("article_data/EB.*.jsonl")):
        eb = jf.split("/")[-1].split("_")[0]
        fn = jf.split("/")[-1]
        for ln, l in enumerate(open(jf)):
            r = json.loads(l)
            n = norm(r.get("base_headword"))
            if n:
                maxcc[n] = max(maxcc.get(n, 0), r["char_count"])
            if LO <= r["char_count"] <= HI:
                b = nws(r["body_text"])
                starts.append(pos)
                meta.append((eb, fn, ln, r.get("base_headword")))
                parts.append(b)
                pos += len(b) + 1
                parts.append("\x00")
    big = "".join(parts)
    print(f"Chandra: {len(maxcc)} distinct headwords; "
          f"{len(meta)} absorber-range bodies ({len(big)//1_000_000}M chars)")

    years = [("eb_1st_1771.jsonl", 1771), ("eb_2nd_1778.jsonl", 1778),
             ("eb_3rd_1797.jsonl", 1797), ("eb_4th_1810.jsonl", 1810),
             ("eb_5th_1815.jsonl", 1815), ("eb_6th_1823.jsonl", 1823),
             ("eb_7th_1842.jsonl", 1842), ("eb_8th_1860.jsonl", 1860)]
    seen, res = set(), []
    for of, yr in years:
        for l in open(f"{OLM}/{of}"):
            r = json.loads(l)
            if r.get("type") not in ("article", None):
                continue
            try:
                wc = int(r.get("word_count") or 0)
            except ValueError:
                wc = 0
            if wc < MIN_WC:
                continue
            n = norm(r.get("title"))
            if not n or maxcc.get(n, 0) >= STUB_CC:
                continue
            op = nws(r.get("text", ""))[:OPEN_LEN]
            if len(op) < 26:
                continue
            idx = big.find(op)
            if idx < 0:
                continue
            ri = bisect.bisect_right(starts, idx) - 1
            eb, fn, ln, host = meta[ri]
            off = idx - starts[ri]
            if off < MIN_OFF:
                continue
            key = (eb, fn, ln, n)
            if key in seen:
                continue
            seen.add(key)
            res.append({"headword": r.get("title"), "norm": n, "olm_year": yr,
                        "olm_words": wc, "chandra_edition": eb, "host": host,
                        "offset": off, "file": fn, "line": ln,
                        "start_text": op})
    res.sort(key=lambda x: -x["olm_words"])
    from collections import Counter
    print(f"\nSWALLOWED candidates: {len(res)}")
    print("by Chandra edition:", dict(Counter(x["chandra_edition"] for x in res)))
    print("\n=== top 30 by OLMoCR size ===")
    for x in res[:30]:
        print(f"  {x['headword']!r} ({x['olm_words']}w, OLM {x['olm_year']}) "
              f"-> swallowed in {x['chandra_edition']} {x['host']!r}@{x['offset']} [{x['file']}:{x['line']}]")
    json.dump(res, open("swallowed_candidates.json", "w"), ensure_ascii=False, indent=0)
    print(f"\nwrote swallowed_candidates.json ({len(res)})")


if __name__ == "__main__":
    main()
