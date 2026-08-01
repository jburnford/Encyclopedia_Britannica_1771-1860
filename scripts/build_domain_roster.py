#!/usr/bin/env python3
"""Multi-modal domain roster: which lineages belong to a theme, and WHY.

The recall layer for thematic reports (first target: religion 1771-1860).
A report's wrong claims get caught by the verification layers; its *missing*
articles get caught by nothing -- so the roster is built by four independent
modalities, each blind to the others, and every inclusion records its
evidence so precision passes can prune without re-searching:

  explicit   curated must-have headwords (the Finding 9 roster and its
             extensions)
  headword   regex match on lineage display names + name variants
  xref       lineages whose cross-references point AT a domain hub
             (RELIGION, THEOLOGY, ...) in any edition -- the period's own
             classification, since a "See THEOLOGY" is the editors telling
             us where the topic belongs
  body       lineages whose article bodies use >= N distinct domain terms
             (FTS store scan) -- catches topics whose headword is neutral
             but whose treatment is religious (e.g. national histories are
             excluded by the distinct-term threshold, EDUCATION is not)

Tiers: core = explicit/headword/xref (any); candidate = body-only.
Every roster row carries its lineage_health verdict -- DIRTY rows must be
read before being cited (see scripts/lineage_health.py).

Usage:
  python3 scripts/build_domain_roster.py analysis/domains/religion.json \
      [--db britannica.duckdb] [--out analysis/roster_religion.json]
"""
import argparse
import json
import os
import re
import sys

