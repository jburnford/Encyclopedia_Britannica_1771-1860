# Swallowed-Article Recovery — Session Handoff

**Date:** 2026-06-17 · **Repo:** `/home/jic823/encyclopedia2-26` (branch `master`, pushed through `27b268c`)

## Goal
Use the older **OLMoCR** corpus as a cross-reference to find articles the current **Chandra 2**
parser *swallowed* (missed the headword → welded the article onto the previous record), recover them
carefully (no new errors), and **learn the failure patterns to find/prevent more**.

## The two corpora
| | Path | Form | Notes |
|---|---|---|---|
| **Chandra 2** (current, the one we fix) | `/home/jic823/encyclopedia2-26/article_data/EB.*.jsonl` | `base_headword`, `body_text`, `char_count`, `provenance` | 10 editions, ~214,923 records. Already cleaned (Stage A+B). |
| **OLMoCR** (old reference) | `/home/jic823/1815EncyclopediaBritannicaNLS/data/export/eb_*.jsonl` | `title` (=headword), `text` (=body), `word_count`, `type` | 8 editions. Published site: same repo `docs/`. Same source scans, different OCR; **incomplete** (the reason for the Chandra restart). |

**Edition mapping (OLMoCR year ↔ Chandra eb_code):** 1771→EB.1 · 1778→EB.4 · 1797→EB.5 · 1810→EB.9 ·
1815→EB.10 · 1823→EB.11 · 1842→EB.15 · 1860→EB.16. **Supplements EB.7 (1801) and EB.12 (1824) are
SEPARATE in Chandra but FOLDED into OLMoCR's main editions** → always search **corpus-wide**, never
year-matched. (Proven by DRY-ROT: it's in Chandra EB.12 but OLMoCR's 1823.)

## What's done this session
1. **Corpus comparison.** Chandra 2 has +5M words (127.3M vs 122.3M) and more distinct headwords in
   every edition. The "+41,247 articles" headline is **mostly finer sub-sense segmentation** (Chandra
   splits ABACUS into 6 records; OLMoCR keeps 1), not pure extra coverage. 18,244 OLMoCR-only headwords,
   but ~80% are OCR-spelling variants of articles that ARE in Chandra.
2. **Swallowed-article detector** → `scripts/find_swallowed_via_olmocr.py` → **`swallowed_candidates.json`
   (272 high-confidence swallows).** Method (all three required): OLMoCR substantial article (≥150 words)
   + Chandra has **no** record for that norm headword anywhere (`maxcc < 300`) + the OLMoCR opening text
   is found **verbatim welded mid-body** (offset ≥ 60) in a large Chandra record (cc 3,000–120,000).
   The verbatim text match is the error-guard AND gives the exact split boundary.
3. **Validated examples:** DRY-ROT → swallowed in `DRYANDER` (EB.12) @8656; MOLLUSCA → `MOLL`;
   WAR → `WAPENTAKE`; RIVERS → `RIVAL`.
4. **Failure-mode analysis of the 272** (the "learn to find more" insight — see table below).
5. **Recovery triage:** 202 cleanly-contained (safe split-at-offset) · 52 spanning (bulk continues
   beyond host) · 14 name/biography inverted headwords · 4 garbled.

## Failure modes (why the parser swallowed them)
| Mode | Count | Example | Fix idea |
|---|---:|---|---|
| **ALL-CAPS headword, NOT paragraph-initial** | 74 | `…Ben Johnson. DREAMS, are…` | detect_headword only fires paragraph-initial; add mid-block `. WORD,` / `. WORD (` detection |
| **Title-case headword** | 51 | `…to his memory. War, in…`; Ropes, Loyola, Joinery | detector only catches caps/bold; needs cross-edition-gated title-case detection |
| **Caps + lowercase connective** | 37 | `PARSON and VICAR`, `HENRY of Huntingdon`, `CRIME and PUNISHMENT` | extend headword regex to `WORD (and|or|of) WORD` |
| **Banner / section-title (or deeper match)** | ~104 | `MOLLUSCA` → body opens `"Introduction."` | treatise-banner headwords not detected |

