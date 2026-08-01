# Britannica Parse-Quality Audit — Scale Estimate

Observational audit of random samples drawn WITHOUT replacement from the
10-edition corpus (~215,028 records). Goal: estimate scale & kinds of remaining
parse errors. No fixes applied.

---

## 2026-06-17 — Batch 1 (iteration 1)

- Cumulative: audited **100**, clean **95**, flagged **5**
- Coverage: 100 / 215,028 records (0.05%)
- Implied error RATE: **5.0% ± 2.2%** (flagged/audited, ±√flagged/audited)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 3 |
| HEADWORD_MISMATCH | 1 |
| CROSSREF_MISCLASS | 1 |

### Severity: med 3, low 2, high 0

### Fresh examples this batch
- **SWALLOWED_HEADWORD** (top category) — `CARGADORS` (EB.15 v06 L504): one
  record welds three headwords — "...for which they are bound. **CARGO** denotes
  all the merchandises... laden on board a ship. **Super-Cargo**, a person
  employed by merchants...". CARGO and SUPERCARGO are missed headwords.
- **SWALLOWED_HEADWORD** — `ACTA` (EB.16 v02 L614): tail runs into a new headword
  — "...spurious. **ACTÆ** were meadows of remarkable verdure... near the
  sea-shore... used by Cicero and Virgil." (ACTÆ swallowed at end.)
- **HEADWORD_MISMATCH** — `SEPTIC` (EB.10 v18 L734): body defines *scepticism*
  (Pyrrho, Pyrrhonians, doubt); the following article `SCEPTICISM` says "See the
  preceding article" — head is an OCR misread of SCEPTIC.

### Notes / observations
- The 5 flags are low-grade: 3 of them are end/internal boundary leaks where the
  swallowed item is a *short* secondary headword (CARGO/SUPERCARGO, ACTÆ, a
  trailing COMMODATE token), not a large swallowed body.
- COMMIXTION's flag is borderline (only the next headword token "COMMODATE,"
  leaked; the COMMODATE article itself is intact) — counted low.
- None of the detector's `midbody_caps_candidates` fired on this batch; the two
  internal swallows (CARGO, ACTÆ) used "WORD denotes/were" (no comma) so the
  ". WORD, <lc>" heuristic missed them — a hint that comma-less swallows are a
  blind spot worth a wider net in any future detection pass.
- Repeated-headword clusters (3× ARISTIDES, 3× LISLE, 2× PLEIADES, GENUS-x fish
  series, Genus mineral-ore series) all read as legitimately distinct entries —
  NOT over-splits.

---

## 2026-06-17 — Batch 2 (iteration 2)

- This batch: audited 100, clean 95, flagged 5 (SWALLOWED_HEADWORD 2, CROSSREF_MISCLASS 3)
- Cumulative: audited **200**, clean **190**, flagged **10**
- Coverage: 200 / 215,028 records (0.09%)
- Implied error RATE: **5.0% ± 1.6%** (10/200)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 5 |
| CROSSREF_MISCLASS | 4 |
| HEADWORD_MISMATCH | 1 |

### Severity (cumulative): high 1, med 4, low 5

