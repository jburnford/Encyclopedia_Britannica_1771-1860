#!/usr/bin/env python3
"""Extended swallowed-article detector — closes the COMMA-LESS blind spot.

find_swallowed_patterns.py's RE_CAPS requires a comma + lowercase after the caps
lemma ("BRICK, a fat earth"). The parse-quality audit (audit/AUDIT_SCALE.md) found
the DOMINANT residual swallow is comma-LESS:
    "...for which they are bound. CARGO denotes all the merchandises..."
    "...spurious. ACTÆ were meadows of remarkable verdure..."
    "...See IMPERATORIA.MASTICATION, the action of chewing..."   (no space)
This module adds those two shapes, reusing the SAME precision gates (cross-edition
corroboration, absent-in-this-edition, alphabetical-neighbour, abbrev/section/See
rejection) which — not the comma — are what give the detector its precision.

Read-only: writes swallowed_v2.json for adjudication/application.
"""
import json, glob, re, argparse
from collections import defaultdict, Counter
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import find_swallowed_patterns as base   # reuse index, gates, constants

# comma-LESS definitional opener: ". CARGO denotes ...", ". ACTÆ were ..."
# The opener verb set is deliberately narrow (unambiguous definitional verbs) so a
# mid-sentence proper-noun subject ("NEWTON was born") is unlikely to slip the
# cross-edition/absent gates anyway, but the verb set keeps raw noise down.
NC_VERB = (r"(?:is|are|was|were|denotes?|signifies|means?|imports?|expresses|"
           r"consists|comprehends|comprises|includes|forms?)")
RE_CAPS_NC = re.compile(
    r"(?<=[a-z][.;])\s+"
    r"([A-Z][A-Z&'](?:[A-Z&'-]*[A-Z&'])?"
    r"(?:\s+(?:and|or|of)\s+[A-Z][A-Z&'-]*[A-Z&'])?)"
    r"\s+" + NC_VERB + r"\b")

# no-space weld after a sentence period: "...IMPERATORIA.MASTICATION, the action"
RE_CAPS_NOSPACE = re.compile(
    r"(?<=[a-z])\."
    r"([A-Z][A-Z&'](?:[A-Z&'-]*[A-Z&'])?)"
    r",\s+[a-z]")


def scan_extra():
    idx = base.build_index()
    cands = []
    for jf in sorted(glob.glob("article_data/EB.*.jsonl")):
        eb = jf.split("/")[-1].split("_")[0]
        fn = jf.split("/")[-1]
        for ln, l in enumerate(open(jf)):
            r = json.loads(l)
            cc = r["char_count"]
            if not (base.LO <= cc <= base.HI):
                continue
            body = r["body_text"]
            host = r.get("base_headword")
            host_norm = base.norm(host)
            for kind, rx, tokstart in (("caps_nc", RE_CAPS_NC, 1),
                                       ("nospace", RE_CAPS_NOSPACE, 0)):
                for m in rx.finditer(body):
                    off = m.start(1)
                    if off < base.MIN_OFF:
                        continue
                    phrase = base.nws(m.group(1))
                    n = base.norm(phrase)
                    if not n or n in base.STOP or len(n) < 3:
                        continue
                    if base.RE_ROMAN.match(n) or n == host_norm:
                        continue
                    # abbreviation-period guard (skip for nospace: period is the weld)
                    if kind == "caps_nc":
                        pw = base.preceding_word(body, m.start() - 1)
                        if pw in base.ABBR or len(pw) <= 1:
                            continue
                    pre = body[max(0, m.start() - 8):m.start()].lower()
                    if "see" in pre:
                        continue
                    if base.RE_SECTION_BEFORE.search(body[max(0, m.start() - 60):m.start()]):
                        continue
                    # alphabetical-neighbour gate (the key precision filter)
                    if n[:1] != host_norm[:1] or n < host_norm:
                        continue
                    idx_n = idx.get(n, {})
                    others = base.other_editions_with_article(idx_n, eb)
                    if len(others) < base.MIN_OTHER_EDITIONS:
                        continue
                    if not base.absent_here(idx_n, eb):
                        continue
                    cands.append({
                        "headword": phrase, "norm": n, "kind": kind,
                        "chandra_edition": eb, "host": host, "offset": off,
                        "host_cc": cc, "file": fn, "line": ln,
                        "other_editions": sorted(others),
                        "context": base.nws(body[max(0, off - 45):off + 85]),
                    })
    best = {}
    for c in cands:
        k = (c["file"], c["line"], c["norm"])
        if k not in best or c["offset"] < best[k]["offset"]:
            best[k] = c
    return sorted(best.values(), key=lambda x: -len(x["other_editions"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="swallowed_v2.json")
    ap.add_argument("--show", type=int, default=30)
    args = ap.parse_args()
    cands = scan_extra()
    print(f"NEW comma-less/no-space candidates: {len(cands)}")
    print("by edition:", dict(Counter(c["chandra_edition"] for c in cands)))
    print("by kind:", dict(Counter(c["kind"] for c in cands)))
    print(f"\n=== sample (by #editions corroborating) ===")
    import random
    random.seed(1)
    show = cands[:args.show // 2] + random.sample(cands, min(args.show // 2, len(cands)))
    for c in show:
        print(f"  [{c['kind']:7}] {c['headword']!r} absent in {c['chandra_edition']}, "
              f"article in {len(c['other_editions'])} eds -> host {c['host']!r}@{c['offset']}")
        print(f"          …{c['context']}…")
    json.dump(cands, open(args.out, "w"), ensure_ascii=False, indent=0)
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()
