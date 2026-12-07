#!/usr/bin/env python3
"""Stage 2 of place grounding: match place senses to the local Wikidata snapshot.

Input:  grounding/place_senses.jsonl (from ground_places_export.py)
Output: grounding/place_senses_wikidata.jsonl  one row per sense, with status and evidence
        grounding/place_review_queue.tsv        senses not accepted, with top candidates
        grounding/place_record_qids.tsv         ref -> qid for every record of an accepted sense

Runs where the slim snapshot lives (spark):
  WD_SLIM_GLOB=/mnt/data/jic823/wikidata/20261109/slim/*.parquet \
  /mnt/data/jic823/wikidata/venv/bin/python scripts/ground_places_match.py [--workdir grounding]

Candidate pass (DuckDB, cached as parquet in --workdir so re-scoring is quick):
  1. name: every snapshot item with coordinates whose English label, a label in any extracted
     language, an English/French alias, or an official/native name (P1448/P1705) normalises to
     one of the sense's name keys.
  2. spatial: for senses with printed coordinates, items within ~80 km whose English label is
     close in spelling (Jaro-Winkler >= 0.88) -- catches period spellings (BILBOA, GUIAQUIL).
  3. context: labels of each candidate's classes (P31), countries (P17) and two levels of
     P131 (located in), so the encyclopedia's "a town of Ireland, in the province of Leinster"
     can be compared with them.

Scoring is deterministic (see decide()); every accepted sense records the rule that
accepted it. Nothing here calls a web API.
"""
import argparse
import csv
import json
import math
import os
import re
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

import duckdb

WD = os.environ.get("WD_SLIM_GLOB", "/mnt/data/jic823/wikidata/20261109/slim/*.parquet")
SNAPSHOT = "2026-11-09"

SQL_NORM = "regexp_replace(upper(strip_accents(replace(replace(replace({x}, 'æ', 'ae'), 'Æ', 'AE'), 'œ', 'oe'))), '[^A-Z]', '', 'g')"


def norm(s):
    s = (s or "").upper().replace("Æ", "AE").replace("Œ", "OE").replace("ß", "SS")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


def km(a, b):
    p = math.radians
    x = math.sin(p(b[0] - a[0]) / 2) ** 2 + math.cos(p(a[0])) * math.cos(p(b[0])) * math.sin(p(b[1] - a[1]) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(min(1.0, x)))


