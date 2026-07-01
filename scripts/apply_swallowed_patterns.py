#!/usr/bin/env python3
"""Recover the CAPS swallowed articles found by find_swallowed_patterns.py.

For each absorber host, partition its body_text at the detected mid-body headword
offsets. The first segment stays with the host (its own article); each later
segment becomes a NEW record carrying the recovered (cross-edition-corroborated)
headword. A host that swallowed an alphabetical RUN (e.g. SHORT-HAND WRITING ate
SIAM/SIBERIA/SHROPSHIRE/...) is partitioned at all its offsets at once.

Error-guards before any split:
  * only kind=="caps" candidates (the ~98%-precision stream);
  * the raw body at the stored offset must actually begin with the headword
    token (re-verified, not trusted) — else the candidate is skipped;
  * offsets are deduped (>=40 chars apart);
  * idempotent via provenance["pattern_split"].

New records get detected_by="absorption-split" and a provenance trail
(source="cross-edition-pattern", the corroborating editions, the host headword).
Run with --dry-run first.
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from parse_articles import extract_cross_refs, is_cross_reference  # noqa: E402
from apply_absorbed_splits import seg_html                          # noqa: E402

# The detector's alphabetical-neighbour gate (same first letter + forward) already
# removes the cross-topic / enumeration false positives (FRUITS, ECHINUS, ACRE,
# ETYMOLOGY, LIGHT, ...), so no manual excludes are needed here.
EXCLUDE = set()


def norm(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--article-dir", default="article_data")
    ap.add_argument("--candidates", default="swallowed_patterns.json")
    ap.add_argument("--kinds", default="caps",
                    help="comma-sep candidate kinds to apply (caps,caps_nc,nospace)")
    ap.add_argument("--min-recovered", type=int, default=0,
                    help="skip a split whose recovered segment is shorter than this "
                         "(avoids minting truncated 'spanning-opening' fragment stubs)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--show", type=int, default=12, help="dry-run: hosts to print")
    args = ap.parse_args()
    adir = Path(args.article_dir)

    kinds = set(args.kinds.split(","))
    cands = [c for c in json.load(open(args.candidates)) if c["kind"] in kinds]
    cands = [c for c in cands
             if (c["file"], c["line"], c["norm"]) not in EXCLUDE]

    # group offsets per (file, line)
    per_file = defaultdict(lambda: defaultdict(list))
    for c in cands:
        per_file[c["file"]][c["line"]].append(c)

    n_new = n_hosts = n_skip = 0
    samples = []
    for fn, lnmap in sorted(per_file.items()):
        path = adir / fn
        recs = [json.loads(l) for l in path.open()]
        out = []
        for i, r in enumerate(recs):
            if i not in lnmap or "pattern_split" in r.get("provenance", {}):
                out.append(r)
                continue
            body = r["body_text"]
            # re-verify each offset really begins with its headword token
            pts = []
            for c in lnmap[i]:
                off, phrase = c["offset"], c["headword"]
                seg = body[off:off + len(phrase) + 6]
                if not norm(seg).startswith(norm(phrase)):
                    n_skip += 1
                    continue
                pts.append((off, phrase, c))
            if not pts:
                out.append(r)
                continue
            pts.sort()
            dedup = []
            for off, phrase, c in pts:
                if dedup and off - dedup[-1][0] < 40:
                    continue
                dedup.append((off, phrase, c))
            # drop offsets whose recovered segment (to next offset / body end) is
            # too short — a truncated spanning-opening, not a whole article.
            if args.min_recovered:
                keep = []
                for j, (off, phrase, c) in enumerate(pts):
                    end = pts[j + 1][0] if j + 1 < len(pts) else len(body)
                    if end - off >= args.min_recovered:
                        keep.append((off, phrase, c))
                    else:
                        n_skip += 1
                pts = keep
                if not pts:
                    out.append(r)
                    continue
            n_hosts += 1
            orig_cc, orig_hw = r["char_count"], r["headword"]

            # pieces: host's own article first, then each recovered article
            pieces = [(0, pts[0][0], orig_hw, r["base_headword"], None)]
            for j, (off, phrase, c) in enumerate(pts):
                end = pts[j + 1][0] if j + 1 < len(pts) else len(body)
                pieces.append((off, end, phrase, phrase, c))
            relabel = (pieces[0][1] - pieces[0][0]) < 150
            if relabel:
                pieces = pieces[1:]

            s0, e0, hw0, base0, c0 = pieces[0]
            seg0 = body[s0:e0].strip()
            r["body_text"] = seg0
            r["body_html"] = seg_html(seg0)
            r["char_count"] = len(seg0)
            if relabel:
                r["headword"], r["base_headword"] = hw0, base0
                r["detected_by"] = "absorption-split"
                r["is_cross_reference"] = is_cross_reference(hw0, seg0)
                r["cross_refs"] = extract_cross_refs(seg0)[:50]
            prov = r.setdefault("provenance", {})
            prov["pattern_split"] = {
                "recovered": [p[2] for p in pieces[1:]],
                "original_char_count": orig_cc,
                "source": "cross-edition-pattern"}
            if relabel:
                prov["relabeled_from"] = orig_hw
            out.append(r)

            rec_hws = []
            for s, e, hw, base, c in pieces[1:]:
                seg = body[s:e].strip()
                out.append({
                    "headword": hw, "base_headword": base, "qualifier": None,
                    "type": "article", "detected_by": "absorption-split",
                    "is_cross_reference": is_cross_reference(hw, seg),
                    "volume_num": r["volume_num"], "eb_code": r["eb_code"],
                    "identifier": r["identifier"], "alpha_range": r["alpha_range"],
                    "printed_page_start": r["printed_page_start"],
                    "printed_page_end": r["printed_page_end"],
                    "image_page_start": r["image_page_start"],
                    "image_page_end": r["image_page_end"],
                    "body_text": seg, "body_html": seg_html(seg),
                    "cross_refs": extract_cross_refs(seg)[:50], "char_count": len(seg),
                    "provenance": {"split_from": orig_hw,
                                   "source": "cross-edition-pattern",
                                   "corroborating_editions": c["other_editions"]},
                })
                n_new += 1
                rec_hws.append((hw, len(seg)))
            if len(samples) < args.show:
                samples.append((r["eb_code"], orig_hw, orig_cc, len(seg0),
                                rec_hws, relabel))

        if not args.dry_run:
            with path.open("w", encoding="utf-8") as fh:
                for r in out:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"hosts split: {n_hosts}   recovered records: {n_new}   "
          f"offset-verify skips: {n_skip}"
          + ("   (DRY-RUN, no files written)" if args.dry_run else ""))
    if args.dry_run and samples:
        print(f"\n=== sample of {len(samples)} hosts ===")
        for eb, hw, occ, hcc, recs, rel in samples:
            tag = "  [host RELABELED -> first recovered]" if rel else ""
            print(f"\n[{eb}] host {hw!r}  {occ} -> {hcc} chars{tag}")
            for rhw, rcc in recs:
                print(f"      + {rhw!r}  ({rcc} chars)")


if __name__ == "__main__":
    main()
