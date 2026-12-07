#!/usr/bin/env python3
"""Stage 1 of place grounding: export place-like article records and group them
into *senses* (one place followed across editions).

A lineage is keyed on the bare headword, so it pools homonyms (KINGSTON holds
Jamaica, Hull, King's County and Canada West). Grounding therefore works on
senses: records of one lineage that describe the same place, at most one per
edition, linked by the similarity of their opening words and printed
coordinates. Each sense is grounded once and the QID is given to every member.

Reads britannica.duckdb (articles, article_text, tags) and reuses the printed
coordinate parser of extract_coords.py. Writes:
  grounding/place_records.jsonl  one row per selected record
  grounding/place_senses.jsonl   one row per sense, the unit sent to Wikidata

Run: python3 scripts/ground_places_export.py
No Wikidata access is needed; stage 2 (ground_places_match.py) runs on spark.
"""
import json
import re
import statistics
import sys
import unicodedata
from collections import Counter, defaultdict
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).parent))
from extract_coords import parse as parse_coords  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "grounding"
ED_ORDER = ["EB.1", "EB.4", "EB.5", "EB.7", "EB.9", "EB.10", "EB.11", "EB.12", "EB.15", "EB.16"]
ED_YEAR = {"EB.1": 1771, "EB.4": 1778, "EB.5": 1797, "EB.7": 1801, "EB.9": 1810,
           "EB.10": 1815, "EB.11": 1823, "EB.12": 1824, "EB.15": 1842, "EB.16": 1860}

# The place type is the head of the appositive after the headword:
# "RIGA, a large city of Livonia", "AILSA, an insulated rock off ...".
KINDS = {
    "settlement": r"town|towns|city|cities|village|villages|borough|hamlet|capital|metropolis|suburb|"
                  r"sea-port|seaport|seaport-town|sea-port-town|port|port-town|market-town|township|settlement|colony|fortress|fort|castle|"
                  r"emporium|burgh|municipality|station|factory|mart",
    "admin": r"county|shire|province|kingdom|parish|district|territory|empire|republic|duchy|"
             r"principality|bishopric|archbishopric|canton|state|region|country|department|"
             r"circle|palatinate|electorate|margraviate|landgraviate|lordship|barony|"
             r"presidency|division|government|viceroyalty|regency|commune|island-group",
    "river": r"river|rivers|rivulet|stream|brook|torrent",
    "island": r"island|islands|isle|isles|islet|archipelago|rock|key|cay",
    "water": r"lake|loch|lough|bay|gulf|sea|strait|straits|channel|frith|firth|sound|harbour|"
             r"haven|road|roads|creek|inlet|lagoon|canal|fiord|fjord",
    "relief": r"mountain|mountains|mount|hill|hills|ridge|range|chain|cape|promontory|headland|"
              r"point|peninsula|isthmus|valley|vale|forest|desert|plain|volcano|pass|glen|"
              r"neck|coast|shore|tract|waterfall|cataract|cascade|spring|springs|well|cave",
}
KIND_OF = {w: k for k, ws in KINDS.items() for w in ws.split("|")}
KIND_RE = re.compile(
    r"\b(?:a|an|the|one of the)\s+((?:[\w'-]+,?\s+){0,7}?)(" + "|".join(sorted(KIND_OF, key=len, reverse=True)) + r")\b",
    re.I)
MULTI_RE = re.compile(r"\bname of (?:two|three|four|five|several|many|various|sundry|divers)\b|\bseveral (?:towns|places|rivers)\b", re.I)
ANCIENT_RE = re.compile(r"\b(?:ancient|antient)\s+geography\b|\ban\s+(?:ancient|antient)\b", re.I)
PERSON_RE = re.compile(r"\b(?:was born|born at|born in|died|a celebrated|an eminent|a learned|a famous)\b", re.I)
GEOG_TERM_RE = re.compile(
    r"^[^.]{0,40}\b(?:in (?:geography|navigation|the sea[- ]language|natural history|physics|physiology|"
    r"chemistry|botany|zoology|mineralogy|mythology|heraldry|fortification|architecture|astronomy|"
    r"law|commerce|music|painting|theology|ecclesiastical history|antiquity|the arts?)|among the (?:moderns|ancients))\b", re.I)
STOP_CAPS = {"It", "The", "A", "An", "In", "Of", "On", "At", "This", "That", "Lat", "Long", "E", "W", "N", "S",
             "See", "Which", "Its", "He", "They", "There", "Here", "Pop", "Population", "From", "By", "Ancient",
             "Antient", "Geography", "Eng", "English", "Mr", "St", "Fig", "Plate"}
CAPS_RE = re.compile(r"\b([A-Z][a-zà-ÿ'’-]+(?:\s+(?:of|de|del|la|le|du|di|upon|on|in|the)?\s*[A-Z][a-zà-ÿ'’-]+){0,3})")


def norm(s):
    s = (s or "").upper().replace("Æ", "AE").replace("Œ", "OE").replace("ß", "SS")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


