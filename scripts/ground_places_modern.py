#!/usr/bin/env python3
"""Tier 3 of place grounding: candidates from the modern names the LLM gave.

When the adjudicator (ground_places_adjudicate.py) found no fitting candidate it often named the
place as it is known today (BOSNASERAJO -> Sarajevo, HORNSEY in the East Riding -> Hornsea).
Those names are leads, not links. This script looks them up in the local Wikidata snapshot
(label, any extracted-language label, alias), keeps items in the stated present country
and of a compatible place type, and writes them as fresh review senses
(`place_senses_modern.jsonl`, same layout as place_senses_wikidata.jsonl) for a second
adjudication pass, which decides from the article text whether the item is the place.

Run on spark (needs the snapshot and the venv with duckdb):
  python ground_places_modern.py --workdir grounding
Inputs in workdir: place_identified_names.tsv, place_senses_adjudicated.jsonl. For the senses
that never had a candidate: --names place_identified_names_nc.tsv --base place_senses_tier4.jsonl
--out place_senses_modern_nc.jsonl.
"""
import argparse
import csv
import json
import re
import time
import unicodedata
from pathlib import Path

import duckdb

from ground_places_match import SQL_NORM, WD, class_kinds, compat, km, norm

COUNTRY_ALIASES = {
    "united kingdom": ["united kingdom", "england", "scotland", "wales", "northern ireland", "great britain"],
    "united states": ["united states", "united states of america"],
    "usa": ["united states of america"],
    "czech republic": ["czech republic", "czechia"],
    "czechia": ["czech republic", "czechia"],
    "turkey": ["turkey", "türkiye"],
    "türkiye": ["turkey", "türkiye"],
    "netherlands": ["netherlands", "kingdom of the netherlands"],
    "myanmar": ["myanmar", "burma"],
    "ivory coast": ["ivory coast", "côte d'ivoire"],
    "côte d'ivoire": ["ivory coast", "côte d'ivoire"],
    "democratic republic of the congo": ["democratic republic of the congo"],
    "republic of the congo": ["republic of the congo"],
    "north macedonia": ["north macedonia"],
    "russia": ["russia", "russian federation"],
    "palestine": ["state of palestine", "palestine", "israel"],
    "israel": ["israel", "state of palestine"],
    "eswatini": ["eswatini", "swaziland"],
    "east timor": ["east timor", "timor-leste"],
    "cape verde": ["cape verde", "cabo verde"],
}


def lower_plain(s):
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c)).replace("the ", "").strip()


def name_variants(name):
    out = {name}
    out.add(re.sub(r"\s*\(.*?\)", "", name))
    out.add(name.split(",")[0])
    for part in re.split(r"\s*/\s*|\s+or\s+", name):
        out.add(part)
    out = {norm(v) for v in out if v and v.strip()}
    return {k for k in out if len(k) >= 3}