### Fresh examples this batch
- **SWALLOWED_HEADWORD (high)** — `JEWEL` (EB.15 v12 L975): a **133,873-char** mega
  whose head is "JEWEL BLOCKS, in nautical language..." but whose tail is the JEWS
  article ("...different sects of the Jews, their antiquities, literature,
  customs..."). One or more big headwords (JEWS, etc.) swallowed into a nautical
  stub's record.
- **SWALLOWED_HEADWORD (med)** — `LITHGOW` (EB.15 v13 L677): head is the traveller
  William Lithgow; 46KB tail is about **lithography** ("the more expensive and
  tedious mode of engraving... vast importance") — LITHOGRAPHY swallowed.
- **CROSSREF_MISCLASS (low)** — recurring pattern: `RUBBER` ("RUBBER, INDIA. See
  CAOUTCHOUC."), `BUCKINGHAM` ("...duke of. See SHEFFIELD."), `CRESS` ("...See
  SISYMBRIUM... See TROPEOLUM").

### Patterns emerging across batches 1-2
- **CROSSREF_MISCLASS is systematic**, not random: pure "See X" pointers get
  is_xref=FALSE whenever a qualifier/apposition sits between the headword and
  "See" (RUBBER **,INDIA**. See; BUCKINGHAM **,John Sheffield, duke of**. See;
  CRESS **,WATER CRESS, or CRESSES**. See). Plain "WORD. See Y." correctly gets
  is_xref=true. So the xref classifier keys on the head being immediately
  followed by "See". 4 of 10 flags are this. Low severity but easily fixable and
  countable corpus-wide by regex.
- **Biggest-impact errors are the mega swallows** (JEWEL=134KB, LITHGOW=46KB):
  rare but each buries a whole real article under a wrong/secondary headword.
  Worth a targeted size+topic-drift scan (head topic vs tail topic) rather than
  random sampling to find them all.
- Detector's `midbody_caps_candidates` again fired on **none** of the flagged
  cards (0/10 cumulative) — the comma-less / mid-body swallows evade the
  ". WORD, <lc>" heuristic. Consistent blind spot.
- Repeated-headword consecutive records remain overwhelmingly legitimate
  (sense-splits, person-numbering like ALPHONSO I/II/III, genus series). No
  confirmed OVER_SPLIT yet; one ANDROGYNES pair (EB.9 v02) looked suspicious but
  each half had a clean headword start — left CLEAN, worth a second look later.

---

## 2026-06-17 — Batch 3 (iteration 3)

- This batch: audited 100, clean 92, flagged 8 (SWALLOWED_HEADWORD 6, WRONG_BOUNDARY_START 1, STUB_OR_FRAGMENT 1)
- Cumulative: audited **300**, clean **282**, flagged **18**
- Coverage: 300 / 215,028 records (0.14%)
- Implied error RATE: **6.0% ± 1.4%** (18/300)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 11 |
| CROSSREF_MISCLASS | 4 |
| HEADWORD_MISMATCH | 1 |
| WRONG_BOUNDARY_START | 1 |
| STUB_OR_FRAGMENT | 1 |

### Severity (cumulative): high 1, med 10, low 7

### Fresh examples this batch
- **SWALLOWED_HEADWORD** — `MILK` (EB.16): head "MILK, a well-known fluid" but 20KB
  tail is the **John MILL** New-Testament article ("variety of readings... no
  objection to the authority of the Scriptures... irony of Swift").
- **SWALLOWED_HEADWORD** — `ALUMINE` (EB.7 suppl): "ALUMINE, one of the simple
  earths. See Chemistry... **AMICABLE NUMBERS** have been defined... second pair
  are 17296 and 18416" — multiple suppl. headwords welded into 17KB.
- **WRONG_BOUNDARY_START (first one found)** — `MERSEY` (EB.15): prev MERSEY tail
  ends "...empties itself"; this head "MERSEY into the Irish Sea at Liverpool. By
  means of inland navigation..." — the river article was over-split and the
  headword re-stamped at the cut.
- **STUB_OR_FRAGMENT** — `QUADRUPEDS` (EB.16): body is only "QUADRUPEDS, SERPENTS,
  BIRDS, FISHES, CETACEA." — a heading line of a zoology treatise (the big
  MAMERS/TESTACEA Aristotle records) parsed as its own article.

### Patterns / trend across batches 1-3
- **Error rate stable ~5-6%** (5%, 5%, 8% per batch; cumulative 6.0% ± 1.4%).
- **SWALLOWED_HEADWORD is now the clear dominant kind (11/18 = 61%).** Batch 3
  alone had 6. The swallowed item is usually a *short secondary* headword caught
  mid-body after a sentence-ending period: "...&c. AZOPH or Asow, a city..."
  (AZONI), "...See BOTANY Index. PISTOIA is a city..." (PISTIL), "...the naked.
  Gaguedi. CAGUEDI, a tree..." (FUST). The pattern ". <CAPWORD>[, ] <noun>" with
  NO lowercase-after-comma still evades `midbody_caps_candidates` (0/18 fired).
- **Supplement volumes (EB.7, EB.12) look over-represented in big swallows**
  (ALUMINE, FUST this batch; KALEIDOSCOPE/BRISSOT-area earlier) — addendum/dense
  layout likely. Worth a per-edition rate check once N is larger.
- **CROSSREF_MISCLASS** quiet this batch (0) but still 4 cumulative; the
  qualifier-before-"See" pattern stands.
- A targeted (non-random) scan would catch the high-impact tail of this
  distribution fastest: (a) records where body_head topic-word != body_tail
  topic-word for the mega swallows, and (b) a corpus regex for
  ". [A-Z][A-Z]+ (is|a|an|or|the) " mid-body to surface the comma-less swallows.

---

## 2026-06-17 — Batch 4 (iteration 4)

- This batch: audited 100, clean 86, flagged 14 (SWALLOWED 4, CROSSREF_MISCLASS 6, OTHER 2, OCR_GARBAGE_HEADWORD 1, MEGA_RECORD 1)
- Cumulative: audited **400**, clean **368**, flagged **32**
- Coverage: 400 / 215,028 records (0.19%)
- Implied error RATE: **8.0% ± 1.4%** (32/400)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 15 |
| CROSSREF_MISCLASS | 10 |
| OTHER | 2 |
| HEADWORD_MISMATCH | 1 |
| WRONG_BOUNDARY_START | 1 |
| STUB_OR_FRAGMENT | 1 |
| OCR_GARBAGE_HEADWORD | 1 |
| MEGA_RECORD | 1 |

### Severity (cumulative): high 1, med 14, low 17

### NEW patterns surfaced this batch
- **CROSSREF_MISCLASS has a second, opposite direction**: is_xref wrongly **TRUE**
  for full articles that merely *open* with "See X" then continue at length —
  `WHEEL-CARRIAGES` (7390c, is_xref=true, real stage-coach article) and `PERSIMON`
  (2097c, is_xref=true, persimon-liquor recipe). So the xref flag is unreliable in
  BOTH directions. (The other direction — pure pointers with is_xref=false —
  recurred again: BASIS, PERSPECTIVE GLASS, ADRIAN, MOOSE.)
- **Bibliography/citation lines parsed as articles** (new, category OTHER): EB.16
  reference lists in the Entomology & Ornithology volumes — `CHRISTIAN BRITTINGER`,
  `LEFEVRE`, with neighbours AGOSTINO BASSI / LUIGI PATELLINI / LAYARD / LEMBRYE
  all the same shape ("Author. Title. 8vo, City, Year."). A clustered, localized
  artifact, not random.
- **Treatise apparatus mis-parsed** (OCR_GARBAGE_HEADWORD): `COR` — corollaries of
  a conic-sections treatise split into COR.1 / COR.2 / ... records, headword = the
  abbreviation "Cor." (cf. QUADRUPEDS heading in batch 3 — same family).
- **Detector finally caught a swallow**: `LOGIC` treatise — midbody_caps_candidates
  fired on LOGOGRAPHY (1 of 32 cumulative). Still misses comma-less mid-body
  swallows (SUCHET's SU-CHEW, FOLIAGE's FOLIATING evaded it).
- **MEGA_RECORD** is benign when head is right (`HOMER` 60,981c) — counting it but
  it is not a defect to fix.

### Trend across batches 1-4 (per-batch flagged: 5, 5, 8, 14)
- Cumulative rate drifting UP (5% -> 8%) — but the rise is mostly **low-severity**
  finds I'm now catching more consistently (CROSSREF both directions, biblio
  lines, mega records). The **med/high structural rate** (SWALLOWED + WRONG_BOUNDARY
  + GARBAGE_HEAD) is steadier: 15 swallows / 400 = ~3.75%.
- **SWALLOWED_HEADWORD remains the #1 real defect (15, 47% of flags).**
- **EB.16 is now the most-flagged edition (8)**, inflated by the biblio-line and
  corollary artifacts in its science volumes; EB.15 next (6). Too early to call a
  true per-edition rate, but EB.16's supplementary-list apparatus looks distinctive.
- Actionable for a future fix pass: (1) recompute is_xref by body shape, not just
  head-then-See — would resolve ~10 findings; (2) regex the comma-less mid-body
  swallow ". [A-Z]{2,}[, ]? (is|a|an|or|the|now) "; (3) detect citation-list runs
  (Author. Title. 8vo, City, Year.) in the EB.16 science volumes.

---

## 2026-06-17 — Batch 5 (iteration 5)

- This batch: audited 100, clean 95, flagged 5 (SWALLOWED 2, CROSSREF_MISCLASS 2, OCR_GARBAGE_HEADWORD 1)
- Cumulative: audited **500**, clean **463**, flagged **37**
- Coverage: 500 / 215,028 records (0.23%)
- Implied error RATE: **7.4% ± 1.2%** (37/500)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 17 |
| CROSSREF_MISCLASS | 12 |
| OTHER | 2 |
| OCR_GARBAGE_HEADWORD | 2 |
| HEADWORD_MISMATCH | 1 |
| WRONG_BOUNDARY_START | 1 |
| STUB_OR_FRAGMENT | 1 |
| MEGA_RECORD | 1 |

### Severity (cumulative): high 1, med 16, low 20

### Fresh examples this batch
- **SWALLOWED_HEADWORD** — `MASTER` (Wort) (EB.10): "MASTER Wort. See IMPERATORIA,
  BOTANY Index.**MASTICATION**, the action of chewing..." — a full MASTICATION
  article welded onto a botanical cross-ref (no space after the period).
- **SWALLOWED_HEADWORD** — `FURTHCOMING` (EB.9): "...declared his property.
  **Furuncle**, or Bull, in Surgery, a small resisting tumour..." (FURUNCLE
  swallowed; also appears as a running-head mid-sentence).
- **OCR_GARBAGE_HEADWORD** — `PIRESAGE` (EB.9) = OCR of PRESAGE (sits in the PRE-
  run between PREROGATIVE-COURT and PRESBURG).

### Notes
- Lighter batch (5%) vs batch 4 (14%); batch-to-batch swing is driven by how many
  borderline CROSSREF/biblio/garbage cases land in the draw. The med/high
  STRUCTURAL defects stayed consistent: 2 swallows again.
- Two self-referential cross-refs seen this run (`COPPEL` "See COPPEL", echoing
  batch-4 `ERA` "See ERA") — left CLEAN (xref class is correct; the broken target
  is an OCR/source issue, not a parse-boundary error) but noting the pattern.
- Systematic-taxonomy series (ORDER I/II, CLASS VI, GENUS-x) and first-token base
  headwords (LE for "LE ROY LE VEUT", SAL for "SAL SI PUEDES") are parser
  conventions, NOT errors — consistently treated CLEAN.
- 5-batch cumulative rate now **7.4% ± 1.2%**. SWALLOWED_HEADWORD still #1 (17,
  46%). The "real, fixable, medium+" defect rate (swallows + wrong-boundary +
  garbage head + stub) is ~21/500 = ~4.2%; the rest (CROSSREF both directions,
  benign mega, biblio lines) are low-severity/cosmetic.

