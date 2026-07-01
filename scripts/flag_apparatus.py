#!/usr/bin/env python3
"""Flag (do NOT delete) non-article apparatus records so downstream grounding can
skip them (STATUS review #3). Two families:

  * fragment      — shattered volume front-matter (Latin dedication pages broken
                    into fake 'articles': ANNUENTE DEO OPT. MAX., MUNIFICENTISSIMO;,
                    ACADEMIÆ EDINBURGENSIS), truncated index tails ('NY Index'),
                    broken syllogism syllables ('DA- Every thing that is moved').
                    Signature: detected_by=='runon' + tiny body (<60c) + NO 'See'
                    pointer (so real short redirects like 'CAMERARIA. See BOTANY
                    Index.' are SPARED).
  * treatise_label— a treatise-internal label mis-parsed as its own entry:
                    'COR. 1', 'PROB I', 'ART. 11'. Content may be real (belongs to
                    the parent treatise); only the headword is spurious.

Nothing is removed; each match gets provenance.apparatus = <family>.
Usage:  python3 scripts/flag_apparatus.py [--apply]
"""
import json, glob, re, sys, collections

ABBR = re.compile(r'^(COR|PROB|PROBLEM|ART|EXAM|EXAMP|SCHOL|LEMMA|PROP|THEOR|'
                  r'AXIOM|POSTULATE|DEF|CASE|RULE|FIG)\.?\s+([IVXLCDM]+|\d+)\.?$', re.I)


def family(r):
    hw = (r.get("headword") or "").strip()
    cc = r.get("char_count") or 0
    body = r.get("body_text") or ""
    if ABBR.match(hw):
        return "treatise_label"
    if r.get("detected_by") == "runon" and cc < 60 and "See" not in body:
        return "fragment"
    return None


def main():
    apply = "--apply" in sys.argv
    files = sorted(glob.glob("article_data/*.jsonl"))
    counts = collections.Counter()
    by_ed = collections.Counter()
    ex = collections.defaultdict(list)
    for fn in files:
        out = []
        changed = 0
        for line in open(fn):
            if not line.strip():
                continue
            r = json.loads(line)
            fam = family(r)
            if fam:
                counts[fam] += 1
                by_ed[(fam, r["eb_code"])] += 1
                if len(ex[fam]) < 8:
                    ex[fam].append((r["eb_code"], r.get("headword"), r.get("char_count"),
                                    (r.get("body_text") or "")[:55]))
                if apply:
                    r.setdefault("provenance", {})["apparatus"] = fam
                changed += 1
            out.append(r)
        if apply and changed:
            with open(fn, "w") as fh:
                for r in out:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    for fam in counts:
        print(f"=== {fam}: {counts[fam]} ===")
        for e in ex[fam]:
            print(f"    {e[0]} {e[1]!r} cc={e[2]} :: {e[3]!r}")
    print("\ntotal flagged:", sum(counts.values()))
    if not apply:
        print("(dry-run; pass --apply to write)")


if __name__ == "__main__":
    main()
