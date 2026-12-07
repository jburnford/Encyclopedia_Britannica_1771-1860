#!/usr/bin/env python3
"""Check grounded place senses against an independent gold set: the Open Empire port
gazetteer (spark-drive-archive/ports/port_gazetteer.tsv), whose QIDs were linked separately.

A port and a sense are compared when they share a name key and, if both carry points,
lie within 60 km of each other. Agreement = same QID. Disagreements are printed for review
(either side may be wrong).

Run: python3 scripts/ground_places_eval.py [--gaz PATH]
"""
import argparse
import csv
import json
import re
import unicodedata
from collections import Counter
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def norm(s):
    s = (s or "").upper()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


def km(a, b):
    p = radians
    x = sin(p(b[0] - a[0]) / 2) ** 2 + cos(p(a[0])) * cos(p(b[0])) * sin(p(b[1] - a[1]) / 2) ** 2
    return 2 * 6371 * asin(sqrt(min(1.0, x)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gaz", default="/home/jic823/spark-drive-archive/ports/port_gazetteer.tsv")
    ap.add_argument("--show", type=int, default=40)
    ap.add_argument("--senses", default=str(ROOT / "grounding/place_senses_wikidata.jsonl"),
                    help="grounded senses; place_senses_adjudicated.jsonl after the LLM tier")
    args = ap.parse_args()
    senses = [json.loads(l) for l in open(args.senses)]
    by_key = {}
    for s in senses:
        by_key.setdefault(norm(s["display"]), []).append(s)
        by_key.setdefault(s["lineage_key"], []).append(s)
    st = Counter()
    bad = []
    for p in csv.DictReader(open(args.gaz), delimiter="\t"):
        if p["place_kind"] != "port" or not p["wikidata_qid"]:
            continue
        cand = {id(s): s for k in {norm(p["port_name"]), norm(re.split(r"[,(]", p["port_name"])[0])}
                for s in by_key.get(k, [])}.values()
        cand = [s for s in cand if s["status"] == "accepted"]
        if not cand:
            continue
        try:
            pt = (float(p["lat"]), float(p["lon"]))
        except ValueError:
            pt = None
        hit = [s for s in cand if s["qid"] == p["wikidata_qid"]]
        if hit:
            st["agree"] += 1
            st["agree:" + hit[0]["method"]] += 1
            continue
        # a disagreement only counts if an accepted sense's chosen item lies near the port:
        # otherwise the encyclopedia sense is a different place of the same name
        same_place = [s for s in cand if pt and s.get("wd_coords") and km(pt, s["wd_coords"]) <= 60]
        if not same_place:
            st["different_place_same_name"] += 1
            continue
        st["disagree"] += 1
        st["disagree:" + same_place[0]["method"]] += 1
        bad.append((p["port_name"], p["wikidata_qid"], p["wd_label"],
                    [(s["sense_id"], s["qid"], s["wd_label"], s["method"]) for s in same_place]))
    print(dict(st))
    for b in bad[: args.show]:
        print(b)


if __name__ == "__main__":
    main()