# ---------------------------------------------------------------- candidates
def build_candidates(senses, work):
    con = duckdb.connect()
    con.execute("PRAGMA threads=18")
    con.execute("SET preserve_insertion_order=false")
    keys = sorted({k for s in senses for k in s["name_keys"]})
    con.execute("create temp table keys(k varchar)")
    con.executemany("insert into keys values (?)", [(k,) for k in keys])

    name_pq = work / "_cand_name.parquet"
    if not name_pq.exists():
        t = time.time()
        con.execute(f"""
          copy (
            with src as (
              select qid, label_en, labels, aliases,
                     regexp_extract_all(coalesce(claims, ''), '"P(?:1448|1705|1813)":\\[[^\\]]*') as offi
              from read_parquet('{WD}') where lat is not null),
            names as (
              select qid, label_en as n, 'label_en' as via from src where label_en is not null
              union all
              select qid, unnest(regexp_extract_all(coalesce(labels, ''), ':"([^"]+)"', 1)), 'label' from src
              union all
              select qid, unnest(regexp_extract_all(coalesce(aliases, ''), '"([^"]+)"', 1)), 'alias' from src
              union all
              select qid, unnest(regexp_extract_all(array_to_string(offi, ' '), '"text":"([^"]+)"', 1)), 'official' from src)
            select distinct qid, {SQL_NORM.format(x='n')} as k, via
            from names where {SQL_NORM.format(x='n')} in (select k from keys)
          ) to '{name_pq}' (format parquet)""")
        print(f"name candidates: {time.time() - t:.0f}s", flush=True)

    sp_pq = work / "_cand_spatial.parquet"
    coord_senses = [(s["sense_id"], s["coords"][0], s["coords"][1], k)
                    for s in senses if s["coords"] for k in s["name_keys"]]
    if not sp_pq.exists():
        t = time.time()
        con.execute("create temp table cs(sense_id varchar, lat double, lon double, k varchar)")
        con.executemany("insert into cs values (?,?,?,?)", coord_senses)
        con.execute(f"""
          copy (
            with it as (
              select qid, {SQL_NORM.format(x='label_en')} as lk, lat, lon,
                     cast(floor(lat) as int) as cy, cast(floor(lon) as int) as cx
              from read_parquet('{WD}') where lat is not null and label_en is not null and sitelinks >= 1),
            c2 as (
              select cs.*, cast(floor(lat) as int) + dy as cy, cast(floor(lon) as int) + dx as cx
              from cs, (select unnest([-1,0,1]) dy), (select unnest([-1,0,1]) dx))
            select c2.sense_id, it.qid, c2.k, jaro_winkler_similarity(it.lk, c2.k) as jw
            from c2 join it on it.cy = c2.cy and it.cx = c2.cx
            where abs(it.lat - c2.lat) < 0.75 and abs(it.lon - c2.lon) < 1.1
              and length(it.lk) >= 3 and jaro_winkler_similarity(it.lk, c2.k) >= 0.88
          ) to '{sp_pq}' (format parquet)""")
        print(f"spatial candidates: {time.time() - t:.0f}s", flush=True)

    # candidate rows
    item_pq = work / "_cand_items.parquet"
    if not item_pq.exists():
        t = time.time()
        con.execute(f"""
          create temp table cq as
            select distinct qid from read_parquet('{name_pq}') union select distinct qid from read_parquet('{sp_pq}')""")
        con.execute(f"""
          copy (select s.qid, label_en, description_en, sitelinks, lat, lon, instance_of, country,
                       regexp_extract_all(coalesce(claims, ''), '"P131":\\[[^\\]]*') as p131raw,
                       enwiki
                from read_parquet('{WD}') s semi join cq using (qid)) to '{item_pq}' (format parquet)""")
        print(f"candidate items: {time.time() - t:.0f}s", flush=True)

    ref_pq = work / "_cand_refs.parquet"
    if not ref_pq.exists():
        t = time.time()
        con.execute(f"""
          create temp table r1 as
            select distinct unnest(list_concat(coalesce(instance_of, []), coalesce(country, []),
                   regexp_extract_all(array_to_string(p131raw, ' '), '"v":"(Q\\d+)"', 1))) as qid
            from read_parquet('{item_pq}')""")
        con.execute(f"""
          create temp table l1 as
            select qid, label_en, country, regexp_extract_all(coalesce(claims, ''), '"P131":\\[[^\\]]*') as p131raw
            from read_parquet('{WD}') s semi join r1 using (qid)""")
        con.execute("""
          create temp table r2 as
            select distinct unnest(list_concat(coalesce(country, []),
                   regexp_extract_all(array_to_string(p131raw, ' '), '"v":"(Q\\d+)"', 1))) as qid from l1
            except select qid from l1""")
        con.execute(f"""
          copy (select qid, label_en, country, p131raw from l1
                union all
                select qid, label_en, country, regexp_extract_all(coalesce(claims, ''), '"P131":\\[[^\\]]*')
                from read_parquet('{WD}') s semi join r2 using (qid)) to '{ref_pq}' (format parquet)""")
        print(f"context labels: {time.time() - t:.0f}s", flush=True)

    name_rows = con.execute(f"select qid, k, via from read_parquet('{name_pq}')").fetchall()
    sp_rows = con.execute(f"select sense_id, qid, k, jw from read_parquet('{sp_pq}')").fetchall()
    items = {}
    for qid, lab, desc, sl, lat, lon, inst, ctry, p131raw, enwiki in con.execute(
            f"select * from read_parquet('{item_pq}')").fetchall():
        p131 = re.findall(r'"v":"(Q\d+)"', " ".join(p131raw or []))
        items[qid] = {"qid": qid, "label": lab, "desc": desc or "", "sitelinks": sl or 0, "lat": lat, "lon": lon,
                      "p31": inst or [], "p17": ctry or [], "p131": p131, "enwiki": enwiki}
    refs = {}
    for qid, lab, ctry, p131raw in con.execute(f"select * from read_parquet('{ref_pq}')").fetchall():
        refs[qid] = {"label": lab or "", "p17": ctry or [], "p131": re.findall(r'"v":"(Q\d+)"', " ".join(p131raw or []))}
    return name_rows, sp_rows, items, refs


