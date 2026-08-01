#!/usr/bin/env python3
"""Build the analytical store: article_data/ + lineages.jsonl -> DuckDB.

This is the structured layer the historian tools and (later) the agent query
against. Deterministic, no LLM, rebuildable from source at any time.

Tables
  volumes         one row per scanned volume (from output/*/*/metadata.json)
  articles        one row per article record (211k), keyed by `ref`
  article_text    one row per article record: the full body text (~1.7 GB),
                  with a DuckDB FTS index (BM25 via fts_main_article_text)
  xrefs           one row per cross-reference mention, resolved to a lineage
  lineages        one row per topic lineage (41.8k)
  lineage_members one row per (lineage, article version)
  lineage_events  one row per NEW_IN / DROPPED_AFTER / ... event

`ref` ("<file>.jsonl:<lineno>") is the join key between articles and
lineage_members. The line number is **0-based** -- build_lineages.py writes it
with a bare `enumerate(fh)`. Getting this wrong does not error: every ref
still joins, but each one binds the *next* record, silently corrupting every
lineage-keyed result. Verify after any change to either script.

Usage: python3 scripts/build_store.py [--out britannica.duckdb]
"""
import argparse
import glob
import json
import os
import re
import sys
import unicodedata

import duckdb
import pandas as pd

# DuckDB's executemany is row-by-row and unusably slow at this scale (211k
# articles stalled >10 min). Bulk-load via a registered DataFrame instead.
COLS = {}


def bulk_insert(con, table, rows):
    if not rows:
        return
    df = pd.DataFrame(rows, columns=COLS[table])
    con.register("_stage", df)
    con.execute(f"INSERT INTO {table} SELECT * FROM _stage")
    con.unregister("_stage")


def norm_headword(s: str) -> str:
    """Identical to build_wiki.py's normalizer -- lineage keys must agree."""
    s = (s or "").upper()
    s = s.replace("Æ", "AE").replace("Œ", "OE").replace("ß", "SS")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


