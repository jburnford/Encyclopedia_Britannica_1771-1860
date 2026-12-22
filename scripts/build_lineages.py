#!/usr/bin/env python3
"""Build the cross-edition article-lineage table (v1, deterministic).

A lineage = one topic tracked across the 10 edition-units by normalized base
headword, with redirect resolution connecting name variants. This is the
keystone artifact for the wiki layer (lineage pages, diff pages) and doubles as
cross-edition QA: a headword present in most editions but missing in one is a
likely parse defect.

v1 scope (deliberately): exact normalized-headword join + redirect edges +
presence/absence events + ambiguity flags. Fuzzy matching, QID joins, and
split/merge inference are v2 — they need this table to exist first.

Output: lineages.jsonl (one line per lineage) + a stats report on stdout.

Run: python3 scripts/build_lineages.py [--article-dir article_data] [--out lineages.jsonl]
"""
import argparse
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

# chronological order of the edition-units (NLS eb_code -> ordinal position).
# Supplements sit between the editions they update.
EDITION_ORDER = ["EB.1", "EB.4", "EB.5", "EB.7", "EB.9", "EB.10", "EB.11",
                 "EB.12", "EB.15", "EB.16"]
EDITION_LABEL = {
    "EB.1": "1st (1771)", "EB.4": "2nd (1778-83)", "EB.5": "3rd (1797)",
    "EB.7": "Suppl. 3rd (1801)", "EB.9": "4th (1810)", "EB.10": "5th (1815)",
    "EB.11": "6th (1823)", "EB.12": "Suppl. 4-6th (1824)",
    "EB.15": "7th (1842)", "EB.16": "8th (1853-60)",
}
# the 8 main editions (supplements are updates, not full A-Z runs: absence
# from a supplement is not a DROP signal)
MAIN_EDITIONS = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]
ORD = {eb: i for i, eb in enumerate(EDITION_ORDER)}
# editions after the 8th, added only with --later (absent data would otherwise
# read as every topic being dropped)
LATER_LABEL = {"ED11": "11th (1910-11)"}


