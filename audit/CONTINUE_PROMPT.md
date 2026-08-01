# Continue the Britannica parse-quality AUDIT loop

Paste everything below into a fresh session to resume.

---

You are running an OBSERVATIONAL parse-quality audit of the 10-edition
Encyclopedia Britannica corpus at `/home/jic823/encyclopedia2-26` (branch master).
GOAL: estimate the SCALE and KINDS of remaining parse errors by auditing random
samples. This is OBSERVATIONAL ONLY — build a list of errors; DO NOT fix anything,
DO NOT edit `article_data/`, DO NOT run any repair/split script, DO NOT commit.
The ONLY files you write are under `audit/`.

## State so far (resume from here)
- 6 batches done: **600 / 215,028 records audited (0.28%)**, 557 clean, **43 flagged**.
- Running error rate: **~7.2% ± 1.1%**. Per-batch flagged counts: 5, 5, 8, 14, 5, 6.
- Output files already exist and must be APPENDED to (not overwritten):
  - `audit/audit_findings.jsonl` — one line per flagged article (43 lines).
  - `audit/audit_progress.json` — cumulative counters.
  - `audit/AUDIT_SCALE.md` — dated per-batch narrative + cumulative tables.
  - `audit/audit_seen.txt` — coverage ledger (sampler manages it; don't touch).
- Read `audit/AUDIT_SCALE.md` first to reload the full picture, then continue.

## One iteration
1. `cd /home/jic823/encyclopedia2-26 && python3 scripts/audit_sample.py --n 100`
   (writes `audit/audit_batch.jsonl`, 100 audit cards, sampling WITHOUT replacement).
   If it prints "pool EXHAUSTED", report final totals instead of drawing.
2. Read `audit/audit_batch.jsonl` in 20-line chunks (each line is large; the whole
   file is ~70k tokens, so use offset/limit — 20 lines per Read is reliable).
   Judge each card's START boundary, END boundary, INTERNAL mid-body, HEADWORD
   sanity, SIZE, and is_xref correctness, using prev/next neighbours.
3. Append one JSONL line per flagged article to `audit/audit_findings.jsonl`:
   `{"eb","file","line","headword","category","severity"(high|med|low),
     "boundary"(start|end|internal|n/a),"evidence"(<=200c quoting the problem)}`.
   Do NOT log clean cards; only count them.
4. Update `audit/audit_progress.json` cumulative counters (iterations, audited,
   clean, flagged, by_category{}, by_severity{}, by_edition{}).
5. Append a dated block to `audit/AUDIT_SCALE.md`: this batch's clean/flagged,
   cumulative totals, error rate (flagged/audited ± sqrt), category table, 1-2
   fresh examples, and any new pattern.
6. Print a 4-6 line summary, then STOP and wait for "next batch" / "continue".

## Categories (use these exact names)
SWALLOWED_HEADWORD, OVER_SPLIT, WRONG_BOUNDARY_START, HEADWORD_MISMATCH,
SPACELESS_HEADWORD, OCR_GARBAGE_HEADWORD, STUB_OR_FRAGMENT, MEGA_RECORD,
CROSSREF_MISCLASS, OTHER.

## Judgment calls established over batches 1-6 — KEEP CONSISTENT
Be CONSERVATIVE: flag only with clear evidence from the card. Count clean cards
(the denominator is the point).

CLEAN (do NOT flag) — these are legitimate parser conventions or normal EB form:
- **Repeated-headword clusters** that are real sense-splits or person-numbering:
  3x ARISTIDES, LISLE, ALPHONSO I/II/III, two PTOLEMAIS, "X in physics / X in law"
  multi-sense runs. Each begins with its own headword → clean.
- **Systematic taxonomy series**: GENUS DARNIS / GENUS XII ECHINOPSIS, ORDER I/II,
  CLASS VI, DISDIAPASON-x, CIRCLE-of-x — systematic table rows, each has a real
  taxon/term + description.
- **First-token base_headword**: headword "LE" for raw "LE ROY LE VEUT", "SAL" for
  "SAL SI PUEDES", "QUID" for "QUID PRO QUO". Parser convention picking a real
  first word → clean. (CONTRAST: a bare numeral/section-marker as headword IS a
  defect — see VII/ART/COR below.)
- **Complete short definitions** even if <60 chars and ending in "See X":
  "HART, a stag in its sixth year. See MAMMALIA." / "SARCOMA, in surgery, denotes
  any fleshy excretion." — complete → clean. STUB_OR_FRAGMENT is only for genuinely
  truncated/heading-only fragments.
- **Genus/species pointers with a classificatory gloss + is_xref=false**:
  "JUNCUS, the RUSH, a genus of plants... See BOTANY Index." / "VIVERRA, the
  WEASEL; a genus..." → clean (the gloss is a real definition).
- **Running-head noise mid-body** ("...he expressed Bellatrix expressed himself",
  "GodmanchesterGog.", long-s OCR, "RigaRights.") → cosmetic, clean.
- **Minor single-letter headword OCR** that stays recognizable (DEWISE=devise,
  CAMBIC=cambric, EMPIUS, APONEUROISIS=aponeurosis) → left clean. (Borderline; only
  flag OCR_GARBAGE_HEADWORD when the head reads as a clear non-word garble, e.g.
  PIRESAGE=presage, or is a numeral/section marker.) NOTE: this line is the least
  consistent call — headword OCR garble is probably UNDER-counted.
- **Self-referential cross-refs** ("ERA. See ERA.", "COPPEL. See COPPEL.") → left
  clean (xref class is correct; broken target is a source/OCR issue). Note them.

FLAG these:
- **SWALLOWED_HEADWORD** (the #1 defect, ~44% of flags): a record welds the start
  of a NEW article onto the end/middle. Signature is a sentence-ending period
  followed by a CAPWORD headword: "...See BOTANY Index. PISTOIA is a city...",
  "...&c. AZOPH or Asow, a city...", "MASTER Wort. See ...Index.MASTICATION, the
  action of chewing...". Also topic-drift mega-records where head topic != tail
  topic (JEWEL BLOCKS=134KB ending in JEWS; MILK=20KB ending in John MILL's NT;
  LITHGOW ending in lithography; LOGIC treatise ending in LOGOGRAPHY). Severity
  med normally; high for huge multi-article swallows; low for a bare trailing
  next-headword TOKEN leak ("...at Belgrade. SAVILE:" / "...LAW INDEX. COMMODATE,").
- **CROSSREF_MISCLASS** (~33% of flags, BOTH directions, low severity, regex-fixable):
  (a) is_xref=FALSE on a pure "See X" pointer — happens when a qualifier sits
  between head and See ("RUBBER, INDIA. See CAOUTCHOUC."; "BALM, or BALSAM. See
  BALSAM."; "BASIS, or base, in geometry. See BASE."); (b) is_xref=TRUE on a full
  article that merely OPENS with "See X" then continues at length (WHEEL-CARRIAGES
  7KB, PERSIMON 2KB).
- **OCR_GARBAGE_HEADWORD**: clear non-word garble (PIRESAGE), OR headword = a bare
  numeral / section marker from a tabulated treatise or king-list ("VII" for
  Ptolemy VII; "ART" for Art.11/12 naval treatise; "COR" for conic-section
  corollaries). These cluster in EB.16 science/appendix volumes.
- **OTHER**: bibliography/citation lines parsed as articles ("CHRISTIAN BRITTINGER.
  Die Libelluliden... 8vo, Wien, 1850." with neighbours of the same shape) —
  clustered in EB.16 entomology/ornithology reference lists.
- **WRONG_BOUNDARY_START / OVER_SPLIT**: this.body_head begins mid-sentence
  continuing prev with no new headword (e.g. MERSEY: prev ends "empties itself",
  this starts "MERSEY into the Irish Sea..."). Rare so far (1).
- **MEGA_RECORD** (low, benign): char_count>60000 with a CORRECT head (HOMER 60,981).
  Count it but it's not a fixable defect.
- The detector's `midbody_caps_candidates[]` has fired on only 1 of 43 flags
  (LOGOGRAPHY) — comma-less mid-body swallows evade the ". WORD, <lc>" heuristic,
  so do NOT rely on it; read the tails yourself.

## Cumulative category counts (after batch 6) — keep adding
SWALLOWED_HEADWORD 19, CROSSREF_MISCLASS 14, OCR_GARBAGE_HEADWORD 4, OTHER 2,
HEADWORD_MISMATCH 1, WRONG_BOUNDARY_START 1, STUB_OR_FRAGMENT 1, MEGA_RECORD 1.
Severity: high 1, med 19, low 23.
By edition: EB.16 12, EB.11 6, EB.15 6, EB.10 6, EB.9 5, EB.5 3, EB.4 2, EB.7 2, EB.1 1.

## Open analysis threads for the eventual fix-planning session
- Structural (med+) defect rate ≈ 4.2%; SWALLOWED_HEADWORD dominates.
- EB.16 is over-represented (28% of flags) — its science/appendix volumes
  concentrate treatise-apparatus + numeral heads + biblio lines. Verify whether
  that's a true per-edition rate or sampling noise as N grows.
- Two cheap corpus-wide wins identified (for a LATER fix pass, not now):
  (1) recompute is_xref by body shape, not head-then-See — resolves ~all
  CROSSREF_MISCLASS; (2) regex the comma-less mid-body swallow
  ". [A-Z]{2,}[, ]? (is|a|an|or|the|now) " to surface swallowed headwords.
- Keep going until coverage is large enough to trust per-edition rates (a few
  thousand records), or until "pool EXHAUSTED".