---

## 2026-06-17 — Batch 6 (iteration 6)

- This batch: audited 100, clean 94, flagged 6 (SWALLOWED 2, OCR_GARBAGE_HEADWORD 2, CROSSREF_MISCLASS 2)
- Cumulative: audited **600**, clean **557**, flagged **43**
- Coverage: 600 / 215,028 records (0.28%)
- Implied error RATE: **7.2% ± 1.1%** (43/600)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 19 |
| CROSSREF_MISCLASS | 14 |
| OCR_GARBAGE_HEADWORD | 4 |
| OTHER | 2 |
| HEADWORD_MISMATCH | 1 |
| WRONG_BOUNDARY_START | 1 |
| STUB_OR_FRAGMENT | 1 |
| MEGA_RECORD | 1 |

### Severity (cumulative): high 1, med 19, low 23

### Fresh examples this batch
- **SWALLOWED_HEADWORD** — `WISDOM` (EB.4): a long essay on **WIT** swallowed after
  the wisdom definition. `CHARLES` (EB.10): two distinct royal bios merged —
  CHARLES MARTEL (d.741) + CHARLES le Gros (d.888).
- **OCR_GARBAGE_HEADWORD** — `ART` (EB.16 Seamanship): naval-architecture treatise
  split into ART.11/ART.12 records with headword "Art." (same family as batch-4
  `COR` corollaries). `VII` (EB.16): a Ptolemy-kings sequence where base_headword
  was set to the bare Roman numeral (prev "IV", next "VIII"; raw = "Ptolemy VII.,
  Physcon").

### Patterns / trend across batches 1-6 (per-batch flagged: 5,5,8,14,5,6)
- Cumulative rate **7.2% ± 1.1%**, stabilizing in the 7-8% band. The med/high
  STRUCTURAL rate (SWALLOWED 19 + WRONG_BOUNDARY 1 + GARBAGE_HEAD 4 + STUB 1 =
  25/600 ≈ **4.2%**) is steady; CROSSREF_MISCLASS (14) + OTHER/biblio (2) + benign
  MEGA (1) make up the low-severity remainder.
- **SWALLOWED_HEADWORD is the dominant defect throughout (19, 44%).**
- **EB.16 is now by far the most-flagged edition (12 of 43 = 28%)**, driven by its
  science/appendix volumes: treatise-apparatus headwords (ART, COR), bibliography
  lines (CHRISTIAN BRITTINGER, LEFEVRE), numeral base-headwords (VII), and
  is_xref misclassifications. This looks like a genuine EB.16-specific cluster of
  layout artifacts, worth a per-edition deep dive in any fix pass — though some of
  it (treatise fragments, numeral heads) is structural OCR/layout, not the
  swallow problem.
- A new OCR_GARBAGE_HEADWORD sub-kind: **base_headword set to a section
  number/numeral** ("VII", "ART", "COR") inside tabulated treatises/king-lists.
  Distinct from the benign first-token convention (LE, SAL) which picks a real
  word.
- Coverage 0.28% of the corpus; at ~7% the projected corpus-wide flag count is
  ~15,000 records, of which ~9,000 would be the dominant SWALLOWED_HEADWORD class
  (rough, ±, from a 600-record sample).

---

## 2026-06-17 — Batch 7 (iteration 7)

- This batch: audited 100, clean 99, flagged 1 (CROSSREF_MISCLASS 1)
- Cumulative: audited **700**, clean **656**, flagged **44**
- Coverage: 700 / 215,028 records (0.33%)
- Implied error RATE: **6.3% ± 0.9%** (44/700)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 19 |
| CROSSREF_MISCLASS | 15 |
| OCR_GARBAGE_HEADWORD | 4 |
| OTHER | 2 |
| HEADWORD_MISMATCH | 1 |
| WRONG_BOUNDARY_START | 1 |
| STUB_OR_FRAGMENT | 1 |
| MEGA_RECORD | 1 |

### Severity (cumulative): high 1, med 19, low 24

### Fresh example this batch
- **CROSSREF_MISCLASS (low)** — `ABATEMENT` (EB.5 v01 L64): is_xref=TRUE but the body
  is a full definition, not a pointer — "ABATEMENT, in law. See TO ABATE.**ABATEMENT,
  in the customs**, an allowance made upon the duty of goods, when the quantum damaged
  is determined..." A pure "See X" first sense welded (no space after period) to a
  substantive second sense; the xref flag keys on the opening pointer. Same
  is_xref=TRUE-on-real-article direction as WHEEL-CARRIAGES/PERSIMON.

### Notes / observations
- **Cleanest batch so far by a wide margin (1/100).** The draw was dominated by short,
  well-formed geography/biography/definition stubs (towns with lat/long, "X, in Y, is..."
  glosses, person bios) — exactly the parser's strong suit. Pulls the cumulative rate
  down to **6.3% ± 0.9%**.
- **Swallows showed up only in NEIGHBOUR tails, not in audited cards** — e.g. HART-BEAST
  (next of L48) welds "HART'S HORN, the horns of the common male deer..."; ABATIS (next
  of L100) welds "ABATON, an erection at Rhodes..." after "...stables." with no space.
  Both are the classic ". CAPWORD" / "WORD.WORD" comma-less swallow signature — confirms
  the defect is still present at the ~per-batch rate; this batch's randomly-drawn cards
  just happened to sit on the clean side of those boundaries.
- Repeated-headword runs again all legitimate sense-splits: MAIL x3, COMPOSITION x3,
  NAVARRE x3 (Peter/Martin), ÆLFERIC x3 (numbered abbots), STEWART x3 (Dugald/Matthew),
  PEGASUS x2 (constellation/myth), ASTERIAS x2 (starfish/bittern), BERNOULLI (James/Daniel).
- Borderline single-letter OCR head left CLEAN per the conservative rule: `BALIOI`
  (=Baliol, EB.16) — body unambiguously John de Baliol / Baliol College, so recognizable.
  Still the least-consistent call; this class is likely under-counted.
- Detector's midbody_caps_candidates fired once (DARCY → "DATA or EUCLID", L66) but that
  card was a clean long biography whose tail legitimately discusses Euclid's *Data* — a
  FALSE POSITIVE, not a swallow. Net detector signal across 700 records remains near-zero
  for true swallows.

---

## 2026-06-17 — Batch 8 (iteration 8)

- This batch: audited 100, clean 97, flagged 3 (SWALLOWED 2, STUB_OR_FRAGMENT 1)
- Cumulative: audited **800**, clean **753**, flagged **47**
- Coverage: 800 / 215,028 records (0.37%)
- Implied error RATE: **5.9% ± 0.9%** (47/800)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 21 |
| CROSSREF_MISCLASS | 15 |
| OCR_GARBAGE_HEADWORD | 4 |
| STUB_OR_FRAGMENT | 2 |
| OTHER | 2 |
| HEADWORD_MISMATCH | 1 |
| WRONG_BOUNDARY_START | 1 |
| MEGA_RECORD | 1 |

### Severity (cumulative): high 1, med 22, low 24

### Fresh examples this batch
- **SWALLOWED_HEADWORD** — `PHILONIUM` (EB.5 v14 L647): pharmacy-opiate def then a full
  PHILOPÆMEN biography welded after a citation — "...Antiqu. Univ. Hist. vol. vi.
  **PHILOPÆMEN**, a celebrated general of the Achaean league, was born in Megalopolis..."
- **SWALLOWED_HEADWORD** — `CORK` (EB.9 v06 L432): head "CORK, a city of Ireland" but the
  6.9 KB tail is the CORK-the-substance article on cork life-preservers ("...might by the
  help of one of these jackets venture into a rough sea. See Air-Jacket, and Bamboo-Habit.").
  Same-headword two-article merge (city + material), so undetectable as a foreign head.
- **STUB_OR_FRAGMENT (new sub-kind)** — `EDINBURGENSIS` (EB.5 v06 L827): a **Latin
  dedication / front-matter fragment** parsed as an article; body is only "ACADEMIÆ
  EDINBURGENSIS" (detected_by=`runon`), with neighbours "MUNIFICENTISSIMO;" and "ÆDIUS,"
  — the same dedication page broken into fake articles. Distinct from the QUADRUPEDS
  heading-line stub (batch 3): that was a treatise heading; this is volume front-matter.

### Notes / observations
- Another light batch (3/100). Cumulative rate eases to **5.9% ± 0.9%** as the last two
  batches (1 + 3 flags) pull it down from the 7-8% band; the 6-batch-1 spike (14) now
  looks like the high outlier, not the trend.
- The **med/high STRUCTURAL rate holds**: 21 SWALLOWED + 1 WRONG_BOUNDARY + 4 GARBAGE_HEAD
  + 2 STUB = 28/800 ≈ **3.5%** (drifting slightly below the long-running ~4.2%).
- **Swallows keep landing in NEIGHBOUR tails this run too** (not flagged, not audited):
  DIESSENHOFEN (next of L33) welds a DIET/"necessity of aliment" treatise; HART-BEAST,
  ABATON-style "WORD.WORD" welds recur. Reinforces that random draws under-sample the
  defect relative to a targeted ". CAPWORD"/"WORD.WORD" regex sweep.
- **New `runon` detector signature worth noting**: EDINBURGENSIS / MUNIFICENTISSIMO /
  ÆDIUS were all flagged `detected_by:"runon"` and are dedication front-matter — a cheap
  corpus-wide filter (very short body + `runon` + Latin caps) could surface this whole
  cluster. Likely localized to volume front-matter pages.
- Repeated-headword runs again all legitimate: INVENTION/ARIES/ALTITUDE/AMALTHEA/MORTON/
  CHARLEMONT/BLACK-S/BASILISK/PLESCOW/PHILIPS/QUARTERS sense-splits; taxonomy GENUS series
  (PORPHYROPUS/CHRYSOTUS/MEDETERUS; LEICHRANUS/UROCONGER/CENTRUPHIS) clean with base head.
- Borderline OCR heads left CLEAN per conservative rule: BALIOI(=Baliol, prior), NARSE(s),
  BARGHMORE/BARGHMOTE — body unambiguous in each.

---

## 2026-06-17 — Batch 9 (iteration 9)

- This batch: audited 100, clean 94, flagged 6 (SWALLOWED 4, OTHER 1, STUB_OR_FRAGMENT 1)
- Cumulative: audited **900**, clean **847**, flagged **53**
- Coverage: 900 / 215,028 records (0.42%)
- Implied error RATE: **5.9% ± 0.8%** (53/900)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 25 |
| CROSSREF_MISCLASS | 15 |
| OCR_GARBAGE_HEADWORD | 4 |
| STUB_OR_FRAGMENT | 3 |
| OTHER | 3 |
| HEADWORD_MISMATCH | 1 |
| WRONG_BOUNDARY_START | 1 |
| MEGA_RECORD | 1 |

### Severity (cumulative): high 1, med 25, low 27

### Fresh examples this batch
- **SWALLOWED_HEADWORD** — `CLEMATIS` (EB.11 v06 L437): a botany one-liner swallows a
  10 KB CLEMENCY essay — "CLEMATIS, VIRGINS' BOWER. See BOTANY INDEX. **Clemency. CLEMENCY**,
  denotes much the same with mercy...". Same xref-stub-then-big-essay shape as MASTER/Wort.
- **SWALLOWED_HEADWORD** — `PERFECT` (EB.4 v08 L713): "PERFECT Tenses, in grammar. See
  PRAETERITE. **PERFECTION**, the state or quality of a thing PERFECT..." then trailing
  "PERFORANS MANUS. PERFORANS PEDIS. PERFORATUS MANUS..." — three+ headwords in one record.
- **SWALLOWED_HEADWORD** — `VALENTINIAN` (EB.9): emperor bio (VALENTINIAN II) welds the
  VALENTINIANS heretic-sect article ("...See ROME, No 536. VALENTINIANS, in church history,
  a sect of Christian heretics...").
- **OTHER (new sub-kind)** — `LIBERTY` (EB.4 v10 Appendix L3119): an **errata/corrigenda
  line** parsed as an article — "LIBERTY, p. 4206. col. 2. line 5. from the bottom, for
  PARLIAMENT read PREROGATIVE." Localized to the Appendix volume (cf. EDINBURGENSIS
  dedication front-matter in batch 8 — both are volume apparatus, not body text).
- **STUB_OR_FRAGMENT** — `TURCÆ` (EB.9): a 5-char broken fragment "TURE." (detected_by
  `runon`), with neighbour LITERARY also truncated mid-phrase — another `runon` junk cluster.

### Notes / observations
- Rate steady at **5.9% ± 0.8%** (3 light batches in a row: 1, 3, 6 flags). The 7-8% band
  of batches 3-6 now looks high; the true central estimate is firming up around **6%**.
- **SWALLOWED_HEADWORD reasserts as the dominant defect** (4 of 6 this batch; 25/53 = 47%
  cumulative) after two swallow-light batches. All four this batch are the
  **xref-stub-then-swallowed-article** pattern (CLEMATIS, PERFECT, VALENTINIAN, BRAVA) —
  a short "WORD. See X." or "WORD II" stub whose record absorbs the *next* real article,
  usually with the running-head of the swallowed headword visible ("Clemency.", "PERFECT").
  This is the single most targetable signature for a future fix pass.
- **`runon` / appendix-apparatus is emerging as its own error family** (TURCÆ this batch;
  EDINBURGENSIS + LIBERTY-errata recently): broken short fragments and front/back-matter
  (dedications, errata) mis-parsed as articles. Small in count but cheaply filterable by
  `detected_by:"runon"` + tiny body, and concentrated in suppl./appendix volumes.
- Two legit `treatise`-type mega records seen (NAVIGATION 418 KB, MORAL PHILOSOPHY 305 KB),
  both correctly headed — benign, not flagged (consistent with MEGA_RECORD/HOMER handling).
- **Neighbour-tail swallows again abundant but unaudited**: POLYLECTRON (music instrument
  welded), SUZIX-Bellet (=garbled SHEIK), OMPHALO-MEENTERIC running-head junk — the random
  draw keeps under-sampling swallows that a ". CAPWORD"/"WORD.WORD" regex would catch.
- Repeated-headword runs all legitimate sense-splits/numbering (GROOM, BADGER, MOMBAZA,
  HAM, APPETITE, WILLIAM, CURTIUS, AGRIPPINA, NOBLE, BIER, CASTRATION, INVENTION; numbered
  VALENTINIAN I/II, GENUS taxonomy series). One footnote bleed (SECEDERS, an ERGOT footnote
  intruded mid-sentence) left CLEAN — boundaries/headword correct, content-quality only.

---

## 2026-06-17 — Batch 10 (iteration 10) — 1,000-record milestone

- This batch: audited 100, clean 95, flagged 5 (SWALLOWED 4, OCR_GARBAGE_HEADWORD 1)
- Cumulative: audited **1,000**, clean **942**, flagged **58**
- Coverage: 1,000 / 215,028 records (0.47%)
- Implied error RATE: **5.8% ± 0.8%** (58/1000)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 29 |
| CROSSREF_MISCLASS | 15 |
| OCR_GARBAGE_HEADWORD | 5 |
| STUB_OR_FRAGMENT | 3 |
| OTHER | 3 |
| HEADWORD_MISMATCH | 1 |
| WRONG_BOUNDARY_START | 1 |
| MEGA_RECORD | 1 |

### Severity (cumulative): high 2, med 28, low 28

### Fresh examples this batch
- **SWALLOWED_HEADWORD (high — 2nd ever)** — `SCULPTURE` (EB.9): a 79 KB legit treatise
  whose TAIL buries five subsequent SCU* articles — detector midbody_caps fired on
  SCUM/SCUPPERS/SCURVY, and the visible tail runs through SCUTAGE into "SCUTE (scutum), a
  French gold coin..."; the next record jumps straight to SCUTELLARIA. First swallow the
  detector has flagged on its own since LOGOGRAPHY (batch 4). Distinct shape: correct head,
  short entries swallowed at the END of a big treatise (vs the usual stub-swallows-next).
- **SWALLOWED_HEADWORD** — `ADVENT` (EB.11): welds the Latin law writ "AD VENTREM
  INSPICIENDUM, in Law, a writ by which a woman is to be searched..."; `TRIONES` (EB.7):
  astronomy entry welds a full "TRIPOLI OF SYRIA" gazetteer update; `ELEVE` (EB.5): welds
  the short "ELEVENTH, or chord of the eleventh" music entry at its tail.
- **OCR_GARBAGE_HEADWORD (new sub-kind)** — `SSR` (EB.4 Appendix): a **plate-legend
  letter-code** parsed as an article — "SSR, the balustrade of the stern-gallery, with S,
  the foot-pace-rail..."; neighbours RQR and SCS are the same ship-diagram figure-key
  cluster. Same family as ART/COR/VII (apparatus heads), now extended to figure-key codes.

### Notes / observations — 1,000-record checkpoint
- **Rate at the milestone: 5.8% ± 0.8%.** Three consecutive ~6% batches (1,3,6,5 flags in
  7-10) have settled the estimate; the 7-8% of batches 3-6 reads as early-sample high.
- **Projected corpus-wide: ~12,500 flagged records** (5.8% of 215,028), of which **~6,200
  are SWALLOWED_HEADWORD** (29/58 = 50% — its highest share yet). The **med/high structural
  defect rate** (29 SWALLOWED + 1 WRONG_BOUNDARY + 5 GARBAGE_HEAD + 3 STUB = 38/1000 = 3.8%)
  → ~8,200 records corpus-wide.
- **SWALLOWED_HEADWORD now has two clear shapes**: (a) the dominant **stub-swallows-next**
  (short "WORD. See X." / "WORD II" record absorbs the following article — CLEMATIS, PERFECT,
  VALENTINIAN, ADVENT, TRIONES, ELEVE, BRAVA), and (b) the rarer **treatise-tail swallow**
  (big correct-headed treatise buries trailing short entries — SCULPTURE, and the LOGIC/
  LOGOGRAPHY case in batch 4). Shape (a) is the high-yield regex target; shape (b) is what
  the detector's midbody_caps actually catches.
- **Apparatus/`runon` family keeps recurring** (SSR plate-legend this batch; OTALGIA/LIBERTY
  errata "Instead of...read..." lines seen as unaudited neighbours): figure-keys, errata,
  dedications, broken stubs — all concentrated in Appendix/Supplement volumes (EB.4 Appendix,
  EB.7/EB.12 suppl). A `detected_by IN (runon)` + short-body + Appendix-volume filter would
  surface most of it cheaply.
- **By-edition (58 flags): EB.16 12, EB.9 9, EB.11 8, EB.5 7, EB.4 5, EB.7 3, EB.10 6,
  EB.15 6, EB.1 2.** EB.16's lead is narrowing as N grows (was 28% at batch 6, now 21%);
  EB.9 climbing via swallows. Per-edition rates still within sampling noise of each other —
  no edition is cleanly cleaner/dirtier yet except EB.16's science-volume apparatus tilt.
- Unaudited neighbour-tail swallows again plentiful (ALCIAT into ALCHORNEA, FLEA-BITTEN into
  FLEA-BANE, "THE JUDICIAL OR CIVIL LAW" treatise headed bare "THE") — random draw keeps
  under-counting swallows vs a targeted ". CAPWORD"/"WORD.WORD" sweep.

---

## 2026-06-17 — Batch 11 (iteration 11)

- This batch: audited 100, clean 98, flagged 2 (SWALLOWED 2)
- Cumulative: audited **1,100**, clean **1,040**, flagged **60**
- Coverage: 1,100 / 215,028 records (0.51%)
- Implied error RATE: **5.5% ± 0.7%** (60/1100)

### Category breakdown (cumulative)
| category | count |
|---|---|
| SWALLOWED_HEADWORD | 31 |
| CROSSREF_MISCLASS | 15 |
| OCR_GARBAGE_HEADWORD | 5 |
| STUB_OR_FRAGMENT | 3 |
| OTHER | 3 |
| HEADWORD_MISMATCH | 1 |
| WRONG_BOUNDARY_START | 1 |
| MEGA_RECORD | 1 |

### Severity (cumulative): high 2, med 30, low 28

### Fresh examples this batch
- **SWALLOWED_HEADWORD** — `OVER-HAULING` (EB.5): a hyphenated-prefix run gets concatenated —
  "OVER-HAULING...Over-Rake, among seamen...Over-Reach, in FARRIERY..." (three OVER- entries
  in one record). `BURGH-B` (EB.4): "BURGH-Bote signifies a contribution... BURGH-BRECHE is
  properly the breaking open a burgh..." (two BURGH- entries welded). A distinct **same-prefix
  hyphenated-family** swallow shape (cf. PERFORANS/PERFORATUS run in batch 9's PERFECT).

### Notes / observations
- **Lightest batch since batch 7 (2/100).** Cumulative rate eases to **5.5% ± 0.7%**; the
  central estimate keeps firming just under 6%.
- **Both flags are SWALLOWED_HEADWORD** (now 31/60 = 52% cumulative — over half). Both are the
  hyphenated-prefix-family variant (OVER-x, BURGH-x), where consecutive short entries sharing a
  prefix get merged — a narrower, regex-friendly sub-pattern of the stub-swallows-next shape.
- **Chandra 2 blank-page hallucination found** (unaudited, but notable): the HYDRODYNAMICS treatise
  (EB.9, 541 KB, prev of card 81) ends with scan-description text — "leaf from an old book. The
  paper has a slightly textured appearance... There is no text or other markings on the page."
  An Chandra 2 artifact (a blank plate page narrated by the vision model) appended to a treatise
  body. NOT a parser defect — an upstream OCR-content issue — but worth a corpus grep for
  phrases like "no text or other markings" / "leaf from an old book" to quantify & strip.
- Repeated-headword runs all legitimate again (MOON, GREGORY x3, YOUNG, ALEXANDER x3, CASSINI,
  BACON x3, MARIA, COLLATERAL, INTERAMNA; ABRUZZO Ulteriore I/II/Citeriore sub-entries; GENUS
  dipterous-fly series). Minor OCR heads left CLEAN (ADLE-EGGS body "ADLE-EGOS"; HEMIPLEGIA
  body "HEMIPTLEGIA").
- Unaudited neighbour-tail swallows again (ALEXANDER of Tralles welded into ALEXANDER THE GREAT;
  Line-of-SECANTS sub-entry merged into SECANT) — random draw continues to under-count swallows.
- After 1,100 records / 11 batches: rate **5.5% ± 0.7%**, SWALLOWED_HEADWORD the dominant and
  growing class (52%), structural med+ defect rate ~3.6%. Projection ≈ **11,800 flagged corpus-wide,
  ~6,650 of them swallows.** EB.16 still most-flagged (12) but lead continues to narrow (20%).

---

## 2026-06-17 — Targeted-vs-random validation scan (not a sample batch)

Tests the standing claim that the *residual* low-frequency error families are found
far more efficiently by a targeted signature than by continued random 1-in-100
sampling. Ran `audit/apparatus_scan.py` over all 215,028 records (observational; no
edits). Result: the broader claim holds quantitatively, but one locality sub-claim
was WRONG and is corrected below.

### (1) Apparatus / `runon` family — signature CONFIRMED, "Appendix-only" claim FALSE
- `detected_by=="runon"` total: **652** (0.303% of corpus).
- Of those, **char_count < 60 (tiny): 348** (0.162% of corpus) — a tight, cheap signature.
- Samples confirm these are exactly the apparatus junk the audit flagged: a whole
  **Latin dedication page shattered into ~12 fake "articles"** — `ANNUENTE DEO OPT. MAX.`
  → `REGNANTE GEORGIO III. PRINCIPE` → `MUNIFICENTISSIMO;` → `ACADEMIÆ EDINBURGENSIS`
  → `ÆDIBUS,` → `INITIO QUIDEM HUMILLIMIS,` → `ET IAM, POST DUO SECLA, PENE RUINOSIS…`
  → `DIGNÆ,` → `CONSULERETUR,` — plus truncated index refs (`NY Index.` = tail of
  "BOTANY Index.") and broken syllogism fragments (`DA- Every thing that is moved…`).
- **CORRECTION to the prior note:** these do **NOT** live "almost entirely in
  Appendix/Supplement volumes." Only **9 of 348 (2.6%)** are in suppl/Appendix files.
  They are spread across **all editions**, concentrated by edition: **EB.1 211**, EB.16 84,
  EB.9 81, EB.11 67, EB.5 58, EB.15 57, EB.10 49, EB.4 31, EB.12 14. The real locality is
  **per-volume front-matter** (dedication/title pages) — top files are ordinary A-* and
  early volumes (EB.15 v02 A-Anatomy 26, EB.11 v01 A-AME 25, EB.10 v07 CTE-Electricity 24,
  EB.5 v06 DIA-ETH 22, EB.1 v01 A-B 19…), each holding a contiguous run of the same
  dedication page. So the correct signature is `detected_by:"runon"` + tiny body (NOT a
  volume filter); EB.1 is the heaviest, not the supplements.

### (2) Chandra 2 blank-page HALLUCINATION — CONFIRMED
- Records whose body **tail** matches a scan-description phrase ("no text or other
  markings", "leaf from an old book", "blank page of aged paper", "endpaper or flyleaf",
  "textured appearance", …): **89** (0.041% of corpus).
- Concentrated in the **largest treatises** of the ed4/ed5 sets — by edition EB.9 26,
  EB.10 23, EB.11 10, EB.4 10, EB.5 10, EB.16 7, EB.1 3. Samples: AGRICULTURE (1.65 MB),
  ELECTRICITY (1.09 MB), FLUXIONS (375 KB), GALVANISM (253 KB), HISTORY (290 KB),
  ARCHITECTURE (281 KB), ACOUSTICS (122 KB) — each a real treatise with a blank
  plate/endpaper page that Chandra 2 *narrated* ("This image shows a single, blank page of
  aged paper…") instead of returning empty, the narration concatenated onto the body tail.
- This is an **upstream OCR-content artifact, not a parser boundary defect**: head and
  boundaries are correct; only a junk tail needs stripping. But it is real and bounded
  (89 records), and worth cleaning before any downstream grounding/embedding.

### Efficiency verdict (why random sampling is the wrong tool for the residual tail)
- Prevalences: apparatus tiny-`runon` **0.162%**, Chandra 2-hallucination **0.041%**.
- A targeted signature returns the **complete** set (348 and 89) in a single O(corpus)
  pass, seconds of wall-clock, with a definite denominator.
- Random 100/batch sampling returns them only at prevalence: ~**0.16** apparatus and
  ~**0.04** hallucination hits *per batch*. Across the 1,100 records audited so far we
  saw ~3–4 apparatus-ish flags and exactly **1** (unaudited) hallucination — matching the
  predicted ~1.8 and ~0.5. To enumerate even *half* of the 89 hallucinations by random
  draw would take on the order of **~1,000 batches** (≈ half the corpus), and you'd never
  know you had them all.
- **Conclusion:** for these two clustered families the discovery phase is over — they are
  now fully enumerable by signature, not sampling. Random sampling's remaining value is
  the headline rate (now ~5.5–6%, ±0.7%, tightening ~0.1%/batch) and surfacing *novel*
  shapes of the dominant SWALLOWED_HEADWORD class, not re-finding these tails.

Scan script: `audit/apparatus_scan.py` (re-runnable; observational only).

---

## 2026-06-17 — CORRECTION: OCR engine is Chandra 2, not OLMoCR

Earlier notes in this file (batches 8/11 + the validation scan) called the blank-page
hallucination an "OLMoCR" artifact. **That engine attribution was wrong and has been
corrected to Chandra 2 throughout.** This corpus (`encyclopedia2-26`, 10 editions / 163
volumes) was OCR'd with **Chandra 2**; per project memory the Chandra 2 run "replaces/
supersedes the older … encyclopedia_batches (OLMoCR) work." Verified against the data:
0 records mention "olmocr"; the only "chandra" hits are "Ramachandra" (a temple in an
article body). The mistake came from bleed-over: the global project context is dominated
by separate OLMoCR cluster/Caribbean pipelines, and the Britannica commit history says
"OLMoCR-*free* pattern detector" (a detector built to avoid OLMoCR), which I misread.

The FINDING is unaffected: 89 records carry a blank-page-description tail ("This image
shows a single, blank page of aged paper…", "endpaper or flyleaf from an old book", "no
text or other markings") — a **Chandra 2 VLM hallucination** on blank plate/endpaper
pages, narrated instead of returned empty and concatenated onto the preceding article's
body. Counts, file/edition clustering, and the truncate-the-tail fix all stand.