def country_ok(country, p17_labels, desc):
    if not country:  # regions spanning countries (Andes): no country filter
        return True
    c = lower_plain(country)
    wanted = [lower_plain(x) for x in COUNTRY_ALIASES.get(c, [c])]
    labs = [lower_plain(x) for x in p17_labels]
    d = lower_plain(desc)
    return any(w and (w in labs or any(w in lab or lab in w for lab in labs if lab) or w in d) for w in wanted)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default="grounding")
    ap.add_argument("--names", default="place_identified_names.tsv")
    ap.add_argument("--base", default="place_senses_adjudicated.jsonl")
    ap.add_argument("--out", default="place_senses_modern.jsonl")
    args = ap.parse_args()
    work = Path(args.workdir)
    rows = list(csv.DictReader(open(work / args.names), delimiter="\t"))
    want = {r["sense_id"]: r for r in rows}
    senses = {}
    for line in open(work / args.base):
        s = json.loads(line)
        if s["sense_id"] in want:
            senses[s["sense_id"]] = s
    keys = {sid: name_variants(r["modern_name"]) for sid, r in want.items()}
    allkeys = sorted({k for ks in keys.values() for k in ks})
    print(f"{len(rows)} senses, {len(allkeys)} name keys", flush=True)

    con = duckdb.connect()
    con.execute("PRAGMA threads=18")
    con.execute("create temp table keys(k varchar)")
    con.executemany("insert into keys values (?)", [(k,) for k in allkeys])
    t = time.time()
    con.execute(f"""
      create temp table hits as
        with src as (select qid, label_en, labels, aliases from read_parquet('{WD}') where lat is not null),
        names as (
          select qid, label_en as n from src where label_en is not null
          union all select qid, unnest(regexp_extract_all(coalesce(labels, ''), ':"([^"]+)"', 1)) from src
          union all select qid, unnest(regexp_extract_all(coalesce(aliases, ''), '"([^"]+)"', 1)) from src)
        select distinct qid, {SQL_NORM.format(x='n')} as k from names
        where {SQL_NORM.format(x='n')} in (select k from keys)""")
    con.execute(f"""
      create temp table it as
        select s.qid, label_en, description_en, sitelinks, lat, lon, instance_of, country
        from read_parquet('{WD}') s semi join (select distinct qid from hits) h using (qid)""")
    con.execute(f"""
      create temp table lab as
        select qid, label_en from read_parquet('{WD}') s semi join (
          select distinct unnest(list_concat(coalesce(instance_of, []), coalesce(country, []))) as qid from it) r
        using (qid)""")
    print(f"snapshot lookup: {time.time() - t:.0f}s", flush=True)
    labels = dict(con.execute("select qid, label_en from lab").fetchall())
    by_key = {}
    for qid, k in con.execute("select qid, k from hits").fetchall():
        by_key.setdefault(k, set()).add(qid)
    items = {}
    for qid, lab, desc, sl, lat, lon, inst, ctry in con.execute("select * from it").fetchall():
        items[qid] = {"qid": qid, "label": lab, "desc": desc or "", "sitelinks": sl or 0,
                      "wd_coords": [lat, lon], "p31": [labels.get(q, "") for q in inst or []],
                      "p17": [labels.get(q, "") for q in ctry or []]}

    stats = {"senses": 0, "with_candidates": 0, "no_hit": 0, "no_country_match": 0}
    with open(work / args.out, "w") as fh:
        for sid, r in want.items():
            s = senses.get(sid)
            if not s or s["status"] not in ("review", "no_candidate"):
                continue
            stats["senses"] += 1
            qids = set().union(*(by_key.get(k, set()) for k in keys[sid]))
            if not qids:
                stats["no_hit"] += 1
                continue
            cands = []
            for q in qids:
                c = items[q]
                if not country_ok(r["country"], c["p17"], c["desc"]):
                    continue
                kinds = class_kinds(c["p31"])
                cp = compat(s["kind"], kinds, "ancient" in s.get("flags", []), s.get("kind_words", []))
                if cp < 0.3:
                    continue
                d = km(s["coords"], c["wd_coords"]) if s.get("coords") else None
                if d is not None and d > 800:
                    continue
                cands.append({"qid": q, "label": c["label"], "desc": c["desc"], "sitelinks": c["sitelinks"],
                              "kinds": sorted(kinds), "compat": cp, "km": d, "wd_coords": c["wd_coords"],
                              "via": "modern_name"})
            if not cands:
                stats["no_country_match"] += 1
                continue
            cands.sort(key=lambda c: (-c["compat"], -c["sitelinks"]))
            stats["with_candidates"] += 1
            out = dict(s)
            out.update(status="review", top=cands[:8], n_candidates=len(cands),
                       modern_name=r["modern_name"], modern_country=r["country"])
            fh.write(json.dumps(out, ensure_ascii=False) + "\n")
    print(stats)


if __name__ == "__main__":
    main()