**#1 lesson:** the parser assumes headwords are paragraph-initial, but the biggest class (74+) is a
clean ALL-CAPS headword sitting **mid-block after a sentence period**. A `. HEADWORD,` scan (gated on a
cross-edition headword match) is precise and finds these — this is exactly the verification the old
`absorbed_detect` lacked (it flagged oversized records without checking the headword text is welded,
hence its 99.6% false-positive rate in the earlier B4 pass).

## Critical gotchas
- **Decision/candidate files are STALE** (`headword_*.jsonl` reproduces only 420/1368 applied
  corrections; `absorbed_splits.jsonl` drifts). **Work from record `provenance`, not pipeline replay.**
- **Many big swallows have only their OPENING welded; the bulk spans beyond the host** (RIVAL is 3,382
  chars but OLMoCR RIVERS is 57K words). **Do NOT naively "split host in two" for the 52 spanning ones**
  — that creates fragments/mega-records (the `ENGRAILED` mistake from the abandoned B4 pass). Use the
  OLMoCR `word_count`×~6 to bound the split, or reconstruct from OLMoCR text.
- **Verify every candidate by text match before editing.** The EB.11 `DRY-ROT, …See SUPPLEMENT.` stub
  was *correct* — the real miss was in EB.12. Naive headword-absence flagging is wrong.
- Model recovery edits on `scripts/revert_bad_repairs.py` (the WIND fix): split at offset, emit a
  `detected_by="absorption-split"` record with `provenance`, idempotent, reusing `seg_html`/
  `is_cross_reference`/`extract_cross_refs` from `scripts/apply_absorbed_splits.py`.

## Next steps (priority order)
1. **Build the OLMoCR-free pattern detector** (biggest "find more" payoff): scan large Chandra records
   for mid-body `. HEADWORD,` (ALL-CAPS / caps+connective / title-case) where HEADWORD is present in ≥3
   other Chandra editions but absent in this one. Finds swallows across all 10 editions incl. ones
   OLMoCR also missed. This is the enhanced `absorbed_detect` with the precision filter it lacked.
2. **Recover the 202 cleanly-contained swallows** from `swallowed_candidates.json`: `host[:offset]` keeps
   the host; recovered article = `host[offset : offset + ~olm_chars]` (bound by OLMoCR length to avoid
   over-grabbing); verify the tail/boundary; provenance; idempotent. Start with a dry-run + spot-check.
3. **Fix `detect_headword`** in `scripts/parse_articles.py` (mid-block caps + caps-connective) to prevent
   future swallows — requires a re-parse of affected editions (re-apply repairs from provenance after).
4. **Decide strategy for the 52 spanning** articles (OLMoCR-text reconstruction vs Chandra fragment
   stitch — a source-mixing decision the user must make).

## Files
- **Keep / committed:** `scripts/find_swallowed_via_olmocr.py`, `swallowed_candidates.json`, this file.
- **Cleanup scripts (committed earlier):** `scripts/revert_headword_corrections.py`,
  `scripts/revert_bad_repairs.py`, `scripts/postpass_fields.py`, `scripts/reapply_headword_from_archive.py`.
- **Scratch / ignore (untracked):** `absorbed_candidates_new.jsonl`, `scripts/split_suppl_welds.py`
  (abandoned B4 approach — do not reuse).

## Resume commands
```bash
cd /home/jic823/encyclopedia2-26
python3 scripts/find_swallowed_via_olmocr.py        # regenerate swallowed_candidates.json (272)
python3 -c "import json; c=json.load(open('swallowed_candidates.json')); print(len(c)); print(c[0])"
```
Prior cleanup context: `STATUS.md` (Stage A/B sections) and memory `britannica-parse-cleanup.md`.