def load_volumes(outdir):
    """Volume-level metadata, incl. the real `date_issued` from the NLS METS."""
    rows = []
    for f in glob.glob(os.path.join(outdir, "*", "*", "metadata.json")):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        rows.append((
            d.get("identifier"), d.get("eb_code"), d.get("edition_num"),
            d.get("edition_label"), bool(d.get("is_supplement")),
            d.get("supplement_to"), d.get("volume_num"), d.get("alpha_range"),
            d.get("date_issued"), d.get("n_pages") or d.get("n_pages_mets"),
        ))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--articles", default="article_data")
    ap.add_argument("--lineages", default="lineages.jsonl")
    ap.add_argument("--output-dir", default="output",
                    help="OCR output tree, for per-volume metadata.json")
    ap.add_argument("--diffs", default="diffs.jsonl",
                    help="semantic-diff records from the Nibi batch (optional)")
    ap.add_argument("--tags", default="tags.jsonl",
                    help="domain/entity tags from the Nibi batch (optional)")
    ap.add_argument("--out", default="britannica.duckdb")
    ap.add_argument("--no-text", action="store_true",
                    help="skip the article_text table and FTS index "
                         "(metadata-only build, ~10s instead of minutes)")
    args = ap.parse_args()

    if os.path.exists(args.out):
        os.remove(args.out)
    con = duckdb.connect(args.out)

    con.execute("""
        CREATE TABLE volumes(
            identifier VARCHAR, eb VARCHAR, edition_num INTEGER,
            edition_label VARCHAR, is_supplement BOOLEAN,
            supplement_to VARCHAR, volume_num INTEGER, alpha_range VARCHAR,
            date_issued VARCHAR, n_pages INTEGER);
        CREATE TABLE articles(
            ref VARCHAR, eb VARCHAR, identifier VARCHAR, volume_num INTEGER,
            headword VARCHAR, base_headword VARCHAR, qualifier VARCHAR,
            type VARCHAR, detected_by VARCHAR, is_cross_reference BOOLEAN,
            printed_page_start INTEGER, printed_page_end INTEGER,
            image_page_start INTEGER, image_page_end INTEGER,
            char_count BIGINT, n_outline INTEGER, n_xrefs INTEGER,
            lineage_key VARCHAR);
        CREATE TABLE xrefs(
            src_ref VARCHAR, eb VARCHAR, src_lineage_key VARCHAR,
            target_raw VARCHAR, target_key VARCHAR, resolved BOOLEAN);
        CREATE TABLE lineages(
            key VARCHAR, display VARCHAR, n_records INTEGER,
            n_editions INTEGER, peak_chars BIGINT, editions_present VARCHAR,
            is_new BOOLEAN, is_dropped BOOLEAN);
        CREATE TABLE lineage_members(
            lineage_key VARCHAR, ref VARCHAR, eb VARCHAR, headword VARCHAR,
            type VARCHAR, is_redirect BOOLEAN, chars BIGINT,
            volume_num INTEGER, page INTEGER);
        CREATE TABLE lineage_events(
            lineage_key VARCHAR, event VARCHAR, eb VARCHAR);
        CREATE TABLE article_text(
            ref VARCHAR, eb VARCHAR, lineage_key VARCHAR, headword VARCHAR,
            body VARCHAR);
        CREATE TABLE diffs(
            id VARCHAR, lineage_key VARCHAR, display VARCHAR,
            from_eb VARCHAR, to_eb VARCHAR, from_ref VARCHAR, to_ref VARCHAR,
            jaccard DOUBLE, clipped BOOLEAN, verdict VARCHAR, summary VARCHAR,
            reframing VARCHAR, topic_shift VARCHAR,
            claims_added VARCHAR, claims_dropped VARCHAR,
            authorities_added VARCHAR, parse_error BOOLEAN);
    """)

    # column order must match the CREATE TABLE statements above
    COLS.update({
        "volumes": ["identifier", "eb", "edition_num", "edition_label",
                    "is_supplement", "supplement_to", "volume_num",
                    "alpha_range", "date_issued", "n_pages"],
        "articles": ["ref", "eb", "identifier", "volume_num", "headword",
                     "base_headword", "qualifier", "type", "detected_by",
                     "is_cross_reference", "printed_page_start",
                     "printed_page_end", "image_page_start", "image_page_end",
                     "char_count", "n_outline", "n_xrefs", "lineage_key"],
        "xrefs": ["src_ref", "eb", "src_lineage_key", "target_raw",
                  "target_key", "resolved"],
        "lineages": ["key", "display", "n_records", "n_editions", "peak_chars",
                     "editions_present", "is_new", "is_dropped"],
        "lineage_members": ["lineage_key", "ref", "eb", "headword", "type",
                            "is_redirect", "chars", "volume_num", "page"],
        "lineage_events": ["lineage_key", "event", "eb"],
        "article_text": ["ref", "eb", "lineage_key", "headword", "body"],
        "diffs": ["id", "lineage_key", "display", "from_eb", "to_eb",
                  "from_ref", "to_ref", "jaccard", "clipped", "verdict",
                  "summary", "reframing", "topic_shift", "claims_added",
                  "claims_dropped", "authorities_added", "parse_error"],
    })

    # ---------- volumes ----------
    vols = load_volumes(args.output_dir)
    bulk_insert(con, "volumes", vols)
    print(f"volumes: {len(vols)}", file=sys.stderr)

    # ---------- lineages ----------
    ref2key, valid_keys = {}, set()
    lin_rows, mem_rows, ev_rows = [], [], []
    for line in open(args.lineages):
        l = json.loads(line)
        key = l["key"]
        valid_keys.add(key)
        events = l.get("events") or []
        evset = {e["event"] for e in events}
        lin_rows.append((
            key, l.get("display"), l.get("n_records"),
            len(l.get("editions_present") or []), l.get("peak_chars"),
            ",".join(l.get("editions_present") or []),
            "NEW_IN" in evset, "DROPPED_AFTER" in evset))
        for e in events:
            ev_rows.append((key, e.get("event"), e.get("eb")))
        for m in l.get("members") or []:
            ref = m.get("ref")
            if ref:
                ref2key[ref] = key
            mem_rows.append((
                key, ref, m.get("eb"), m.get("headword"), m.get("type"),
                bool(m.get("is_redirect")), m.get("chars"), m.get("vol"),
                m.get("page")))
        # name variants let a cross-ref spelled differently still resolve
        for v in l.get("name_variants") or []:
            nk = norm_headword(v)
            if nk and nk not in valid_keys:
                ALIAS.setdefault(nk, key)

    bulk_insert(con, "lineages", lin_rows)
    bulk_insert(con, "lineage_members", mem_rows)
    bulk_insert(con, "lineage_events", ev_rows)
    print(f"lineages: {len(lin_rows)}  members: {len(mem_rows)}  "
          f"events: {len(ev_rows)}  aliases: {len(ALIAS)}", file=sys.stderr)

    # ---------- articles + xrefs (+ body text) ----------
    art_rows, xr_rows, txt_rows = [], [], []
    n_files = n_txt = 0
    for f in sorted(glob.glob(os.path.join(args.articles, "*.jsonl"))):
        base = os.path.basename(f)
        n_files += 1
        with open(f) as fh:
            # build_lineages.py writes refs with enumerate(fh) -- 0-BASED.
            # Using 1-based here silently binds each key to the next record.
            for i, line in enumerate(fh):
                d = json.loads(line)
                ref = f"{base}:{i}"
                key = ref2key.get(ref)
                xs = d.get("cross_refs") or []
                if not args.no_text:
                    txt_rows.append((ref, d.get("eb_code"), key,
                                     d.get("headword"),
                                     d.get("body_text") or ""))
                art_rows.append((
                    ref, d.get("eb_code"), d.get("identifier"),
                    d.get("volume_num"), d.get("headword"),
                    d.get("base_headword"), d.get("qualifier"), d.get("type"),
                    d.get("detected_by"), bool(d.get("is_cross_reference")),
                    d.get("printed_page_start"), d.get("printed_page_end"),
                    d.get("image_page_start"), d.get("image_page_end"),
                    d.get("char_count"), len(d.get("outline") or []), len(xs),
                    key))
                for t in xs:
                    tk = norm_headword(t)
                    tk = tk if tk in valid_keys else ALIAS.get(tk)
                    xr_rows.append((ref, d.get("eb_code"), key, t,
                                    tk, tk is not None))
        # flush text per file so ~1.7 GB of bodies never accumulates in RAM
        if txt_rows:
            n_txt += len(txt_rows)
            bulk_insert(con, "article_text", txt_rows)
            txt_rows = []
        if n_files % 40 == 0:
            print(f"  ...{n_files} files", file=sys.stderr)

    bulk_insert(con, "articles", art_rows)
    bulk_insert(con, "xrefs", xr_rows)
    print(f"articles: {len(art_rows)}  xrefs: {len(xr_rows)}  "
          f"bodies: {n_txt}", file=sys.stderr)

    if not args.no_text:
        print("building FTS index (this is the slow part)...", file=sys.stderr)
        con.execute("INSTALL fts; LOAD fts;")
        con.execute("PRAGMA create_fts_index("
                    "'article_text', 'ref', 'body', 'headword', "
                    "stemmer='porter', overwrite=1)")

    # ---------- semantic diffs (optional; produced on Nibi) ----------
    if args.diffs and os.path.exists(args.diffs):
        drows = []
        for line in open(args.diffs):
            d = json.loads(line)
            # list fields are stored as JSON text: DuckDB LIST columns would
            # force a schema on model output that is not always well-formed
            drows.append((
                d.get("id"), d.get("lineage_key"), d.get("display"),
                d.get("from_eb"), d.get("to_eb"), d.get("from_ref"),
                d.get("to_ref"), d.get("jaccard"), bool(d.get("clipped")),
                d.get("verdict"), d.get("summary"), d.get("reframing"),
                d.get("topic_shift"),
                json.dumps(d.get("claims_added") or []),
                json.dumps(d.get("claims_dropped") or []),
                json.dumps(d.get("authorities_added") or []),
                bool(d.get("parse_error"))))
        bulk_insert(con, "diffs", drows)
        print(f"diffs: {len(drows)}", file=sys.stderr)

    # ---------- domain/entity tags (optional; produced on Nibi) ----------
    if args.tags and os.path.exists(args.tags):
        trows = []
        for line in open(args.tags):
            d = json.loads(line)
            trows.append((
                d.get("id"), d.get("display"), d.get("primary"),
                d.get("primary_raw"), json.dumps(d.get("secondary") or []),
                d.get("entity_type"), bool(d.get("religion_relevant"))))
        con.execute("""CREATE TABLE tags(
            lineage_key VARCHAR, display VARCHAR, primary_domain VARCHAR,
            primary_raw VARCHAR, secondary VARCHAR, entity_type VARCHAR,
            religion_relevant BOOLEAN)""")
        COLS["tags"] = ["lineage_key", "display", "primary_domain",
                        "primary_raw", "secondary", "entity_type",
                        "religion_relevant"]
        bulk_insert(con, "tags", trows)
        print(f"tags: {len(trows)}", file=sys.stderr)

    con.execute("""
        CREATE INDEX idx_art_eb   ON articles(eb);
        CREATE INDEX idx_art_lin  ON articles(lineage_key);
        CREATE INDEX idx_mem_lin  ON lineage_members(lineage_key);
        CREATE INDEX idx_xref_src ON xrefs(src_lineage_key);
        CREATE INDEX idx_xref_tgt ON xrefs(target_key);
        CREATE INDEX idx_diff_lin ON diffs(lineage_key);
    """)

    # ---------- integrity report ----------
    q = lambda s: con.execute(s).fetchone()[0]
    print("\n-- integrity --", file=sys.stderr)
    print("articles with no lineage: %d" %
          q("SELECT count(*) FROM articles WHERE lineage_key IS NULL"),
          file=sys.stderr)
    print("xrefs resolved: %d / %d" % (
        q("SELECT count(*) FROM xrefs WHERE resolved"),
        q("SELECT count(*) FROM xrefs")), file=sys.stderr)
    # the off-by-one guard: a ref-joined article and lineage member must
    # agree on headword; ~100% mismatch means the ref indexing shifted
    mism = q("""SELECT count(*) FROM articles a
                JOIN lineage_members m USING (ref)
                WHERE a.headword IS DISTINCT FROM m.headword""")
    print(f"ref-join headword mismatches: {mism}", file=sys.stderr)
    if mism > 100:
        con.close()
        sys.exit(f"FATAL: {mism} headword mismatches on the ref join -- "
                 "ref indexing has shifted (see module docstring)")
    con.close()
    print(f"\nwrote {args.out}", file=sys.stderr)


ALIAS = {}

if __name__ == "__main__":
    main()