import duckdb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lineage_health import HealthChecker, norm_headword, EB_ORDER


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--db", default="britannica.duckdb")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    cfg = json.load(open(args.config))
    domain = cfg["domain"]
    out_path = args.out or f"analysis/roster_{domain}.json"

    con = duckdb.connect(args.db, read_only=True)
    hc = HealthChecker()

    # roster: key -> {"modalities": {...}}
    roster = {}

    def add(key, modality, evidence):
        if key is None or key not in hc.lineages:
            return
        roster.setdefault(key, {}).setdefault(modality, []).append(evidence)

    # ---------- modality: explicit ----------
    unresolved = []
    for name in cfg.get("explicit", []):
        key = hc.resolve(name)
        if key:
            add(key, "explicit", name)
        else:
            unresolved.append(name)
    if unresolved:
        print(f"explicit names with no lineage: {unresolved}", file=sys.stderr)

    # ---------- modality: headword regex ----------
    # patterns are word-initial stems; anchor them so HELL\b cannot match
    # inside SHELL and MONK cannot match MONKEY-from-mid-word
    pats = [re.compile(p if p.startswith(("\\b", "^")) else "\\b" + p)
            for p in cfg.get("headword_patterns", [])]
    for key, l in hc.lineages.items():
        names = [l.get("display") or ""] + (l.get("name_variants") or [])
        up = " | ".join(n.upper() for n in names)
        for p in pats:
            if p.search(up):
                add(key, "headword", p.pattern)
                break

    # ---------- modality: xref neighborhood ----------
    hub_keys = {}
    for h in cfg.get("xref_hubs", []):
        k = hc.resolve(h)
        if k:
            hub_keys[k] = h
    if hub_keys:
        ph = ",".join("?" * len(hub_keys))
        rows = con.execute(
            f"""SELECT src_lineage_key, target_key, count(*),
                       list(DISTINCT eb)
                FROM xrefs
                WHERE target_key IN ({ph}) AND src_lineage_key IS NOT NULL
                GROUP BY 1, 2""", list(hub_keys)).fetchall()
        for src, tgt, n, ebs in rows:
            add(src, "xref", {"hub": tgt, "n_refs": n, "editions": ebs})

    # ---------- modality: LLM tags (Nibi batch, if loaded) ----------
    have_tags = con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_name='tags'").fetchone()[0]
    tag_domains = cfg.get("tag_domains", [])
    if have_tags and tag_domains:
        ph = ",".join("?" * len(tag_domains))
        sec = " OR ".join("secondary LIKE ?" for _ in tag_domains)
        for key, dom in con.execute(
                f"""SELECT lineage_key, primary_domain FROM tags
                    WHERE primary_domain IN ({ph}) OR {sec}""",
                tag_domains + [f"%{d}%" for d in tag_domains]).fetchall():
            add(key, "tags", {"primary": dom})
        if cfg.get("tag_relevance_field"):
            for (key,) in con.execute(
                    "SELECT lineage_key FROM tags "
                    "WHERE religion_relevant").fetchall():
                add(key, "tags_relevant", True)

    # ---------- modality: body terms ----------
    min_terms = cfg.get("body_min_distinct_terms", 5)
    min_arts = cfg.get("body_min_articles", 2)
    term_hits = {}  # lineage_key -> {term: n_articles}
    for term in cfg.get("body_terms", []):
        rows = con.execute(
            """SELECT lineage_key, count(*) FROM article_text
               WHERE lineage_key IS NOT NULL AND body ILIKE ?
               GROUP BY 1""", [f"%{term}%"]).fetchall()
        for key, n in rows:
            term_hits.setdefault(key, {})[term] = n
        print(f"  body term '{term}': {len(rows)} lineages", file=sys.stderr)
    for key, hits in term_hits.items():
        n_articles = max(hits.values()) if hits else 0
        if len(hits) >= min_terms and n_articles >= min_arts:
            add(key, "body", {"distinct_terms": len(hits),
                              "terms": sorted(hits, key=hits.get,
                                              reverse=True)[:10]})

    # ---------- assemble ----------
    out = []
    for key, mods in roster.items():
        l = hc.lineages[key]
        health = hc.check(key)
        core = any(m in mods for m in ("explicit", "headword", "xref",
                                       "tags"))
        if core:
            tier = "core"
        elif "body" in mods:
            # body-only: treatise-scale articles match many terms by sheer
            # size (CHEMISTRY, FRANCE); keep them, but as mention_only unless
            # the term profile is overwhelming (DISSERTATION FIRST is real)
            dt = max(e["distinct_terms"] for e in mods["body"])
            big = (l.get("peak_chars") or 0) >= 100_000
            tier = "mention_only" if big and dt < 12 else "candidate"
        else:
            tier = "candidate"  # tags_relevant only
        out.append({
            "key": key,
            "display": l.get("display"),
            "tier": tier,
            "modalities": mods,
            "editions_present": l.get("editions_present"),
            "peak_chars": l.get("peak_chars"),
            "chars_by_edition": l.get("chars_by_edition"),
            "health": health["verdict"],
            "health_issues": [i["check"] for i in health["issues"]],
        })
    out.sort(key=lambda r: (-len(r["modalities"]), -(r["peak_chars"] or 0)))

    with open(out_path, "w") as f:
        json.dump({"domain": domain, "config": os.path.basename(args.config),
                   "n": len(out), "roster": out}, f, indent=1)

    # ---------- summary ----------
    from collections import Counter
    tiers = Counter(r["tier"] for r in out)
    health = Counter(r["health"] for r in out)
    mod_counts = Counter(m for r in out for m in r["modalities"])
    multi = sum(1 for r in out if len(r["modalities"]) >= 2)
    print(f"\nroster '{domain}': {len(out)} lineages -> {out_path}",
          file=sys.stderr)
    print(f"  tiers: {dict(tiers)}", file=sys.stderr)
    print(f"  by modality: {dict(mod_counts)}  (>=2 modalities: {multi})",
          file=sys.stderr)
    print(f"  health: {dict(health)}", file=sys.stderr)
    top = [r["display"] for r in out[:20]]
    print(f"  strongest: {', '.join(top)}", file=sys.stderr)


if __name__ == "__main__":
    main()