# ---------------------------------------------------------------- scoring
FACILITY_RX = (r"\b(station|railway|airport|aerodrome|building|town hall|hall|church|cathedral|chapel|school|university|"
               r"college|hospital|bridge|stadium|monument|house|terminal|museum|hotel|street|road|square|park|"
               r"cemetery|mine|lighthouse|ship|shipwreck|wreck|distillery|brewery|factory|mill|cinema|theatre|"
               r"market|marketplace|shop|company|club|team|electoral|constituency|polling|battle|siege|event|"
               r"castle|fort|fortification|fortress|citadel|manor|palace|tower|port|seaport|harbou?r facility|"
               r"dock|wharf|pier|marina|quay|bus stop|tram stop|metro|ward of|business|enterprise|organization|"
               r"ministry|parliament|diocese|archdiocese|deanery|grave|tomb|statue|painting|film|book|album|song|"
               r"wikimedia|family name|given name|surname|human|person|taxon|species|genus|worship|temple|mosque|"
               r"conference|convention|treaty|festival|competition|election|season|edition|meeting|award)\b")

CLASS_KIND = [
    ("river", r"\b(river|stream|tributary|watercourse|creek|wadi|distributary)\b"),
    ("island", r"\b(island|islet|archipelago|atoll|skerry|cay|key|stack)\b"),
    ("water", r"\b(lake|loch|lough|bay|gulf|sea|strait|channel|sound|fjord|firth|lagoon|harbou?r|inlet|estuary|canal|reservoir|roadstead|cove|marginal sea|body of water)\b"),
    ("relief", r"\b(mountain|hill|range|cape|peninsula|headland|promontory|valley|forest|desert|plain|volcano|isthmus|pass|glacier|cave|waterfall|coast|spring|summit|massif|plateau|moor|point)\b"),
    ("ancient", r"\b(ancient|archaeological|roman|greek|polis|tell|ruins?|former settlement|deserted|lost city|abandoned)\b"),
    ("admin", r"\b(county|province|kingdom|region|state|country|district|parish|duchy|principality|empire|department|"
              r"administrative|territory|canton|oblast|governorate|colony|electorate|margraviate|landgraviate|"
              r"bishopric|prince-bishopric|historical country|historic county|lordship|unitary authority|"
              r"council area|regency|division|prefecture|voivodeship|commune of|arrondissement|municipality of|"
              r"mandal|tehsil|taluk|republic|confederation|island country|sovereign state|dependent territory)\b"),
    ("settlement", r"\b(city|town|village|municipality|commune|settlement|capital|hamlet|borough|suburb|"
                   r"comune|market town|locality|county seat|township|frazione|burgh|"
                   r"big city|metropolis|cathedral city|spa town|seaside resort|ville|"
                   r"census-designated place|unincorporated community|populated place|human settlement|"
                   r"stadt|gemeinde|ortsteil|parish seat|area|quarter|neighbourhood|neighborhood|place|urban area|"
                   r"conurbation|agglomeration)\b"),
]
COMPAT = {
    ("settlement", "settlement"): 1.0, ("settlement", "admin"): 0.6, ("settlement", "ancient"): 0.9,
    ("admin", "admin"): 1.0, ("admin", "settlement"): 0.5, ("admin", "island"): 0.6, ("admin", "ancient"): 0.6,
    ("river", "river"): 1.0,
    ("island", "island"): 1.0, ("island", "admin"): 0.7, ("island", "relief"): 0.4, ("island", "settlement"): 0.2,
    ("water", "water"): 1.0, ("water", "settlement"): 0.3, ("water", "river"): 0.3,
    ("relief", "relief"): 1.0, ("relief", "island"): 0.4, ("relief", "water"): 0.3, ("relief", "settlement"): 0.2,
}
CTX_STOP = {"north", "south", "east", "west", "northern", "southern", "eastern", "western", "upper", "lower",
            "great", "little", "county", "province", "river", "town", "city", "island", "lake", "kingdom",
            "empire", "part", "parts", "near", "coast", "miles", "from", "same", "name", "which", "with",
            "this", "that", "they", "their", "there", "ancient", "antient", "called", "romans", "latin", "greek",
            "europe", "asia", "africa", "america", "american", "british", "port", "royal", "saint", "lake", "mount",
            "isle", "sea", "bay", "cape", "fort", "district", "shire", "hundred", "riding", "circle", "duchy",
            "lat", "long", "pliny", "ptolemy", "strabo", "livy", "mela", "stephanus", "herodotus"}
