#!/usr/bin/env python3
"""World-knowledge expansion metrics (FINDINGS Finding 11), rebuildable.

Three CSVs from britannica.duckdb:

  analysis/world_place_births.csv   place-lineage births per edition
                                    (entity_type='place' from the tags
                                    table; raw counts — screen top lists
                                    with lineage_health before quoting,
                                    alignment residue inflates them)
  analysis/world_mentions.csv       per-edition mention counts for the
                                    explorer / region / peoples term set
  analysis/world_cook_test.csv      articles-containing-term for the
                                    Cook/First Fleet information boundary

Usage: python3 scripts/world_knowledge.py [--db britannica.duckdb]
"""
import argparse
import csv
import os
import re

import duckdb

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_EDS = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]

EXPLORERS = ["Captain Cook", "Mungo Park", "Humboldt", "Livingstone",
             "Clapperton", "Burckhardt", "Flinders", "Bougainville",
             "Vancouver", "Denham", "Barth"]
REGIONS = ["Otaheite", "Tahiti", "New Holland", "Australia", "Polynesia",
           "New Zealand", "Sandwich Islands", "Timbuctoo", "Sahara",
           "Abyssinia", "interior of Africa", "Kamtschatka"]
PEOPLES = ["ethnology", "ethnography", "philology", "human race",
           "races of men", "savages", "aborigines", "Esquimaux",
           "Hottentots", "New Zealanders"]
COOK_TERMS = ["Otaheite", "New Zealand", "Captain Cook", "Botany Bay",
              "Sandwich Islands", "New South Wales", "Port Jackson",
              "Owhyhee"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(REPO, "britannica.duckdb"))
    ap.add_argument("--outdir", default=os.path.join(REPO, "analysis"))
    args = ap.parse_args()
    con = duckdb.connect(args.db, read_only=True)

    # ---------- place births ----------
    rows = con.execute("""
        SELECT regexp_extract(l.editions_present, '^([^,]+)', 1) AS first_eb,
               count(*) AS births,
               count(*) FILTER (WHERE l.peak_chars >= 2000) AS substantial_2k,
               count(*) FILTER (WHERE l.peak_chars >= 5000) AS substantial_5k
        FROM lineages l JOIN tags t ON t.lineage_key = l.key
        WHERE t.entity_type = 'place' AND l.editions_present <> ''
        GROUP BY 1""").fetchall()
    order = {eb: i for i, eb in enumerate(
        ["EB.1", "EB.4", "EB.5", "EB.7", "EB.9", "EB.10", "EB.11",
         "EB.12", "EB.15", "EB.16"])}
    rows.sort(key=lambda r: order.get(r[0], 99))
    with open(os.path.join(args.outdir, "world_place_births.csv"), "w") as f:
        w = csv.writer(f)
        w.writerow(["first_edition", "births", "substantial_2k",
                    "substantial_5k"])
        w.writerows(rows)

    # ---------- mention trajectories ----------
    with open(os.path.join(args.outdir, "world_mentions.csv"), "w") as f:
        w = csv.writer(f)
        w.writerow(["group", "term"] + MAIN_EDS)
        for group, terms in (("explorer", EXPLORERS), ("region", REGIONS),
                             ("peoples", PEOPLES)):
            for term in terms:
                # (?i) matches eb_evidence.py mentions' default -- the
                # FINDINGS Finding 11 tables were produced case-insensitively
                pat = r"(?i)\b" + re.escape(term) + r"\b"
                got = dict(con.execute(
                    """SELECT eb, sum(len(regexp_extract_all(body, ?)))
                       FROM article_text GROUP BY eb""", [pat]).fetchall())
                w.writerow([group, term] +
                           [int(got.get(e) or 0) for e in MAIN_EDS])
                print(f"  {group}/{term}")

    # ---------- Cook test ----------
    with open(os.path.join(args.outdir, "world_cook_test.csv"), "w") as f:
        w = csv.writer(f)
        w.writerow(["term", "EB.1_articles", "EB.4_articles",
                    "EB.5_articles"])
        for term in COOK_TERMS:
            got = dict(con.execute(
                """SELECT eb, count(*) FROM article_text
                   WHERE eb IN ('EB.1','EB.4','EB.5') AND body ILIKE ?
                   GROUP BY eb""", [f"%{term}%"]).fetchall())
            w.writerow([term] + [got.get(e, 0)
                                 for e in ("EB.1", "EB.4", "EB.5")])

    con.close()
    print("wrote 3 CSVs to", args.outdir)


if __name__ == "__main__":
    main()
