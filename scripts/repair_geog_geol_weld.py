#!/usr/bin/env python3
"""Repair the GEOGRAPHY/GEOLOGY triple weld in EB.9/EB.10/EB.11 (vol 9).

Diagnosis (2026-08-01, post-09 "Strata"): in the 4th, 5th, and 6th editions
the GEOGRAPHICAL MILE record carries the *opening* of the GEOGRAPHY
treatise, and the ~785k-char record headed "GEOLOGY" is actually the rest
of GEOGRAPHY (it resumes mid-word: "...some consi|[si]derable parts of the
earth") followed, ~310k chars in, by the genuine GEOLOGY treatise, which
announces itself "G E O L O G Y. INTRODUCTION." Consequences before repair:
no GEOGRAPHY record at all in these editions, and a GEOLOGY lineage whose
size and content were wrong (FINDINGS post 09 flagged it).

Repair per file (house pattern of split_suppl_welds.py, plus one splice):
  prev  -> GEOGRAPHICAL MILE proper (trimmed at the GEOGRAPHY definition)
  NEW   -> GEOGRAPHY = prev's tail + cur's body up to the GEOLOGY heading,
           joined across the OCR page-break duplication
  cur   -> GEOLOGY = body from the heading on (headword unchanged)
Page ranges for the two halves are apportioned by character offset and
flagged as estimates in provenance. Originals backed up to
repair_archive/geogeol_backup/. One line is inserted per file, so
diffs.jsonl refs at or after the insertion point are remapped (+1) —
use --remap-diffs to do that in the same run.

Usage: python3 scripts/repair_geog_geol_weld.py [--dry-run] [--remap-diffs]
"""
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_absorbed_splits import seg_html, is_cross_reference, extract_cross_refs

# (file, prev_lineno, cur_lineno) verified against the store 2026-08-01
TARGETS = [
    ("EB.9_ed4_v09_Part2_Gardening-GOT_193109111.jsonl", 235, 236),
    ("EB.10_ed5_v09_FOR-GOT_193109108.jsonl", 795, 796),
    ("EB.11_ed6_v09_FOR-GOT_192547782.jsonl", 773, 774),
]
GEOG_DEF = re.compile(r"(?:\d?\s*Definition\.\s*)?GEOGRAPHY is that part of knowledge")
GEOL_HEAD = "G E O L O G Y"
CONT = "parts of the earth"  # continuation point at head of cur record


def pages(rec, frac, which):
    """Apportion printed/image page ranges by character fraction."""
    out = {}
    for a, b in (("printed_page_start", "printed_page_end"),
                 ("image_page_start", "image_page_end")):
        p0, p1 = rec.get(a), rec.get(b)
        if p0 is None or p1 is None:
            continue
        mid = round(p0 + frac * (p1 - p0))
        out[a], out[b] = (p0, mid) if which == "first" else (mid, p1)
    return out


def rebuild_fields(rec, headword=None):
    body = rec["body_text"]
    if headword:
        rec["headword"] = headword
        rec["base_headword"] = headword
        rec["is_cross_reference"] = is_cross_reference(headword, body)
    rec["body_html"] = seg_html(body)
    rec["char_count"] = len(body)
    rec["cross_refs"] = extract_cross_refs(body)[:50]
    return rec


def main():
    dry = "--dry-run" in sys.argv
    adir = Path("article_data")
    bak = Path("repair_archive/geogeol_backup")
    if not dry:
        bak.mkdir(parents=True, exist_ok=True)

    inserts = {}  # file -> insertion lineno (for diff remap)
    for fname, pl, cl in TARGETS:
        p = adir / fname
        recs = [json.loads(l) for l in p.open()]
        prev, cur = recs[pl], recs[cl]
        assert prev["headword"].startswith("GEOGRAPHICAL"), (fname, prev["headword"])
        assert cur["headword"] == "GEOLOGY", (fname, cur["headword"])

        m = GEOG_DEF.search(prev["body_text"])
        b_cont = cur["body_text"].find(CONT)
        b_geol = cur["body_text"].find(GEOL_HEAD)
        assert m and 0 <= b_cont < 60 and b_geol > 100_000, \
            (fname, m and m.start(), b_cont, b_geol)

        geog_head = prev["body_text"][m.start():].strip()
        geog_cont = cur["body_text"][b_cont:b_geol].rstrip()
        geol_body = cur["body_text"][b_geol:].strip()
        frac = b_geol / len(cur["body_text"])

        # prev: GEOGRAPHICAL MILE proper
        prev["body_text"] = prev["body_text"][:m.start()].strip()
        prev.setdefault("provenance", {})["weld_repair"] = \
            "GEOGRAPHY opening split out (geog-geol weld repair)"
        rebuild_fields(prev)

        # new GEOGRAPHY record
        geog = {k: cur[k] for k in ("volume_num", "eb_code", "identifier",
                                    "alpha_range") if k in cur}
        geog.update(pages(cur, frac, "first"))
        geog.update({
            "headword": "GEOGRAPHY", "base_headword": "GEOGRAPHY",
            "qualifier": None, "type": "treatise",
            "detected_by": "weld-repair-split", "is_cross_reference": False,
            "body_text": geog_head + " " + geog_cont,
            "provenance": {"split_from": "GEOLOGY (welded record)",
                           "source": "geog-geol-weld-repair",
                           "pages_estimated": True},
        })
        rebuild_fields(geog)

        # cur: the true GEOLOGY treatise
        cur["body_text"] = geol_body
        cur.update(pages(cur, frac, "second"))
        cur.setdefault("provenance", {})["weld_repair"] = \
            "GEOGRAPHY content split out; pages estimated"
        rebuild_fields(cur)

        out = recs[:cl] + [geog] + recs[cl:]
        inserts[fname] = cl
        print(f"{fname}:")
        print(f"  MILE -> {prev['char_count']:,}  GEOGRAPHY -> "
              f"{geog['char_count']:,}  GEOLOGY -> {cur['char_count']:,}")
        if not dry:
            shutil.copy(p, bak / fname)
            with p.open("w", encoding="utf-8") as fh:
                for r in out:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    if "--remap-diffs" in sys.argv:
        dp = Path("diffs.jsonl")
        n_fix = 0
        lines = []
        for line in dp.open():
            d = json.loads(line)
            for fld in ("from_ref", "to_ref"):
                ref = d.get(fld) or ""
                fname, _, ln = ref.rpartition(":")
                if fname in inserts and ln and int(ln) >= inserts[fname]:
                    d[fld] = f"{fname}:{int(ln) + 1}"
                    n_fix += 1
            lines.append(json.dumps(d, ensure_ascii=False))
        print(f"diffs.jsonl refs remapped: {n_fix}")
        if not dry:
            shutil.copy(dp, bak / "diffs.jsonl")
            dp.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("(dry-run — nothing written)" if dry else "applied")


if __name__ == "__main__":
    main()