CTX_ALIASES = {  # period names whose modern descriptions use other words
    "ireland": ["ireland", "irish"], "scotland": ["scotland", "scottish"], "england": ["england", "english"],
    "wales": ["wales", "welsh"], "britain": ["united kingdom", "england", "scotland", "wales"],
    "holland": ["netherlands"], "flanders": ["belgium", "flanders", "france"], "brabant": ["belgium", "netherlands", "brabant"],
    "indostan": ["india"], "hindostan": ["india"], "hindoostan": ["india"], "persia": ["iran", "persia"],
    "muscovy": ["russia"], "russian": ["russia"], "livonia": ["latvia", "estonia", "livonia"],
    "courland": ["latvia"], "turkey": ["turkey", "greece", "bulgaria", "serbia", "albania", "romania", "bosnia", "syria", "iraq", "lebanon", "israel", "palestine"],
    "natolia": ["turkey"], "anatolia": ["turkey"], "romania": ["romania", "greece", "turkey"],
    "silesia": ["poland", "czech", "silesia"], "bohemia": ["czech", "bohemia"], "moravia": ["czech", "moravia"],
    "prussia": ["poland", "germany", "russia", "lithuania", "prussia"], "pomerania": ["poland", "germany", "pomerania"],
    "westphalia": ["germany", "westphalia"], "saxony": ["germany", "saxony"], "swabia": ["germany", "swabia"],
    "franconia": ["germany", "bavaria", "franconia"], "germany": ["germany", "austria", "czech", "poland"],
    "naples": ["italy", "naples"], "piedmont": ["italy", "piedmont"], "lombardy": ["italy", "lombardy"],
    "tuscany": ["italy", "tuscany"], "sicily": ["italy", "sicily"], "sardinia": ["italy", "sardinia"],
    "venetian": ["italy", "croatia", "greece", "venice"], "venice": ["italy", "venice"],
    "papal": ["italy"], "pope": ["italy"], "ecclesiastical": ["italy"],
    "guienne": ["france"], "gascony": ["france"], "normandy": ["france"], "brittany": ["france"], "languedoc": ["france"],
    "provence": ["france"], "picardy": ["france"], "champagne": ["france"], "burgundy": ["france"], "dauphiny": ["france"],
    "poitou": ["france"], "lorrain": ["france"], "lorraine": ["france"], "alsace": ["france"], "orleanois": ["france"],
    "isle of france": ["france"], "french": ["france"], "spanish": ["spain"], "castile": ["spain"], "arragon": ["spain"],
    "catalonia": ["spain"], "andalusia": ["spain"], "galicia": ["spain", "poland", "ukraine"], "biscay": ["spain"],
    "portuguese": ["portugal"], "danish": ["denmark"], "jutland": ["denmark"], "norway": ["norway"], "swedish": ["sweden"],
    "lapland": ["sweden", "finland", "norway"], "finland": ["finland"], "tartary": ["russia", "kazakhstan", "uzbekistan", "mongolia", "china"],
    "siberia": ["russia"], "barbary": ["morocco", "algeria", "tunisia", "libya"], "guinea": ["guinea", "ghana", "nigeria", "sierra leone", "benin", "togo", "ivory coast", "liberia"],
    "negroland": ["mali", "niger", "senegal", "nigeria"], "ethiopia": ["ethiopia", "eritrea"], "abyssinia": ["ethiopia", "eritrea"],
    "new spain": ["mexico"], "mexico": ["mexico"], "peru": ["peru", "bolivia"], "brasil": ["brazil"], "brazil": ["brazil"],
    "chili": ["chile"], "new england": ["massachusetts", "connecticut", "maine", "new hampshire", "vermont", "rhode island"],
    "canada": ["canada", "quebec", "ontario"], "upper canada": ["ontario"], "lower canada": ["quebec"], "canada west": ["ontario"],
    "canada east": ["quebec"], "united states": ["united states"], "virginia": ["virginia", "west virginia"],
    "carolina": ["north carolina", "south carolina"], "east indies": ["indonesia", "india", "malaysia", "philippines"],
    "ceylon": ["sri lanka"], "japan": ["japan"], "china": ["china"], "corea": ["korea"], "jamaica": ["jamaica"],
    "hispaniola": ["haiti", "dominican republic"], "st domingo": ["haiti", "dominican republic"],
    "palestine": ["israel", "palestine", "jordan"], "judea": ["israel", "palestine"], "syria": ["syria", "lebanon", "turkey", "israel"],
    "mesopotamia": ["iraq", "syria", "turkey"], "arabia": ["saudi arabia", "yemen", "oman"],
    "lucania": ["italy", "basilicata", "campania"], "campania": ["italy", "campania"], "latium": ["italy", "lazio"],
    "etruria": ["italy", "tuscany"], "gaul": ["france", "belgium"], "hispania": ["spain", "portugal"],
    "thrace": ["greece", "bulgaria", "turkey"], "macedonia": ["greece", "north macedonia"], "peloponnesus": ["greece"],
    "morea": ["greece"], "achaia": ["greece"], "boeotia": ["greece"], "attica": ["greece"], "thessaly": ["greece"],
    "epirus": ["greece", "albania"], "illyricum": ["croatia", "albania", "bosnia", "montenegro", "serbia"],
    "dalmatia": ["croatia", "montenegro"], "pannonia": ["hungary", "austria", "croatia", "serbia"],
    "asia minor": ["turkey"], "phrygia": ["turkey"], "lydia": ["turkey"], "caria": ["turkey"], "cilicia": ["turkey"],
    "pontus": ["turkey"], "bithynia": ["turkey"], "galatia": ["turkey"], "cappadocia": ["turkey"], "lycia": ["turkey"],
    "ionia": ["turkey"], "mysia": ["turkey"], "pamphylia": ["turkey"], "phoenicia": ["lebanon", "syria", "israel"],
    "egypt": ["egypt"], "numidia": ["algeria", "tunisia"], "mauritania": ["morocco", "algeria"], "libya": ["libya"],
}


