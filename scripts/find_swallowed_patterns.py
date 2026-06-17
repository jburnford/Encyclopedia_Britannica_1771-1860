#!/usr/bin/env python3
"""OLMoCR-free swallowed-article detector.

Find articles the Chandra 2 parser SWALLOWED (missed the headword, welding the
article body onto the previous record) WITHOUT needing the OLMoCR corpus, so it
can also catch swallows OLMoCR itself missed. This is the enhanced
`absorbed_detect` with the precision filter it always lacked.

Signal (all required):
  1. A large Chandra record (LO <= char_count <= HI) — a plausible absorber.
  2. Its body contains a MID-BODY headword-shaped token (offset >= MIN_OFF):
       - ALL-CAPS         ". DREAMS, are ..."   ". MOLLUSCA. ..."
       - caps+connective  ". PARSON and VICAR," ". CRIME and PUNISHMENT,"
       - title-case       ". War, in a general sense ..."  (gated harder)
     followed by article-like continuation (comma/paren/period + definition).
  3. CROSS-EDITION GATE: that normalized headword appears as a SUBSTANTIAL
     standalone article in >= MIN_OTHER_EDITIONS *other* Chandra editions ...
  4. ... but is ABSENT as a standalone record in THIS edition (so the welded
     occurrence is the only trace of it here — the hallmark of a swallow).

The cross-edition gate replaces OLMoCR's verbatim-text guard: a token that is a
real headword in many editions but missing from this one, yet sitting mid-body
in a big record, is very likely swallowed. Read-only: writes a review list.
"""
import json
import glob
import re
import argparse
from collections import defaultdict, Counter

LO, HI = 2000, 200000        # absorber size range
MIN_OFF = 200                # welded well past the host's own opening
MIN_OTHER_EDITIONS = 3       # headword is a real article in >=3 OTHER editions
ART_CC = 400                 # "substantial standalone article" threshold
STUB_CC = 300                # "absent in this edition" threshold (<= => absent)

# ---- function words / stoplist (never a swallowed headword on their own) ----
STOP = {
    "AND", "OR", "OF", "THE", "TO", "IN", "BY", "FOR", "AS", "AT", "ON", "IS",
    "IT", "BE", "AN", "SO", "NO", "IF", "WE", "HE", "MR", "MRS", "DR", "ST",
    "SEE", "SECT", "CHAP", "FIG", "VOL", "PART", "BOOK", "PLATE", "TAB", "NO",
    "VID", "IBID", "ART", "PROP", "THEOREM", "CASE", "DEF", "COR", "LEMMA",
    "PROB", "PROBLEM", "EXAMPLE", "AXIOM", "SCHOLIUM", "REMARK", "RULE",
    "GOD", "JESUS", "CHRIST", "LORD", "KING", "QUEEN",
}
CONNECT = r"(?:AND|OR|OF)"

# lowercase words that, right after "WORD,", introduce a CLAUSE continuing prose
# rather than a definition — the caps word is a sentence subject inside a treatise
# ("WATER, when it is made tenacious...", "SOUND, like light..."), not a headword.
CLAUSE_OPENER = {"when", "where", "while", "after", "before", "like", "then",
                 "thus", "therefore", "however", "also", "being", "though",
                 "because", "since", "unless", "whereas"}