def km(a, b):
    p = radians
    x = sin(p(b[0] - a[0]) / 2) ** 2 + cos(p(a[0])) * cos(p(b[0])) * sin(p(b[1] - a[1]) / 2) ** 2
    return 2 * 6371 * asin(sqrt(min(1.0, x)))


def name_forms(headword, base, body_head):
    """Name keys a sense can be matched on: the headword, its 'X, or Y' and
    parenthetical alternatives, and Saint/St variants."""
    forms = set()
    hw = re.sub(r"\s+", " ", headword).strip()
    for part in re.split(r",\s*or\s+|\s+or\s+|[,;(]", hw):
        part = part.strip(" .)")
        if len(norm(part)) >= 2:
            forms.add(part)
    forms.add(hw)
    if base:
        forms.add(base)
    # alternative names printed straight after the headword: "LEGHORN, or LIVORNO,"
    m = re.match(r"\s*[,.]?\s*(?:\([^)]{0,60}\)\s*,?\s*)?or\s+([A-Z][A-Za-z' -]{2,30}?)[,.]", body_head)
    if m:
        forms.add(m.group(1).strip())
    # names the article itself gives: "now the MARITZA", "properly LIVORNO", "(Italian Livorno)",
    # "called by the natives Rihga"
    for m in ALT_NAME_RE.finditer(body_head):
        forms.add(m.group(1).strip())
    out = set()
    for f in forms:
        k = norm(f)
        if len(k) >= 3:
            out.add(k)
            if k.startswith("ST") and not k.startswith("STR"):
                out.add("SAINT" + k[2:])
                out.add("SAN" + k[2:])
                out.add("SANTA" + k[2:])
    return sorted(out)


ALT_NAME_RE = re.compile(
    r"\b(?:now(?: called| named)?|properly|at present|by the moderns|the modern|modern|vulgarly|otherwise|"
    r"also called|commonly called|called by the (?:natives|inhabitants|Turks|Arabs|Persians|Moors|Italians|"
    r"French|Germans|Spaniards|Portuguese|Dutch|Danes|Swedes|Russians)|Italian|French|German|Spanish|"
    r"Portuguese|Dutch|Danish|Swedish|Russian|Turkish|Arabic|Polish|Hungarian|Bohemian|Welsh|Gaelic)"
    r",?\s+(?:the\s+)?([A-Z][A-Za-zÀ-ÿ'’-]{2,}(?:[ -](?:de |di |la |el )?[A-Z][A-Za-zÀ-ÿ'’-]+){0,2})")


def first_sentence(text):
    # stop at the first full stop that is not an abbreviation (N. Lat., St., Mr.)
    for m in re.finditer(r"\.(\s|$)", text):
        before = text[max(0, m.start() - 4):m.start()]
        if re.search(r"\b(?:[NSEW]|St|Mr|Dr|Lat|Long|lat|long|viz|ch|lib|vol|no|cap|c)$", before):
            continue
        return text[:m.start()]
    return text[:300]


def analyse(headword, body):
    """Strip the headword, return (opening, kind, kind_word, flags, context)."""
    text = re.sub(r"\s+", " ", body or "").strip()
    hw = re.sub(r"\s+", " ", headword).strip()
    if text.upper().startswith(hw.upper()):
        text = text[len(hw):]
    opening = text[:400]
    sent = first_sentence(opening)
    head = sent[:220]
    kind = kind_word = None
    m = KIND_RE.search(head)
    if m and m.start() < 120:
        kind_word = m.group(2).lower()
        kind = KIND_OF.get(kind_word) or KIND_OF.get(kind_word.replace("-", ""))
    flags = []
    if MULTI_RE.search(head):
        flags.append("multi")
    if ANCIENT_RE.search(head):
        flags.append("ancient")
    if PERSON_RE.search(sent[:160]) or re.match(r"\s*,\s*[A-Z][a-z]+", text):
        flags.append("person_like")
    if GEOG_TERM_RE.search(head):
        flags.append("term")
    hw_words = {w.lower() for w in re.findall(r"[A-Za-z]+", hw)}
    context = []
    for c in CAPS_RE.findall(sent):
        c = c.strip()
        words = c.split()
        if words[0] in STOP_CAPS and len(words) == 1:
            continue
        if {w.lower() for w in words} <= hw_words:
            continue
        if c not in context:
            context.append(c)
    return opening, kind, kind_word, flags, context[:8]


def tokens(s):
    return {w for w in re.findall(r"[a-z]{3,}", s.lower())}


def jacc(a, b):
    return len(a & b) / max(1, len(a | b))