def class_kinds(p31_labels):
    kinds = set()
    for lab in p31_labels:
        lab = (lab or "").lower()
        if not lab:
            continue
        if re.search(FACILITY_RX, lab) and not re.search(r"\b(city|town|village|municipality|settlement|commune)\b", lab):
            kinds.add("facility")
            continue
        for k, rx in CLASS_KIND:
            if re.search(rx, lab):
                kinds.add(k)
    return kinds


FORT_WORDS = {"fortress", "fort", "castle", "citadel"}


def compat(sense_kind, cand_kinds, ancient, kind_words=()):
    if "facility" in cand_kinds:
        if FORT_WORDS & set(kind_words):
            return 0.9
        cand_kinds = cand_kinds - {"facility"}
        if not cand_kinds:
            return 0.0
    if not cand_kinds:
        return 0.5  # unknown class: weak, not zero
    if sense_kind is None:
        return 0.6
    best = max((COMPAT.get((sense_kind, ck), 0.0) for ck in cand_kinds), default=0.0)
    if ancient and "ancient" in cand_kinds:
        best = max(best, 1.0)
    return best


def context_terms(sense):
    terms = []
    for phrase in sense["context"]:
        p = phrase.lower().replace("-", " ")
        p = re.sub(r"\b(?:in|of|the|upon|on|de|la|le|du)\b", " ", p)
        p = re.sub(r"\s+", " ", p).strip()
        if not p:
            continue
        alts = set()
        for key, vals in CTX_ALIASES.items():
            if re.search(r"\b" + re.escape(key) + r"\b", p):
                alts.update(vals)
        words = [w for w in re.findall(r"[a-z]{4,}", p) if w not in CTX_STOP]
        if words or alts:
            terms.append((phrase, set(words), alts))
    return terms