RE_ROMAN = re.compile(r"^M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def nws(s):
    return re.sub(r"\s+", " ", s or "").strip()


# word ending in a period that is an abbreviation, not a real sentence end — so a
# following Capitalised word is a name/reference ("Dr. Black", "M. Dupin"), NOT a
# swallowed headword.
ABBR = {"dr", "mr", "mrs", "st", "sir", "rev", "prof", "hon", "capt", "col",
        "gen", "lieut", "lieu", "esq", "vol", "no", "art", "viz", "etc", "mt",
        "messrs", "sect", "chap", "fig", "tab", "ibid", "vid", "ad", "ac", "bc"}

# mid-body ALL-CAPS headword: a sentence-ending ". " then a CAPS lemma (optionally
# joined by a lowercase connective to a second CAPS lemma), then ", <lowercase>"
# (a definitional article opener: "BRICK, a fat reddish earth"). Requiring the
# continuation to be lowercase drops enumerations/lists ("SOCIETY, GOVERNMENTS")
# and caption rows. Capture group 1 = the headword phrase.
RE_CAPS = re.compile(
    r"(?<=[a-z][.;])\s+"
    r"([A-Z][A-Z&'](?:[A-Z&'-]*[A-Z&'])?"            # CAPS lemma (>=3, ends caps)
    r"(?:\s+(?:and|or|of)\s+[A-Z][A-Z&'-]*[A-Z&'])?)"  # optional + connective + CAPS
    r",\s+[a-z]"
)

# mid-body title-case headword: ". Word, <lowercase definitional opener>".
# LOWER-CONFIDENCE: collides with proper nouns in prose ("Smith, in his Voyages").
RE_TITLE = re.compile(
    r"(?<=[a-z][.;])\s+"
    r"([A-Z][a-z]{2,}(?:\s+(?:and|or|of)\s+[A-Z][a-z]{2,})?)"
    r",\s+(?:a|an|the|or|one|denotes|signifies|in\s+(?:Geo|Botany|Chem|Anat|Zoo|Comm|Law|Med|Arch|Mus|Astr|Math))\b"
)


# a treatise section/chapter marker in the run-up means the CAPS word is a
# chapter-initial word OCR'd in caps ("CHAP. IV. Of Reverberated Sounds. SOUND,
# like light, ..."), NOT a swallowed headword.
RE_SECTION_BEFORE = re.compile(
    r"(CHAP\.|SECT\.|\bBOOK\s+[IVXLC]|\bPART\s+[IVXLC]|\bART\.\s|PROP\.|"
    r"THEOREM|PROBLEM|LEMMA|COROLLARY|SCHOLIUM|PLATE\b|\bFig\.)",
    re.IGNORECASE)


def preceding_word(body, period_pos):
    """The alphabetic word ending at period_pos-1 (the char before the matched
    sentence period). Used to reject abbreviations like 'Dr.'."""
    j = period_pos - 1
    k = j
    while k >= 0 and (body[k].isalpha()):
        k -= 1
    return body[k + 1:j + 1].lower()


def build_index():
    """norm -> {eb_code: max char_count of standalone records with that norm}."""
    idx = defaultdict(dict)
    for jf in sorted(glob.glob("article_data/EB.*.jsonl")):
        eb = jf.split("/")[-1].split("_")[0]
        for l in open(jf):
            r = json.loads(l)
            n = norm(r.get("base_headword"))
            if not n:
                continue
            cc = r["char_count"]
            idx[n][eb] = max(idx[n].get(eb, 0), cc)
    return idx


def other_editions_with_article(idx_n, this_eb):
    return [e for e, cc in idx_n.items() if e != this_eb and cc >= ART_CC]


def absent_here(idx_n, this_eb):
    return idx_n.get(this_eb, 0) <= STUB_CC


def display_form(idx, n):
    """A readable display headword for a norm — not stored in index, so derive
    lazily only for reporting (cheap second pass would be needed; skip)."""
    return n


def scan():
    idx = build_index()
    print(f"index: {len(idx)} distinct norms")

    cands = []
    for jf in sorted(glob.glob("article_data/EB.*.jsonl")):
        eb = jf.split("/")[-1].split("_")[0]
        fn = jf.split("/")[-1]
        for ln, l in enumerate(open(jf)):
            r = json.loads(l)
            cc = r["char_count"]
            if not (LO <= cc <= HI):
                continue
            body = r["body_text"]
            host = r.get("base_headword")
            host_norm = norm(host)
            for kind, rx in (("caps", RE_CAPS), ("title", RE_TITLE)):
                for m in rx.finditer(body):
                    off = m.start(1)
                    if off < MIN_OFF:
                        continue
                    phrase = nws(m.group(1))
                    n = norm(phrase)
                    if not n or n in STOP or len(n) < 3:
                        continue
                    if RE_ROMAN.match(n):              # "III", "XIV" enumeration rows
                        continue
                    if n == host_norm:
                        continue
                    # reject abbreviation-period before the token (name/ref, not a
                    # sentence end): "Dr. Black", "M. Dupin", single-letter initial.
                    pw = preceding_word(body, m.start() - 1)
                    if pw in ABBR or len(pw) <= 1:
                        continue
                    # not a cross-reference ("...See WORD.")
                    pre = body[max(0, m.start() - 8):m.start()].lower()
                    if "see" in pre:
                        continue
                    # not a treatise chapter/section-initial caps word
                    if RE_SECTION_BEFORE.search(body[max(0, m.start() - 60):m.start()]):
                        continue
                    # opener after "WORD," must not be a clause word (prose subject)
                    if kind == "caps":
                        nxt = re.match(r"[A-Z][A-Z&'-]*,\s+([a-z]+)", body[off:off + 60])
                        if nxt and nxt.group(1) in CLAUSE_OPENER:
                            continue
                    # alphabetical-neighbour gate: a swallowed article is the NEXT
                    # dictionary entry after the host, so it shares the host's first
                    # letter and sorts at/after it. Cross-topic hits (treatise
                    # sections / enumerations: GAS->LIGHT, GRAMMAR->ETYMOLOGY,
                    # WEIGHTS->ACRE) cross to another letter or sort backward.
                    if n[:1] != host_norm[:1] or n < host_norm:
                        continue
                    idx_n = idx.get(n, {})
                    others = other_editions_with_article(idx_n, eb)
                    if len(others) < MIN_OTHER_EDITIONS:
                        continue
                    if not absent_here(idx_n, eb):
                        continue
                    cands.append({
                        "headword": phrase, "norm": n, "kind": kind,
                        "chandra_edition": eb, "host": host, "offset": off,
                        "host_cc": cc, "file": fn, "line": ln,
                        "other_editions": sorted(others),
                        "context": nws(body[max(0, off - 40):off + 80]),
                    })

    # dedupe: keep one per (file, line, norm) — earliest offset
    best = {}
    for c in cands:
        k = (c["file"], c["line"], c["norm"])
        if k not in best or c["offset"] < best[k]["offset"]:
            best[k] = c
    cands = sorted(best.values(), key=lambda x: -len(x["other_editions"]))
    return cands


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="swallowed_patterns.json")
    ap.add_argument("--limit-show", type=int, default=40)
    args = ap.parse_args()

    cands = scan()
    print(f"\nPATTERN candidates: {len(cands)}")
    print("by edition:", dict(Counter(c["chandra_edition"] for c in cands)))
    print("by kind:", dict(Counter(c["kind"] for c in cands)))

    # overlap with the OLMoCR-verified set
    try:
        olm = json.load(open("swallowed_candidates.json"))
        olm_keys = {(o["file"], o["line"], o["norm"]) for o in olm}
        pat_keys = {(c["file"], c["line"], c["norm"]) for c in cands}
        print(f"\noverlap with OLMoCR-verified 272: "
              f"{len(olm_keys & pat_keys)} of {len(olm_keys)} re-found")
    except FileNotFoundError:
        pass

    print(f"\n=== top {args.limit_show} by #editions corroborating ===")
    for c in cands[:args.limit_show]:
        print(f"  [{c['kind']:5}] {c['headword']!r} absent in {c['chandra_edition']} "
              f"but article in {len(c['other_editions'])} eds "
              f"-> host {c['host']!r}@{c['offset']} [{c['file']}:{c['line']}]")
        print(f"          …{c['context']}…")

    json.dump(cands, open(args.out, "w"), ensure_ascii=False, indent=0)
    print(f"\nwrote {args.out} ({len(cands)})")


if __name__ == "__main__":
    main()
