#!/usr/bin/env python3
"""B4 (scoped): split the few genuine absorbed welds remaining in the re-parsed
EB.15/EB.16 after the B1 fix. A corpus-wide re-detection produced 1151 candidates
but a ref-text pre-filter showed only 5 are real welds (the rest are genuine
editorial absences, not welds), so these are handled deterministically here
rather than via an LLM adjudication pass.

Each entry: (file, absorber base_headword, recovered headword, exact start marker
in the absorber body). The body is split at the marker; the tail becomes a new
absorption-split article.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_absorbed_splits import seg_html, is_cross_reference, extract_cross_refs

WELDS = [
    ("EB.15_ed7_v04_Astronomy-BOR_193108322.jsonl", "BETEL", "BETELFAGUI", "BETELFAGUI, a town of Asia"),
    ("EB.15_ed7_v09_England-FRA_193696084.jsonl", "ENGRAFTING", "ENGRAILED", "ENGRAILED, or INGRAILED"),
    ("EB.15_ed7_v18_PLA-QUI_193469092.jsonl", "PUMICE-STONE RIVER", "PUMP", "PUMP, an hydraulic machine"),
    ("EB.15_ed7_v20_Sculpture-SUR_193913444.jsonl", "SLACKEN", "SLAVERY", "SLAVERY is a word"),
    ("EB.16_ed8_v20_Seamanship-SZO_193469393.jsonl", "SLAVE LAKE", "SLAVERY", "SLAVERY is a word"),
]


def new_article(template, headword, body):
    body = body.strip()
    r = {k: template[k] for k in (
        "volume_num", "eb_code", "identifier", "alpha_range",
        "printed_page_start", "printed_page_end", "image_page_start",
        "image_page_end") if k in template}
    r.update({
        "headword": headword, "base_headword": headword, "qualifier": None,
        "type": "article", "detected_by": "absorption-split",
        "is_cross_reference": is_cross_reference(headword, body),
        "body_text": body, "body_html": seg_html(body),
        "cross_refs": extract_cross_refs(body)[:50], "char_count": len(body),
        "provenance": {"split_from": template["base_headword"],
                       "source": "suppl-weld-split"},
    })
    return r


def main():
    dry = "--dry-run" in sys.argv
    adir = Path("article_data")
    by_file = {}
    for f, absb, hw, marker in WELDS:
        by_file.setdefault(f, []).append((absb, hw, marker))

    for f, welds in by_file.items():
        p = adir / f
        recs = [json.loads(l) for l in p.open()]
        out = []
        for r in recs:
            out.append(r)
            for absb, hw, marker in welds:
                if r["base_headword"] != absb:
                    continue
                b = r["body_text"]
                off = b.find(marker)
                if off < 10:
                    print(f"  SKIP {absb}->{hw}: marker not found (off={off})")
                    continue
                tail = b[off:].strip()
                r["body_text"] = b[:off].strip()
                r["body_html"] = seg_html(r["body_text"])
                r["char_count"] = len(r["body_text"])
                r.setdefault("provenance", {})["absorbed_split"] = {
                    "recovered": [hw], "source": "suppl-weld-split"}
                out.append(new_article(r, hw, tail))
                print(f"  {absb} -> {hw}: split out {len(tail)} chars (absorber now {r['char_count']})")
        if not dry:
            with p.open("w", encoding="utf-8") as fh:
                for r in out:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    if dry:
        print("(dry-run)")


if __name__ == "__main__":
    main()