def cand_context_text(c, refs):
    """Text to test the encyclopedia's context against, and the same text with the
    country names removed (a match only on 'England' or 'Italy' is weak evidence)."""
    parts, countries = [c["desc"]], []
    for q in c["p17"]:
        countries.append(refs.get(q, {}).get("label", ""))
    for q in c["p131"][:4]:
        r = refs.get(q)
        if not r:
            continue
        parts.append(r["label"])
        for q2 in r["p131"][:3]:
            parts.append(refs.get(q2, {}).get("label", ""))
        for q2 in r["p17"][:2]:
            countries.append(refs.get(q2, {}).get("label", ""))
    specific = " ".join(p for p in parts if p).lower()
    for cl in {x.lower() for x in countries if x}:
        specific = specific.replace(cl, " ")
    # constituent countries of the UK are country-level too
    specific = re.sub(r"\b(united kingdom|uk|england|scotland|wales|northern ireland|ireland)\b", " ", specific)
    return (specific + " " + " ".join(countries)).lower(), specific


def context_hits(terms, text):
    hits = []
    for phrase, words, alts in terms:
        if any(re.search(r"\b" + re.escape(w), text) for w in words) or any(a in text for a in alts):
            hits.append(phrase)
    return hits


def decide(sense, cands):
    """Return (status, chosen, method, note). cands: list of dicts with scores."""
    if "multi" in sense["flags"]:
        return "multi", None, None, "article names several places"
    if not cands:
        return "no_candidate", None, None, ""
    has_xy = bool(sense["coords"])
    usable = [c for c in cands if c["compat"] >= 0.5 or sense["kind"] is None]

    if has_xy:
        near = sorted([c for c in usable if c["km"] is not None and c["km"] <= 75],
                      key=lambda c: (-c["exact"], -c["compat"], c["km"] > 30, -c["sitelinks"], c["km"]))
        if near:
            top = near[0]
            rivals = [c for c in near[1:] if c["exact"] == top["exact"] and c["compat"] >= top["compat"]
                      and c["sitelinks"] >= max(3, top["sitelinks"] * 0.5) and c["km"] <= 30]
            if top["exact"] and not rivals:
                return "accepted", top, "name+printed_coords", f"{top['km']:.0f} km"
            if not top["exact"] and top["jw"] >= 0.9 and top["km"] <= 30 and top["compat"] >= 0.6 and not rivals:
                return "accepted", top, "spelling+printed_coords", f"jw {top['jw']:.2f}, {top['km']:.0f} km"
            if rivals:
                return "review", top, None, "several same-name items near the printed point: " + ", ".join(r["qid"] for r in rivals[:3])

    exact = [c for c in usable if c["exact"]]
    if not exact:
        return "review", (max(cands, key=lambda c: c["score"]) if cands else None), None, "no same-name item of a compatible type"
    exact.sort(key=lambda c: -c["score"])
    top = exact[0]
    second = exact[1] if len(exact) > 1 else None
    margin = top["score"] - (second["score"] if second else 0)
    far = has_xy and top["km"] is not None and top["km"] > 300
    if "person_like" in sense["flags"] and not has_xy:
        return "review", top, None, "opening reads like a biography"
    if sense["kind"] is None and not top["ctx_spec"]:
        return "review", top, None, "no place type in the opening and no specific context"
    if top["ctx"] and margin >= 1.0:
        if far:
            return "review", top, None, f"context agrees but printed point is {top['km']:.0f} km away"
        if not top["ctx_spec"] and not (top["sitelinks"] >= 10 and top["compat"] >= 0.9):
            return "review", top, None, "context agrees only at country level"
        return "accepted", top, "name+context", "; ".join((top["ctx_spec"] or top["ctx"])[:3])
    # prominence: one famous same-name place of the right type, nothing else close, and
    # nothing in the article's own context pointing elsewhere (ABERE "in the deserts of
    # Arabia" is not the French commune)
    ctx_ok = top["ctx"] or not context_terms(sense)
    if (ctx_ok and top["compat"] >= 0.9 and top["sitelinks"] >= 40 and
            (second is None or top["sitelinks"] >= 4 * max(1, second["sitelinks"])) and not far
            and (second is None or not second["ctx"])):
        return "accepted", top, "name+prominence", f"{top['sitelinks']} sitelinks vs {second['sitelinks'] if second else 0}"
    if len(exact) == 1 and top["compat"] >= 0.9 and not far and top["sitelinks"] >= 1 and not context_terms(sense):
        return "accepted", top, "name+unique", "only same-name item of this type"
    return "review", top, None, f"margin {margin:.1f}, context {'yes' if top['ctx'] else 'no'}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", default="grounding")
    ap.add_argument("--rebuild", action="store_true", help="drop cached candidate parquet files")
    args = ap.parse_args()
    work = Path(args.workdir)
    if args.rebuild:
        for p in work.glob("_cand_*.parquet"):
            p.unlink()
    senses = [json.loads(l) for l in open(work / "place_senses.jsonl")]
    name_rows, sp_rows, items, refs = build_candidates(senses, work)

    by_key = defaultdict(dict)
    for qid, k, via in name_rows:
        prev = by_key[k].get(qid)
        if prev != "label_en":
            by_key[k][qid] = via
    sp_by_sense = defaultdict(dict)
    for sid, qid, k, jw in sp_rows:
        sp_by_sense[sid][qid] = max(jw, sp_by_sense[sid].get(qid, 0))

    kinds_cache = {}

    def kinds_of(c):
        if c["qid"] not in kinds_cache:
            kinds_cache[c["qid"]] = class_kinds([refs.get(q, {}).get("label") for q in c["p31"]])
        return kinds_cache[c["qid"]]

    out, queue, rec_rows = [], [], []
    from collections import Counter
    stats = Counter()
    for s in senses:
        terms = context_terms(s)
        ancient = "ancient" in s["flags"]
        pool = {}
        for k in s["name_keys"]:
            for qid, via in by_key.get(k, {}).items():
                pool[qid] = {"exact": 1, "via": via, "jw": 1.0}
        for qid, jw in sp_by_sense.get(s["sense_id"], {}).items():
            lab = norm((items.get(qid) or {}).get("label"))
            if not any(abs(len(lab) - len(k)) <= max(2, len(k) // 4) for k in s["name_keys"]):
                continue
            if qid not in pool:
                pool[qid] = {"exact": 0, "via": "spatial", "jw": jw}
        cands = []
        for qid, m in pool.items():
            c = items.get(qid)
            if not c:
                continue
            ck = kinds_of(c)
            d = km(s["coords"], (c["lat"], c["lon"])) if (s["coords"] and c["lat"] is not None) else None
            full_text, spec_text = cand_context_text(c, refs)
            ctx = context_hits(terms, full_text + " " + (c["label"] or "").lower())
            ctx_spec = context_hits(terms, spec_text)
            cp = compat(s["kind"], ck, ancient, s.get("kind_words", []))
            score = (2.0 * min(len(ctx), 1) + 0.5 * max(0, len(ctx) - 1) + 3.0 * cp
                     + 0.8 * math.log10(1 + c["sitelinks"]) + 0.3 * (m["via"] == "label_en"))
            if d is not None:
                score += 1.5 if d <= 50 else (0.5 if d <= 150 else (-1.0 if d > 500 else 0))
            cands.append({**m, "qid": qid, "label": c["label"], "desc": c["desc"], "sitelinks": c["sitelinks"],
                          "wd_coords": [c["lat"], c["lon"]] if c["lat"] is not None else None,
                          "kinds": sorted(ck), "compat": cp, "km": None if d is None else round(d, 1),
                          "ctx": ctx, "ctx_spec": ctx_spec, "score": round(score, 2)})
        cands.sort(key=lambda c: -c["score"])
        status, chosen, method, note = decide(s, cands)
        stats[(status, method)] += 1
        row = {"sense_id": s["sense_id"], "lineage_key": s["lineage_key"], "display": s["display"],
               "kind": s["kind"], "editions": s["editions"], "first_year": s["first_year"], "last_year": s["last_year"],
               "coords": s["coords"], "context": s["context"][:6], "status": status, "method": method, "note": note,
               "qid": chosen["qid"] if (chosen and status == "accepted") else None,
               "wd_label": chosen["label"] if chosen else None, "wd_desc": chosen["desc"] if chosen else None,
               "km": chosen["km"] if chosen else None,
               "wd_coords": chosen["wd_coords"] if chosen else None,
               "n_candidates": len(cands),
               "top": [{k: c[k] for k in ("qid", "label", "desc", "sitelinks", "kinds", "km", "ctx", "ctx_spec", "score", "via",
                                          "compat", "wd_coords")}
                       for c in cands[:8]],
               "snapshot": SNAPSHOT, "opening": s["opening"][:200], "refs": s["refs"]}
        out.append(row)

    # Lineage-sibling pass: sense clustering is deliberately strict, so one place can come
    # out as two senses (RIGA's 1860 entry opens differently from 1771-1823). A sense left
    # in review takes a sibling's QID only if that QID is already among its own same-name
    # candidates, the place types agree, and no printed point contradicts it.
    accepted = defaultdict(dict)
    for r in out:
        if r["status"] == "accepted":
            accepted[r["lineage_key"]][r["qid"]] = r["kind"]
    # only lineages that name a single place so far: in NEWCASTLE or CASTRO a sibling's QID says nothing
    accepted = {lk: q for lk, q in accepted.items() if len(q) == 1}
    for r in out:
        if r["status"] != "review":
            continue
        sib = accepted.get(r["lineage_key"], {})
        if r["kind"] is None:
            continue
        for c in r["top"]:
            if (c["qid"] in sib and c["via"] != "spatial" and sib[c["qid"]] == r["kind"]
                    and (c["ctx_spec"] or not r["context"])
                    and c["compat"] >= 0.6 and (c["km"] is None or c["km"] <= 150)):
                stats[("review", None)] -= 1
                stats[("accepted", "lineage_sibling")] += 1
                r.update(status="accepted", method="lineage_sibling", note=f"same QID as a sibling sense of {r['lineage_key']}",
                         qid=c["qid"], wd_label=c["label"], wd_desc=c["desc"], km=c["km"], wd_coords=c["wd_coords"])
                break
    for r in out:
        if r["status"] == "accepted":
            for ref, eb in zip(r["refs"], r["editions"]):
                rec_rows.append((ref, eb, r["sense_id"], r["qid"], r["wd_label"], r["method"]))
        else:
            queue.append(r)

    with open(work / "place_senses_wikidata.jsonl", "w") as fh:
        for r in out:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(work / "place_record_qids.tsv", "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(["ref", "eb", "sense_id", "qid", "wd_label", "method"])
        w.writerows(rec_rows)
    with open(work / "place_review_queue.tsv", "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(["sense_id", "display", "kind", "editions", "coords", "status", "note", "context", "opening",
                    "cand1", "cand2", "cand3"])
        for r in queue:
            cs = [f"{c['qid']} {c['label']} — {c['desc']} [{c['score']}]" for c in r["top"][:3]] + ["", "", ""]
            w.writerow([r["sense_id"], r["display"], r["kind"], " ".join(r["editions"]), r["coords"], r["status"],
                        r["note"], "; ".join(r["context"]), r["opening"][:160], *cs[:3]])
    total = len(out)
    print(f"{total} senses")
    for (st, m), n in sorted(stats.items(), key=lambda kv: -kv[1]):
        print(f"  {st:14s} {str(m):26s} {n:6d}  {100 * n / total:.1f}%")
    print(f"records with a QID: {len(rec_rows)}")


if __name__ == "__main__":
    main()