def main():
    OUT.mkdir(exist_ok=True)
    con = duckdb.connect(str(ROOT / "britannica.duckdb"), read_only=True)
    rows = con.execute("""
        select a.ref, a.eb, a.lineage_key, a.headword, a.base_headword, a.qualifier, a.type,
               a.char_count, a.volume_num, a.printed_page_start, t2.entity_type, t2.primary_domain, t.body
        from articles a join article_text t using (ref)
        left join tags t2 on t2.lineage_key = a.lineage_key
        where not a.is_cross_reference and a.lineage_key is not null""").fetchall()

    records = []
    sel = Counter()
    for (ref, eb, lk, hw, base, qual, typ, cc, vol, page, etype, dom, body) in rows:
        opening, kind, kind_word, flags, context = analyse(hw, body)
        coords = None
        if cc and 40 <= cc < 20000:
            hit = parse_coords(body)
            if hit:
                coords = [round(hit[1], 4), round(hit[2], 4)]
        is_place_tag = etype == "place"
        if not (kind or coords or is_place_tag):
            continue
        if "term" in flags and not coords:
            sel["skip_term"] += 1
            continue
        if kind is None and coords is None and ("person_like" in flags):
            sel["skip_person"] += 1
            continue
        sel["kept"] += 1
        records.append({
            "ref": ref, "eb": eb, "year": ED_YEAR.get(eb), "lineage_key": lk, "headword": hw,
            "base_headword": base, "qualifier": qual, "type": typ, "chars": cc, "vol": vol, "page": page,
            "tag_entity_type": etype, "tag_domain": dom, "kind": kind, "kind_word": kind_word,
            "flags": flags, "context": context, "coords": coords,
            "name_keys": name_forms(hw, base, opening[:200]),
            "opening": opening[:300],
        })

    # ---- sense clustering within a lineage ----
    by_lk = defaultdict(list)
    for r in records:
        by_lk[r["lineage_key"]].append(r)
    senses = []
    for lk, recs in by_lk.items():
        recs.sort(key=lambda r: (ED_ORDER.index(r["eb"]) if r["eb"] in ED_ORDER else 99, -(r["chars"] or 0)))
        clusters = []  # each: list of records
        for r in recs:
            rt = tokens(r["opening"][:200])
            best, best_s = None, 0.0
            for c in clusters:
                if any(m["eb"] == r["eb"] for m in c):
                    continue
                s = max(jacc(rt, tokens(m["opening"][:200])) for m in c)
                if norm(r["headword"]) in {norm(m["headword"]) for m in c}:
                    s += 0.1
                cc = [m["coords"] for m in c if m["coords"]]
                if r["coords"] and cc:
                    d = min(km(r["coords"], x) for x in cc)
                    s += 0.3 if d <= 60 else (-0.5 if d > 400 else 0)
                kinds = {m["kind"] for m in c if m["kind"]}
                if r["kind"] and kinds and r["kind"] not in kinds:
                    s -= 0.25
                if s > best_s:
                    best, best_s = c, s
            if best is not None and best_s >= 0.3:
                best.append(r)
            else:
                clusters.append([r])
        for i, c in enumerate(clusters):
            sid = f"{lk}#{i + 1}" if len(clusters) > 1 else lk
            for m in c:
                m["sense_id"] = sid
            pts = [m["coords"] for m in c if m["coords"]]
            coords = None
            if pts:
                coords = [round(statistics.median(p[0] for p in pts), 4), round(statistics.median(p[1] for p in pts), 4)]
            kinds = Counter(m["kind"] for m in c if m["kind"])
            ctx = Counter(x for m in c for x in m["context"])
            keys = sorted({k for m in c for k in m["name_keys"]})
            longest = max(c, key=lambda m: m["chars"] or 0)
            senses.append({
                "sense_id": sid, "lineage_key": lk,
                "display": max(Counter(m["headword"] for m in c).items(), key=lambda kv: kv[1])[0],
                "editions": [m["eb"] for m in c], "refs": [m["ref"] for m in c],
                "first_year": min(m["year"] or 9999 for m in c), "last_year": max(m["year"] or 0 for m in c),
                "kind": kinds.most_common(1)[0][0] if kinds else None,
                "kind_words": sorted({m["kind_word"] for m in c if m["kind_word"]}),
                "flags": sorted({f for m in c for f in m["flags"]}),
                "context": [x for x, _ in ctx.most_common(10)],
                "coords": coords, "n_coords": len(pts),
                "coord_spread_km": round(max((km(coords, p) for p in pts), default=0), 1) if pts else None,
                "name_keys": keys,
                "tag_entity_type": c[0]["tag_entity_type"],
                "max_chars": longest["chars"],
                "opening": longest["opening"][:300],
            })

    with open(OUT / "place_records.jsonl", "w") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT / "place_senses.jsonl", "w") as fh:
        for s in senses:
            fh.write(json.dumps(s, ensure_ascii=False) + "\n")
    print(dict(sel))
    print(f"{len(records)} records -> {len(senses)} senses across {len(by_lk)} lineages")
    print("senses with coords:", sum(1 for s in senses if s["coords"]),
          " kind:", Counter(s["kind"] for s in senses).most_common())


if __name__ == "__main__":
    main()