def norm_headword(s: str) -> str:
    """Alignment key: uppercase, ligatures expanded, accents stripped, spacing
    and punctuation collapsed. Hyphens/spaces removed so 'GUINEA-PIG' and
    'GUINEA PIG' align; the display form is preserved on the member record."""
    s = (s or "").upper()
    s = s.replace("Æ", "AE").replace("Œ", "OE").replace("ß", "SS")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^A-Z]", "", s)
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--article-dir", default="article_data")
    ap.add_argument("--out", default="lineages.jsonl")
    ap.add_argument("--variant-merges", default=None,
                    help="JSON list from variant_merge_detect.py; folds OCR "
                         "variant lineages into their canonical key")
    ap.add_argument("--later", default="", help="comma list of later editions, e.g. ED11")
    ap.add_argument("--later-dir", default=None, help="article dir for --later editions")
    args = ap.parse_args()
    for eb in filter(None, args.later.split(",")):
        EDITION_ORDER.append(eb)
        MAIN_EDITIONS.append(eb)
        EDITION_LABEL[eb] = LATER_LABEL[eb]
        ORD[eb] = len(ORD)

    members = defaultdict(list)       # norm key -> member dicts
    redirects = defaultdict(list)     # norm source -> [(eb, norm target, display source)]
    n_records = 0

    paths = sorted(Path(args.article_dir).glob("*.jsonl"))
    if args.later_dir:
        paths += sorted(Path(args.later_dir).glob("*.jsonl"))
    for path in paths:
        with path.open() as fh:
            for lineno, line in enumerate(fh):
                r = json.loads(line)
                n_records += 1
                key = norm_headword(r["base_headword"])
                if not key or len(key) < 2:
                    continue
                member = {
                    "eb": r["eb_code"],
                    "headword": r["headword"],
                    "type": r["type"],
                    "is_redirect": bool(r["is_cross_reference"]),
                    "chars": r["char_count"],
                    "vol": r["volume_num"],
                    "page": r["printed_page_start"],
                    "ref": f"{path.name}:{lineno}",
                }
                if r["is_cross_reference"]:
                    # redirect: connect this name to its target(s)
                    for tgt in (r.get("cross_refs") or [])[:1]:
                        tkey = norm_headword(tgt)
                        if tkey and tkey != key:
                            redirects[key].append(
                                {"eb": r["eb_code"], "target": tkey,
                                 "display": r["headword"]})
                members[key].append(member)

    # --- OCR-variant merging (step 4 of the alignment cascade). The redirect
    # rule below only catches variants the encyclopaedia itself flagged with a
    # "See X". An OCR misread of a substantive headword (BURNTISLAND ->
    # BURNISLAND in the 7th ed.) is flagged by nobody and becomes a spurious
    # single-edition lineage, leaving a false gap in the real one. Candidates
    # come from scripts/variant_merge_detect.py, which gates on string
    # similarity AND edition-disjointness AND body-text agreement.
    merged_away = {}
    if args.variant_merges and Path(args.variant_merges).exists():
        for c in json.loads(Path(args.variant_merges).read_text()):
            keep, drop = c["keep_key"], c["drop_key"]
            if keep in members and drop in members and keep != drop:
                merged_away[drop] = keep
        # resolve chains (A<-B, B<-C) so every member lands on a final key
        for drop in list(merged_away):
            seen_chain = {drop}
            k = merged_away[drop]
            while k in merged_away and k not in seen_chain:
                seen_chain.add(k)
                k = merged_away[k]
            merged_away[drop] = k
        for drop, keep in merged_away.items():
            for m in members[drop]:
                members[keep].append({**m, "ocr_variant": True})
        variant_names = defaultdict(set)
        for drop, keep in merged_away.items():
            for m in members[drop]:
                variant_names[keep].add(m["headword"])
        print(f"OCR-variant lineages merged away: {len(merged_away)}")
    else:
        variant_names = defaultdict(set)

    # --- variant linking: a name that is ONLY ever a redirect (never a
    # substantive article) is a variant of its target, not a lineage of its
    # own. Fold its members into the target lineage as name_variants.
    only_redirect = set()
    for key, ms in members.items():
        if all(m["is_redirect"] for m in ms) and key in redirects:
            tgts = {e["target"] for e in redirects[key]}
            if len(tgts) == 1:
                tgt = next(iter(tgts))
                if tgt in members and any(not m["is_redirect"] for m in members[tgt]):
                    only_redirect.add(key)

    lineages = []
    for key, ms in sorted(members.items()):
        if key in only_redirect or key in merged_away:
            continue
        variant_of = None
        # attach pure-redirect variant names pointing here, plus any OCR
        # variant headwords folded in above
        variants = sorted({e["display"] for src in only_redirect
                           for e in redirects[src] if e["target"] == key
                           for e2 in [e]} | variant_names.get(key, set())
                          ) if redirects else sorted(variant_names.get(key, set()))
        # per-edition presence
        by_ed = defaultdict(list)
        for m in ms:
            by_ed[m["eb"]].append(m)
        # fold pure-redirect variants' members in (as redirect members)
        for src in only_redirect:
            if any(e["target"] == key for e in redirects[src]):
                for m in members[src]:
                    by_ed[m["eb"]].append({**m, "variant": True})

        present_main = [eb for eb in MAIN_EDITIONS if any(
            not m["is_redirect"] for m in by_ed.get(eb, []))]
        redirect_main = [eb for eb in MAIN_EDITIONS
                         if by_ed.get(eb) and eb not in present_main]
        if not present_main and not redirect_main:
            continue

        events = []
        first = present_main[0] if present_main else None
        if first and first != "EB.1":
            events.append({"event": "NEW_IN", "eb": first})
        # gaps and drops over the main-edition sequence
        seq = [eb for eb in MAIN_EDITIONS]
        if present_main:
            fi, li = seq.index(present_main[0]), seq.index(present_main[-1])
            for eb in seq[fi:li + 1]:
                if eb not in present_main:
                    if any(m["is_redirect"] for m in by_ed.get(eb, [])):
                        events.append({"event": "REDIRECT_IN", "eb": eb,
                                       "target": (redirects.get(key) or [{}])[0].get("target")})
                    else:
                        events.append({"event": "GAP_IN", "eb": eb})
            if li < len(seq) - 1:
                nxt = seq[li + 1]
                if any(m["is_redirect"] for m in by_ed.get(nxt, [])):
                    tgt = next((e["target"] for e in redirects.get(key, [])
                                if e["eb"] == nxt), None)
                    events.append({"event": "BECOMES_REDIRECT", "eb": nxt,
                                   "target": tgt})
                else:
                    events.append({"event": "DROPPED_AFTER", "eb": present_main[-1]})

        # ambiguity: multiple substantive records in one edition = same-name
        # coexistence (NEWTON the philosopher + NEWTON the town)
        ambiguous_eds = [eb for eb, mlist in by_ed.items()
                         if sum(1 for m in mlist if not m["is_redirect"]) > 1]

        display = max((m for m in ms if not m["is_redirect"]),
                      key=lambda m: m["chars"],
                      default=ms[0])["headword"]
        # strip qualifier tails for display ("NEWTON (Sir Isaac)" stays; raw ok)
        lineages.append({
            "key": key,
            "display": display,
            "editions_present": present_main,
            "editions_redirect": redirect_main,
            "supplements": [eb for eb in ("EB.7", "EB.12") if by_ed.get(eb)],
            "n_records": len(ms),
            "ambiguous_in": sorted(ambiguous_eds, key=lambda e: ORD[e]),
            "events": events,
            "peak_chars": max(m["chars"] for m in ms),
            "chars_by_edition": {eb: max(m["chars"] for m in by_ed[eb])
                                 for eb in EDITION_ORDER if by_ed.get(eb)},
            "members": sorted(
                (m for mlist in by_ed.values() for m in mlist),
                key=lambda m: (ORD[m["eb"]], -m["chars"])),
            "name_variants": variants,
        })

    with open(args.out, "w") as out:
        for ln in lineages:
            out.write(json.dumps(ln, ensure_ascii=False) + "\n")

    # ---- report
    full = [l for l in lineages if len(l["editions_present"]) == len(MAIN_EDITIONS)]
    print(f"records scanned:        {n_records}")
    print(f"lineages:               {len(lineages)}")
    print(f"pure-variant names folded: {len(only_redirect)}")
    print(f"present in all {len(MAIN_EDITIONS)} main editions: {len(full)}")
    for k in (1, 2, 3):
        n = sum(1 for l in lineages if len(l['editions_present']) == k)
        print(f"present in exactly {k}:   {n}")
    ev = defaultdict(int)
    for l in lineages:
        for e in l["events"]:
            ev[e["event"]] += 1
    print("events:", dict(ev))
    amb = sum(1 for l in lineages if l["ambiguous_in"])
    print(f"lineages with same-name coexistence: {amb}")
    # per-edition births
    births = defaultdict(int)
    for l in lineages:
        for e in l["events"]:
            if e["event"] == "NEW_IN":
                births[e["eb"]] += 1
    print("NEW_IN by edition:", {eb: births[eb] for eb in MAIN_EDITIONS if births.get(eb)})


if __name__ == "__main__":
    main()
