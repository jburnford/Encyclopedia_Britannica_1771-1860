# Cross-edition cross-reference network analysis

_2026-07-31. Deterministic — no LLM, no cluster. Rebuild everything with:_

```bash
python3 scripts/build_store.py       # article_data/ + lineages.jsonl -> britannica.duckdb (~10s)
python3 scripts/xref_networks.py     # -> analysis/*.csv
python3 scripts/gap_queue_eb15.py    # -> gap_queue_EB15.json
```

## What was built

`britannica.duckdb` — the analytical store the historian tools and (later) the
agent query against. Six tables: `volumes` (163), `articles` (211,481),
`xrefs` (53,834, 89.3% resolved to a lineage), `lineages` (41,842),
`lineage_members` (210,933), `lineage_events` (60,524). Rebuilds from source
in ~10 seconds, so it is a derived artifact, not a database to maintain.

Note: DuckDB's `executemany` is row-by-row and stalls at this scale (>10 min
and still going on `articles`). All loads go through a registered DataFrame
instead — that is the difference between 10 minutes and 10 seconds.

### Ref indexing — a silent-corruption trap

`build_lineages.py` writes refs as `<file>.jsonl:<n>` with a bare
`enumerate(fh)`, so **n is 0-based**. The first version of `build_store.py`
read article_data with `enumerate(fh, 1)`. This does not error and does not
even lower the join rate — every ref string still matches — but each lineage
key binds the *next* record. All lineage-keyed results were quietly wrong.

Caught by asserting that a ref-joined article and lineage member share a
headword (0 mismatches now; it was ~100% mismatched before). `build_store.py`
runs that check on every build, and `scripts/verify_payload.py` runs the
equivalent check on the LLM batch payload before it ships to the cluster —
a mispaired payload would otherwise have been discovered only after spending
the GPU time.

Effect of the fix on the results below: in-degree findings (2 and 3) barely
moved, because `target_key` is derived from the cross-reference text and never
depended on the ref join. Edge counts in Finding 1 fell ~10%, since the
shifted source attribution had been generating spurious edges. The gap
analysis (Finding 4) moved by 3 items, because per-edition key *sets* survive
a within-file shift. Every number in this document is post-fix.

## Finding 1 — cross-referencing rises for fifty years, then breaks

Each edition's internal cross-reference network is that era's own map of
knowledge. Normalised by edition size:

| ed | year | articles | edges | % articles connected | edges/1k articles |
|----|------|---------:|------:|---------------------:|------------------:|
| 1st  | 1771 | 15,496 | 3,774 | 28.1 | 243.5 |
| 2nd  | 1778–83 | 19,001 | 4,257 | 25.0 | 224.0 |
| 3rd  | 1797 | 23,462 | 5,573 | 25.9 | 237.5 |
| 4th  | 1810 | 23,592 | 7,023 | 30.5 | 297.7 |
| 5th  | 1815 | 23,694 | 7,513 | 32.1 | 317.1 |
| 6th  | 1823 | 23,678 | 7,659 | 32.6 | **323.5** |
| 7th  | 1842 | 20,913 | 1,431 | 8.8 | **68.4** |
| 8th  | 1853–60 | 17,094 | 2,716 | 19.6 | 158.9 |

Density climbs steadily to a peak in the 6th edition, then collapses. **The
collapse is partly real and partly an artifact — see Finding 4 before citing
it.** The real component is visible in the article profile: mean article
length runs 748 chars (1st) → 3,318 (6th) → 4,953 (7th) → 6,327 (8th), and
the treatise count goes 43 → 142 → 377 → 393. Short redirect stubs, which are
what carry most cross-references, fall from 13.2% of records in the 1st
edition to 8–9% through the 6th, then to 2.0% in the 7th. The encyclopaedia
stops being a densely-pointered dictionary and becomes a collection of
standalone treatises.

## Finding 2 — the hub shift: practical arts out, systematic natural history in

Ranked by share of all incoming references, early editions (1st–3rd) against
late (6th–8th):

**Falling:** ANATOMY (−3.36 pts), LAW (−2.07), MEDICINE (−1.36), CHEMISTRY
(−0.95), SURGERY (−0.61), ORATORY (−0.47), PHARMACY (−0.47), GEOMETRY (−0.35),
FARRIERY (−0.33), MIDWIFERY (−0.24), NATURAL HISTORY (−0.23).

**Rising:** BOTANY (+4.36), ORNITHOLOGY (+1.77), MAMMALIA (+1.46), MINERALOGY
(+1.14), ENTOMOLOGY (+0.80), MUSIC (+0.80), ICHTHYOLOGY (+0.75), ROMAN HISTORY
(+0.71), HORTICULTURE (+0.66), SCOTLAND (+0.61), FRANCE (+0.53), ENGLAND
(+0.41), METAPHYSICS (+0.34).

The professional and practical arts that organised the 1771 encyclopaedia —
anatomy, law, medicine, surgery, farriery, midwifery — lose their standing as
the topics everything else points toward. Systematic natural history and
national history take their place. Note that "NATURAL HISTORY" itself falls
while its constituent sciences rise: the general category dissolves into
specialised ones, which is precisely the kind of reorganisation the project
set out to measure.

## Finding 3 — the BOTANY spike is the Linnaean apparatus, not a bug

BOTANY's in-degree jumps from 69 (1st ed.) to 969/1153/1145 in the 4th–6th.
Inspecting the sources: AMBROSIA, AMMANIA, AMOMUM, AMORPHA, AMYRIS … — Linnaean
genus stubs of 25–50 characters, each a redirect pointing at the BOTANY
treatise. The 4th edition absorbed the Linnaean genus apparatus wholesale as
dictionary entries. Real editorial history, and it means BOTANY's hub status
is a different *kind* of centrality from ANATOMY's in 1771 — worth
distinguishing in any write-up.

## Finding 4 — the 7th edition has ~1,000 missing articles (repair queue)

A lineage present in edition N−1 *and* N+1 but absent from N is almost never a
real deletion-and-restoration; it is a parse miss. Measured rates:

| edition | sandwich gap rate |
|---|---|
| 2nd | 7.7% |
| 3rd | 3.9% |
| 4th | 2.5% |
| 5th | 2.1% |
| 6th | 2.3% |
| **7th** | **10.4%** |

The 7th edition runs 4–5× its neighbours: 996 lineages present in both the 6th
and 8th editions but missing from the 7th.

**But most of that is not a parse error.** `scripts/diagnose_gaps.py`
classifies all 996 by cause (variant tested before weld, since a variant that
also sorts beside a large record would otherwise be misfiled):

| cause | all | ≥1000 chars | what it actually is | fix |
|---|---:|---:|---|---|
| `variant_spelling` | 253 | 51 | article **is** in EB.15 under an OCR/typographic variant (BURNTISLAND/BURNISLAND, NEUCHATTEL/NEUFCHATEL, MEZIERS/MEZIERES, HARROGATE/HARROWGATE, BZOVIVUS/BZOVIUS) that normalised to a different lineage key | alignment, in `build_lineages.py` — **not the parser** |
| `weld` | 70 | 16 | text present, absorbed into the alphabetically preceding record with its lemma still in headword position (VENICE inside VENEZUELA, SCEPTICISM inside SCEPTIC, WORCESTERSHIRE inside WORCESTER) | `absorbed_detect.py` → `apply_absorbed_splits.py` |
| `absent` | 673 | 87 | no trace at the right alphabetical slot although its neighbours are present | page-image check; most are probably genuine editorial omission |

### What the repair actually fixed

The `variant_spelling` count above is a *loose* diagnostic (any near-identical
headword in the same edition). `scripts/variant_merge_detect.py` applies the
rigorous test — string similarity **and** edition-disjointness **and**
body-text agreement — and finds 1,296 mergeable pairs corpus-wide. Folding the
1,258 auto-tier merges into a v2 lineage table
(`build_lineages.py --variant-merges`) moves every edition:

| | 2nd | 3rd | 4th | 5th | 6th | 7th |
|---|---|---|---|---|---|---|
| v1 | 7.7% | 3.8% | 2.4% | 2.1% | 2.3% | 10.4% |
| v2 | 7.5% | 3.4% | 2.0% | 1.7% | 1.8% | **9.9%** |

But it closes only **22** of EB.15's gaps, not the 253 the loose diagnostic
suggested. So the 7th edition remains anomalous: 9.9% against a 1.7–3.4%
neighbour baseline.

### Is the residue editorial or a parse defect? Partly settled

If EB.15 simply stopped printing "X. See Y." stubs, its gaps should be
disproportionately entries that *were* stubs in the neighbouring editions.
They are, and the control editions show the contrast is real:

| gap set | redirect-stub share among the missing | among all shared topics | ratio |
|---|---|---|---|
| **EB.15** (vs EB.11) | **20.1%** | 7.4% | **2.7×** |
| EB.10 (vs EB.9) | 9.3% | 8.8% | 1.1× |
| EB.11 (vs EB.10) | 6.0% | 6.1% | 1.0× |

EB.15's gaps are qualitatively unlike ordinary parse noise: the controls'
gaps are a random sample of shared topics, EB.15's are strongly biased toward
former stubs. That is direct evidence of the editorial shift.

**But it does not close the books.** Accounting so far: ~22 variant merges +
~70 welds = 92 confirmed defects, and the stub enrichment explains roughly
another 123 of the ~767 excess gaps. **Around 750 remain unattributed.**

### Weld detection v2 — the v1 test could not see multi-word headwords

Found by user inspection of the verification sheet (OLYMPIC GAMES). The v1
weld test searched the preceding record for `<KEY>` followed by a
comma/period/paren. The lineage key for "OLYMPIC GAMES" is `OLYMPIC`, and the
text reads "OLYMPIC GAMES were solemn games…" — so the delimiter never sits
where the pattern looks. **Every multi-word headword was structurally
invisible to v1** and fell through to `absent`, the very bucket the argument
turned on.

`scripts/weld_detect_v2.py` matches the neighbours' *printed* headword at a
sentence boundary with no trailing delimiter required, over a 4-record window.
Result: **117 welds, up from 70** — 39 previously filed `absent`, 28
previously `variant_spelling`. Recovered cases include ROME (inside ROMAN
HISTORY), ENGLISH CHANNEL (inside ENGLAND), LINNÆUS, MACLAURIN, SADDUCEES,
CAITHNESS, PEMBROKESHIRE.

The underlying parser defect is now precisely characterised: `parse_articles.py`
requires an all-caps headword to be followed by a comma/period or a
parenthetical. OLYMPIC GAMES is followed by "were", mid-paragraph. That rule
is what needs relaxing — a fix in the parser, not the alignment layer.

### The size gradient settles it

Two user spot-checks landed at opposite ends of the range and pointed straight
at the pattern:

- **OLYMPIC GAMES** (2.4k–10.3k chars in neighbours) → *present*, welded into
  OLYMPIAD. A parser miss.
- **ANABLEPS** (80-char Linnaean genus stub, in all seven other editions) →
  *absent*. A genuine omission.

That generalises across the whole queue:

| size band | gaps | welds | weld rate |
|---|---:|---:|---:|
| stub (<200 chars) | 520 | 42 | 8.1% |
| short (200–1k) | 346 | 46 | 13.3% |
| substantial (≥1k) | 127 | 29 | **22.8%** |

**Substantial "missing" articles are usually parser misses; missing stubs are
usually real deletions.** And the missing stubs are overwhelmingly the tiny
natural-history genus entries — the same apparatus behind the BOTANY hub spike
(Finding 3) and the redirect-stub collapse (Finding 1).

So this is not a separate problem from Finding 1 — **it is the same event seen
from another angle.** The 7th edition discarded the Linnaean stub apparatus.
That simultaneously (a) collapsed the cross-reference network, since those
stubs carried the pointers, (b) dropped ~500 tiny headwords its neighbours
share, and (c) raised mean article length. One editorial decision, three
measurements.

Accounting: 117 welds + 22 confirmed variant merges = **139 confirmed defects
(1.5pp of the 9.9% gap rate)**. The residue is concentrated in the stub bands,
where the weld rate is lowest and the editorial explanation is strongest.

### RESOLVED — adjudicated against the raw OCR

The breakthrough came from a user spot-check (MOVEMENT). Its page in the OCR
runs `MOUZILLON → MOXA` with nothing between, which proves the 7th edition
never printed it — **and shows the question is answerable from the OCR page
text, one stage upstream of the parser, without page images at all.** The
parsed records could never settle it because they are the thing under
suspicion; the OCR is independent of them.

`scripts/verify_gaps_ocr.py` searches each gap's expected volume for the
headword in headword position (ALL-CAPS run at a line/sentence boundary,
multi-word tolerated, no trailing delimiter required). All **993 gaps**
adjudicated:

| | n | share |
|---|---:|---:|
| **not in OCR** — the edition genuinely does not print it | **695** | **70.0%** |
| **in OCR** — the parser lost it | **298** | 30.0% |

Validated 5/5 against independent user page-image checks: OLYMPIC GAMES
(present), PLATA (present), ANABLEPS, PRINCIPATO CITRA, MOVEMENT (absent).

Parser-defect rate by size, confirming the gradient:

| size band | n | in OCR (parser defect) |
|---|---:|---:|
| stub (<200 chars) | 520 | 25.6% |
| short (200–1k) | 346 | 27.5% |
| substantial (≥1k) | 127 | **55.1%** |

**Conclusion.** Of the 9.9% gap rate, **7.3pp is genuine editorial omission
and 3.1pp is parser defect.** A 3.1% defect rate sits at the top of the
2.1–3.9% neighbour baseline — so EB.15 is *not* anomalously badly parsed after
all, and the excess over its neighbours is real editorial change.

**Finding 1 stands as measured.** The 7th edition discarded ~700 headwords its
neighbours share, overwhelmingly the natural-history stub apparatus, and that
same decision drove the cross-reference collapse. 68.4 edges/1k is a
measurement, not a lower bound. The earlier caution against publishing the
magnitude is withdrawn.

The 298 parser defects remain worth repairing — they are recoverable articles,
and the substantial band (55% defective) is where to start. Two named defect
classes, both now with ready-made test sets:

- **missing delimiter**: `parse_articles.py` requires an all-caps headword to
  be followed by comma/period/parenthetical. "OLYMPIC GAMES were solemn
  games…" fails, mid-paragraph, and welds into the previous record.
- **section-header headwords**: PLATA is printed `<h2>PLATA, LA.</h2>` as an
  OCR section header rather than a bold paragraph opener, and is not picked up.

Two methodological traps found along the way, both from user inspection:

- **multi-word headwords** were structurally invisible to weld detection v1
  (searching `<KEY>` + delimiter can never match "OLYMPIC GAMES were").
- **volume boundaries**: 25 gaps have their alphabetical predecessor and
  successor in different volumes. PLATA's predecessor is the last entry of
  vol 17 while PLATA itself opens vol 18, so a link to the predecessor's page
  shows the wrong book. The verification sheet now emits both links and flags
  the row.

Verdicts accumulate in `gap_verdicts_EB15.json`; full adjudication in
`gap_ocr_verdicts_EB15.json`.

(Two earlier drafts of this section got this wrong in opposite directions —
first claiming ~1,000 parse misses, then claiming the error rate was inside
the baseline at 3.4%. Both over-read a single diagnostic. The current numbers
are from the rigorous merge test plus the stub-enrichment control.)

Independent corroboration: `split_suppl_welds.py` records that an earlier
corpus-wide sweep produced 1,151 candidates of which only 5 were real welds,
"the rest genuine editorial absences." A different test (alphabetical-position
lemma matching) reaches the same conclusion at a slightly higher weld count.

The plan's Phase 0 thesis still holds — cross-edition alignment found real
defects that within-edition auditing missed — but the defects are mostly
*alignment* defects, not segmentation defects.

Caveat: `absent` is a residual bucket (whatever the two positive tests did not
catch), so it is an upper bound on genuine omission. `variant_spelling` uses a
0.88 SequenceMatcher ratio and over-triggers on genuinely distinct words
(MILK~MILKY, DACE~DANCE, WASH~WALSH) — treat 253 as an upper bound and confirm
before bulk-applying.

## Finding 5 — article/treatise typing is inconsistent (secondary)

281 non-treatise records exceed 100k chars. Most are genuine mega-articles
mistyped rather than swallowed — BRITAIN (1.94M), SCOTLAND (1.35M), ROME
(0.91M), FRANCE (1.04M) are real, and the plan already notes BRITAIN at 2.3MB.
But `BRITAIN, or GREAT BRITAIN` is typed `sub_entry`, and `LAVORI` at 796k
chars in EB.10 is a genuine blob. Two separate follow-ups: retype the real
mega-articles as treatises, and hunt the LAVORI class.

## Caveat on the cross-reference extraction

The parser captures only ALL-CAPS `See X` targets. Title-case targets were
checked as a possible undercount and are **overwhelmingly bibliographic
citations** — "See Plate", "See Note A", "See JORTIN's *Life of Erasmus*",
"See *Edinburgh Review*" — so excluding them is correct. A residue of genuine
internal Title-case refs exists ("See Music"), on the order of a few hundred
per edition; naive resolution overstates it badly because "See *Edinburgh
Review*" matches the EDINBURGH article and "See Kant" the KANT biography.
Not worth fixing before the EB.15 repair.

## Finding 6 — the semantic-diff batch is affordable, but must wait for EB.15

`scripts/diff_manifest.py` classifies every consecutive version pair by
shingle Jaccard, so the expensive LLM pass runs only where the text actually
changed. Of 55,162 scorable transitions across 14,765 multi-version lineages:
**33,257 are stereotype reprints (J≥0.8) needing no model at all**, and 21,905
are genuine rewrites — 48.1M prompt tokens after clipping, 1,267 transitions
large enough to need outline-section chunking, 201 MB of payload.

(Pre-fix, this section reported 27,288 rewrites and 58.6M tokens. The
off-by-one made mispaired texts look spuriously different, inflating the
rewrite class by 25%. The corrected split is 60/40 reprint-to-rewrite.)

One correction to the assumption in `build_wiki.py`, whose docstring describes
the corpus as cleanly bimodal (reprint ≈0.95 vs rewrite ≈0–0.1). It is not:
below the reprint threshold there is a large spike at near-zero plus a broad
shoulder of *partially* revised articles running up to the threshold. Those
middle cases — what exactly did the editors change, and what did they leave? —
are arguably the most historically interesting, and a binary
reprint/rewrite framing hides them. Worth treating as its own stratum.

**Sequencing:** the EB.15 repair is small (~320 real defects, mostly
deterministic alignment fixes), so it is not a blocker for the batch. Do the
variant merges and weld splits first, then run.

## Finding 7 — the semantic-diff layer exists (21,861 records)

Run on Nibi 2026-07-31, job 18903158: 21,905 transitions, one H100,
`qwen3-30b-a3b-fp8` under the `vllm-dotsocr.sif` container. **39m53s wall**
(3.5 min model load + 36.4 min generation at ~10 rows/s). 21,606 parsed
cleanly (**98.8%**), 255 unparsed, 44 skipped as over-length. Loaded into
`britannica.duckdb` as the `diffs` table.

Verdicts: substantial_revision 53.3%, light_revision 34.1%, rewrite 11.6%,
reprint 1.0%.

**The two layers validate each other.** The model never saw the shingle
score, yet its verdicts order almost perfectly by median Jaccard:

| model verdict | n | median J |
|---|---:|---:|
| rewrite | 2,511 | 0.000 |
| substantial_revision | 11,511 | 0.099 |
| reprint | 217 | 0.534 |
| light_revision | 7,367 | 0.636 |

(`reprint` and `light_revision` invert slightly, but n=217 for reprint.)
An independent judgement agreeing with a deterministic text statistic is the
strongest evidence available that neither layer is fabricating.

**Hallucination spot-check** (HEAT, 1st→2nd): all five `claims_added` have
full lexical support in the later text and near-zero overlap with the earlier
one — including "latent heat … confirmed by Black" (0/4 content words in the
earlier text, 4/4 in the later), which is Joseph Black at Edinburgh, correct
for 1778–83. The added-claim extraction is doing real work.

Sample reframings, unedited:

- **CHEMISTRY** 1st→2nd — "from a mechanistic, elemental theory of matter to a
  historical, progressive narrative of chemistry as a science emerging from
  alchemy through experimental inquiry"
- **EARTH** 2nd→3rd — "from theological and philosophical speculation to
  geological evidence and empirical reasoning about earth's formation and age"
- **SLAVERY** 6th→7th — "from moral and theological speculation about
  slavery's origins to a historical account of British abolition, emphasizing
  legal mechanisms, compensation, and post-emancipation governance"
- **AMERICA** 1st→2nd — "to a climatological and evolutionary theory of
  continental differences … rejecting earlier racial and mythological
  explanations"

Most-added authorities corpus-wide: Pliny 228, Strabo 161, Plutarch 147,
Cicero 127, Herodotus 113, Linnaeus 89, Eusebius 83, Aristotle 82 — then
Camden 57, Voltaire 56, Pennant 51, Newton 51, Buffon 47. Diachronic mention
trajectories for these are now a query, not a project.

### Caution: the model has stylistic tics, so do not keyword-count these fields

Four major topics (CHEMISTRY, ASTRONOMY, MEDICINE, ANATOMY) all had 1st→2nd
reframings phrased as a shift "to a historical account," suggesting the 2nd
edition systematically historicised the sciences. **Quantification killed it.**
Reframings invoking history/chronology run 34–44% across *every* consecutive
transition (baseline 41.2%), so the apparent pattern was selection bias — major
topics sampled at their earliest transition. A weaker real signal survives (3rd,
7th, 8th at ~42–44% vs ~34% mid-century), but nothing like the original story.

Treat `reframing` and `summary` as evidence to read, not as a corpus to
regex over. Structured fields (`verdict`, `authorities_added`) are safer.

## Finding 8 — LLM adjudication of the variant merges (and what it says about heuristics)

The OCR-variant merge detector gates on string similarity **and**
edition-disjointness **and** body-text agreement. That still admits false
merges, because the pairs it cannot separate are the *topically adjacent*
ones — a painter and a town whose articles share period vocabulary. Fable
adjudicated all 1,258 auto-applied merges from the article text, one agent per
100-item chunk, sequentially.

| decision | n | share |
|---|---:|---:|
| merge (confirmed) | 1,183 | 94.0% |
| no_merge | 74 | 5.9% |
| uncertain | 1 | 0.1% |

**75 false merges had been applied.** A blinded 40-item control run beforehand
predicted 5% (2/40); the full sweep found 5.9% — the control was well
calibrated. Examples the heuristics could not catch: BIE (Adrian de Bie, the
painter of Lier) vs BIEL (Swiss town); RICCI (Sebastiano Ricci, painter) vs
RICCIA (algae genus); WEBER (the composer) vs WEBERA (plant genus); BACH
(J. S. Bach) vs BACHA (town on the Werra); MICHEL ANGELO BUONARROTI vs
MICHELIA (Indian plant genus).

**The rejection rate is cleanly monotonic in string similarity:**

| string_ratio | n | rejected |
|---|---:|---:|
| ~0.96 | 205 | 0.5% |
| ~0.94 | 414 | 1.7% |
| ~0.92 | 142 | 3.5% |
| ~0.90 | 160 | 8.8% |
| ~0.88 | 214 | 12.6% |
| ~0.86 | 121 | **17.4%** |

So the 0.85 auto-apply threshold was far too low. **≥0.94 is safe to apply
unadjudicated (≤1.7% error); below 0.90 the error rate is 9–17% and needs
reading.** That is a reusable calibration for the next alignment pass, and a
general caution: three independent statistical gates still let one pair in
twenty through, because none of them can tell a person from a place.

The adjudication also *rescued* 27 of the 38 pairs the heuristics had rejected
(BALLISHANNON/BALLYSHANNON, REUTLINGEN/RETULINGEN, EXCUSA/EXCUSATI). Final
set: **1,210 merges** (`variant_merge_final.json`), built into
`lineages_v3.jsonl`.

**Effect on the findings: essentially none.** Gap rates are unchanged from v2
to v3 (EB.15 9.9% in both). The 75 false merges conflated genuinely different
topics — a real data-integrity problem for the wiki and for anything reading a
lineage's members — but they were not pairs that generated sandwich gaps, so
they never distorted the measurements in Findings 1–7. Worth stating plainly:
this pass mattered for data quality, not for the conclusions.

## Finding 9 — religion and disbelief, 1771–1860

First substantive research use of the full stack (store + lineages + diffs).

### The 3rd edition (1797) is the hinge, and it is apologetic

Nearly every religious topic explodes at the 3rd edition and holds for
twenty-five years: RELIGION 5k → **124k**, THEOLOGY 52k → **591k**, POLYTHEISM
82 → **91k**, PROVIDENCE 1k → **49k**, MIRACLE 4k → **30k**, SUPERSTITION
76 → **18k**, INFIDELITY 0 → 7k.

The diffs name the mechanism. CHRISTIANITY 2nd→3rd: *"Shifts from theological
defense of Christianity to historiographical critique of Gibbon."* MIRACLE
2nd→3rd: *"redefines miracle as a deviation from established natural laws…
a philosophical defense of Christian miracles using logic, testimony, and the
improbability of apostolic deception"* — with Hume's *Essay on Miracles* named.
**Disbelief enters the encyclopedia as the thing being refuted**: Hume and
Gibbon appear in the 1797 apparatus as opponents, not as topics.

### Disbelief gets no article of its own until 1860

| | 1771 | 1797 | 1823 | 1842 | 1860 |
|---|---:|---:|---:|---:|---:|
| ATHEISM | · | 47 | 47 | · | · |
| ATHEIST | 327 | 2,215 | 2,216 | 551 | 865 |
| DEISM | 57 | 780 | 780 | 776 | 642 |
| INFIDELITY | · | 7,670 | 11,330 | 11,366 | · |
| **SCEPTICISM** | 324 | 82 | 82 | · | **39,676** |

ATHEISM is a 47-character stub for fifty years. INFIDELITY's 11k is an article
about *curing* unbelief (diff: *"a psychological and spiritual framework for
achieving belief… a structured soliloquy to guide belief formation"*). Then the
8th edition gives SCEPTICISM a 39,676-char philosophical treatise defining it
as *"that negative species of philosophy which… pronounces philosophy false and
truth impossible."* Doubt finally becomes a position with a history rather than
a moral failing.

By 1842–60 the apologetic treatises collapse — RELIGION 120k → 1k, POLYTHEISM
95k → 1k, PROVIDENCE 49k → 23.8k → gone. THEOLOGY 7th→8th brings in
**Schleiermacher, Hagenbach, Abelard**: German critical theology arriving in a
Scottish encyclopedia. The 8th edition stops arguing and starts describing.

### World religions

- **Islam** — the best-covered non-Christian religion and present from the
  start: MAHOMETANS 112k in 1771, then MAHOMET 34k from 1778, ALCORAN
  270 → 32k, with CALIPH/MOSQUE/MUSSULMAN stable across all eight editions.
- **Hinduism** — arrives with empire, nothing before 1797, then HINDOSTAN 110k
  + HINDOOS 71k at once, reaching **HINDUSTAN 690k by 1842**. Tracks East India
  Company consolidation, not theological interest.
- **Judaism** — volatile: JEW 102k (1778) → 4k (1797–1823) → JEWS 132–140k
  (1842–60), over a stable PHARISEES/SADDUCEES/TALMUD/SYNAGOGUE apparatus.
- **Buddhism** — **a 30-character stub (FOHI) for seventy years, then 63k in
  1860** (GOTAMA BUDDHA 51,315 + BUDDHA 12,153). Before that it exists only as
  three unconnected curiosities — FOHI (China), LAMA (Tibet, 9k from 1797),
  TALAPOINS (Siam, 2k) — never recognised as one religion. The 1860 article
  says so itself: *"from other sources of information more recently opened
  up."* The encyclopedia is documenting the arrival of a European scholarly
  category (Burnouf and after), not merely a topic.
- **Scale check** — DRUIDS gets 52k from 1797, more in any one edition than
  Buddhism received across the first seven combined.

### Method notes

**PROVIDENCE is a same-name trap.** The diff reads *"completely rewritten to
describe the city of Providence, Rhode Island"* — dramatic and wrong. The
lineage conflates a ~50k theological article with a small gazetteer stub that
coexisted from the 3rd edition. What actually happened: the theological article
shrank to 23.8k (7th) then vanished (8th), leaving only the town at 4,350
chars. An article that died and left its headword behind, not a rewrite.
Check `ambiguous_in` before reading any dramatic diff.

**Headword re-spelling breaks lineages at the 1823→1842 boundary** —
HINDOSTAN→HINDUSTAN, BRAMINS→BRAHMINS, JEW→JEWS, all cleanly edition-disjoint.
The variant merger missed every one because those articles were *also*
rewritten, so content overlap fell below the gate: **a re-spelled AND rewritten
topic looks like a death plus a birth.** This inflates the 7th edition's NEW_IN
and DROPPED_AFTER counts, and would make "Hinduism disappears in 1842" a pure
artifact.

The same blind spot touches the OCR adjudication (Finding 4): the 7th-edition
OCR contains HINDUSTAN, not HINDOSTAN, so a re-spelling reads as a genuine
omission. Up to 235 of the 695 "omissions" could be re-spellings. **But a
control across all editions shows the rate is uniform background, not
EB.15-specific:**

| edition | gaps | with a near-spelling twin present |
|---|---:|---:|
| 2nd | 886 | 26.0% |
| 3rd | 578 | 40.1% |
| 4th | 421 | **50.1%** |
| 5th | 374 | 36.6% |
| 6th | 247 | 34.8% |
| 7th | 967 | 33.1% |

So the relative comparison in Finding 1 stands; only absolute counts deflate.
State the 7th edition's drop as **~450–500 headwords, not ~700**.

## Finding 10 — the re-spelling pass, and a better filter than string similarity

Finding 9 showed the variant merger was blind to headwords that were re-spelled
*and* rewritten (HINDOSTAN→HINDUSTAN), because the content-agreement gate
excluded them. Re-running without that gate gives 3,705 new candidates.

**The first 100, adjudicated unfiltered, came back 49% merge.** The content
gate had been doing real work: without it the candidate pool floods with
WATER/WALTER, SHEEP/SHEE, TEA/TEZA, MEAL/MEDAL, POULTICE/POLICE. Adjudicating
all 30 chunks would have spent most of the budget rejecting noise.

Using those 100 labels as a validation set to find a better filter:

| filter | n | precision |
|---|---:|---:|
| all candidates | 100 | 49.0% |
| edition-span hand-off | 64 | 57.8% |
| union of spans contiguous | 66 | 56.1% |
| string ratio ≥ 0.94 | 18 | 83.3% |
| **min(both sides) ≥ 5,000 chars** | 30 | **90.0%** |
| min(both sides) ≥ 20,000 chars | 22 | 95.5% |

My structural hypothesis was wrong: edition-span complementarity barely helps.
**Article substantiality is the strongest signal.** Junk pairs almost always
match a large article against a small one; two substantial articles with
near-identical headwords that never co-occur are nearly always one topic
re-spelled. It also keeps HINDOSTAN/HINDUSTAN, which a string-ratio filter
would drop (ratio 0.889, below any useful threshold).

Re-scoped on `min ≥ 5,000 OR ratio ≥ 0.94`: **557 items instead of 2,954**, an
80% reduction. Adjudicated in 6 sequential chunks at **90.1% precision** —
exactly as the validation predicted.

Result: **551 re-spelling merges added** (total 1,761,
`variant_merge_final_v2.json` → `lineages_v4.jsonl`). Recovered pairs include
PENSILVANIA/PENSVLVANIA, KIRKCUDBRIGHT/KIRCUDBRIGHT, DUNBARTON/DUMBARTON,
MARSEILLES/MARSEILLE, PEKIN/PEKING, BALBEC/BAALBEC, MUSIC/MUSICK,
ARITHMETIC/ARITHMETICK. **HINDOSTAN and HINDUSTAN are now one lineage spanning
the 3rd–8th editions, peak 690,358 chars** — so Hinduism is traceable
1797–1860 as a continuous topic instead of a death and a birth.

Rejections show the adjudicator using real evidence: it separated
SHUMSABAD/SHUMSHABAD and NUSSEERABAD/NUSSERABAD by *latitude*, and
AUGSBURG/AUGSTBURG by river (Lech vs Zschopau).

**Aggregate effect: none.** Gap rates are unchanged (EB.15 9.9% → 10.0%). As
with Finding 8, this pass repairs specific lineages that matter for reading
individual topics; it does not move the corpus-level measurements.

~1,700 candidates below the filter threshold remain unadjudicated. Given the
49% base rate down there, they are not worth the tokens unless a specific topic
turns out to be broken.

## Finding 11 — the encyclopedia tracks the European discovery of the world, one edition behind

_2026-08-01. Built on the new layers: `tags` (entity_type=place births),
`eb_evidence.py mentions` (term trajectories), the diff layer's
`authorities_added`, and `lineage_health` screening._

### The Cook test

Cook's Endeavour reached home in July 1771 — the year the 1st edition
completed. The corpus shows the information boundary precisely:

| term (articles containing it) | 1771 | 1778–83 | 1788–97 |
|---|---:|---:|---:|
| Otaheite | 0 | 7 | — |
| New Zealand | 0 | 17 | — |
| Captain Cook | 0 | 37 | — |
| Botany Bay | 0 | 0 | 6 |
| Sandwich Islands | 0 | 0 | 14 |
| New South Wales | 0 | 0 | 13 |

The 1st edition's only two "New Holland" mentions are Dutch-cartography
residue (a landmark in AMSTERDAM, a landmass in PNEUMATICS' monsoon
theory). The 2nd edition absorbs Cook's first two voyages; the third
voyage (Sandwich Islands, 1778) and the First Fleet (1788) arrive in the
3rd. **Knowledge lag ≈ one edition — years to a decade.**

The same clock ticks all century, in mention counts per edition:
Mungo Park enters the 4th (travels published 1799); Burckhardt,
Clapperton, Flinders, and Timbuctoo (Laing 1826, Caillié 1828) all enter
the 7th; Barth, and Livingstone enter the 8th. The AFRICA article's own
diff records name the arc: Bruce added 1st→2nd, the abolition debate
(Clarkson, Wadström) 3rd→4th, Rennell/Park/Hornemann 6th→7th,
"Dr Barth, Mr Livingston, Krapf and Rebmann" 7th→8th. `authorities_added`
is an exploration-reception index we already had.

### Nomenclature crossovers date the consolidation of knowledge

| mentions | 1st | 2nd | 3rd | 4th | 5th | 6th | 7th | 8th |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Otaheite | 0 | 6 | 64 | 101 | 104 | 113 | 69 | 33 |
| Tahiti | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 56 |
| New Holland | 2 | 11 | 62 | 127 | 130 | 135 | 405 | 253 |
| Australia | 0 | 1 | 0 | 2 | 1 | 2 | 72 | **692** |

Both crossovers land in the 7th→8th transition (1842→1860). AUSTRALIA
as a lineage exists *only* in the 8th edition (238,812 chars), while NEW
HOLLAND sits inside a dirty conflated HOLLAND lineage — the Terra
Australis → New Holland → Australia chain is a triple rename the
alignment layer cannot follow. **Any birth/death claim about Pacific
geography must run `lineage_health` first**; this is the HINDOSTAN trap
at continental scale.

### The 7th edition redraws the political map

Place-lineage births (first edition present, entity_type=place): the 7th
edition adds **5,305** place lineages — more than any edition since the
1st — and the substantial ones (≥5k chars) are not filler but the new
world order of 1842: UNITED STATES (225k), BRAZIL, COLOMBIA, BOLIVIA
(the post-independence republics), AFGHANISTAN, PUNJAB, SINDE (the
British-Indian frontier in the year of the First Afghan War), POLYNESIA
(158k — the Pacific synthesized into a region), OREGON TERRITORY, NATAL,
POLAR SEAS. Caveat: the raw birth count is inflated by alignment residue
(ZEALAND,NEW born beside NEW ZEALAND; PERTH-SHIRE beside PERTHSHIRE) —
the list is read-after-screening, not a statistic to quote bare.

### Peoples: the category arrives before the sympathy

- **ETHNOLOGY**: zero mentions of the word in any edition through 1842,
  then 87 mentions and a clean 106,965-char treatise in the 8th. Like
  Buddhism (Finding 9), the discipline arrives as a European scholarly
  category, fully formed, between 1842 and 1860.
- The describing vocabulary shifts underneath: "savages" peaks in the
  3rd–6th editions (317–330 mentions) and falls 45% by the 8th (171),
  while "aborigines" rises monotonically (1 → 138). PHILOLOGY
  quadruples 7th→8th (78 → 336) — comparative philology is the 8th
  edition's instrument for organising peoples.

### Instrument caveats

- Mention counts collide on surnames: Livingstone's pre-8th counts are
  other Livingstones; "Cook", "Banks", "Park", "Bruce" all need
  qualified forms ("Captain Cook", "Mungo Park").
- Term presence ≠ knowledge (1771's New Holland proves the point);
  read the hit contexts before claiming an information event.
- `tags` mis-labels exist (ROMAN HISTORY tagged place); screen top lists.

## Finding 12 — the vocabulary dates its own revolutions

_2026-08-01. `scripts/vocab_change.py`: one streaming pass, per-edition
unigram rates, first/last attestation, weighted log-odds movers
(Monroe-style Dirichlet prior), plus a curated phrase list. Five CSVs._

### The chemical revolution happens between the 3rd and 4th editions

| phrase mentions | 1st | 2nd | 3rd | 4th | 5th | 6th | 7th | 8th |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| phlogiston | 166 | 464 | **1,186** | 127 | 125 | 127 | 52 | 31 |
| oxygen | 0 | 0 | 97 | **1,410** | 1,392 | 1,425 | 1,404 | 1,592 |
| caloric | 0 | 0 | 11 | 447 | 418 | 417 | 195 | 120 |

The 3rd edition (1788–97) is peak phlogiston *and* the edition where
Lavoisier's nomenclature enters (oxygen, hydrogen, sulphate, carbonate,
muriate, alumina all first attested there) — both paradigms in one set of
volumes. The 4th (1810) flips wholesale. Priestley's "dephlogisticated"
enters in the 2nd and dies with the theory: a word whose entire life
cycle the corpus contains. Phlogiston's mover score is the corpus's most
negative content word (z = −39.8, rate 829 → 46 per 10M).

### First attestations date arrivals across every domain

POPULATION (2nd ed — the statistical object, pre-Malthus),
CIVILIZATION (2nd — the word itself a 1760s coinage), INSURRECTION
(2nd — the American war), NAPOLEON/BONAPARTE and CUVIER (4th), RAILWAY
(5th, the wagonway sense: 2 mentions; then 385 in the 7th and 1,474 in
the 8th), GEOLOGY (4th: 68 → 8th: 409), PHOTOGRAPHY, CHLOROFORM,
ELECTRIC TELEGRAPH, ETHNOLOGY (all 8th). Vaccination overtakes
inoculation exactly at the 4th edition (Jenner 1798). POLITICAL ECONOMY:
4 mentions in the 2nd (Smith 1776), institutionalised by the 7th (182).
PHRENOLOGY: zero until the 7th (70) — the 1840s vogue, on time.

**The great negative result: "natural selection" appears 0 times in the
8th edition (1853–60), and "transmutation of species" once.** The Origin
(1859) missed the boat by the width of a fascicle. "Scientist" is also
absent corpus-wide (coined 1833, not yet adopted); the 7th–8th editions
say "scientific men" and "exact sciences" instead — both first attested
in the 7th, the vocabulary of professionalisation without the word.

### The encyclopedia stops talking to the reader

The strongest function-word movers are a voice change. Falling:
YOU (6,339 → 2,725 per 10M), HATH (2,607 → 488), UPON, LIKEWISE, and the
imperative-recipe lexicon (PUT, MAKE, OUNCES, LIQUOR, PATIENT). Rising:
WAS, BEEN, PERIOD, SYSTEM, IMPORTANT, RESULTS, GOVERNMENT, POPULATION,
BRITISH, MILES. The 1771 encyclopedia addressed a reader performing
tasks (the artisan's manual voice); the 1860 one narrates an
impersonal past and measures a governed world. This is Finding 1's
stub-to-treatise shift visible inside the sentences.

### The dropout list is the Linnaean die-off again

Top dropouts by volume: botanical Latin (PETALED, TETRANDRIA, GERMEN,
DRUPA, LOCULARIS, VALVIS — last attested 6th–7th), old pharmacy/medicine
(TINCTURA, FEBRIS, PURGES), pre-Lavoisier chemistry (VITRIOLATED,
NITROUS as a rate-faller), and old orthography as a clean class:
MUSICK (last 5th), ABOVEMENTIONED (6th), CONTROUL and BRASIL (7th).
The same editorial event Findings 1 and 4 measured — the 7th edition
shedding the Linnaean apparatus — shows up here as vocabulary death.

### Instrument caveats

- The newcomer/dropout lists carry identifiable junk classes: reference
  abbreviations (VOLS, POP, LBS, CHEM — the gazetteer-statistical
  apparatus itself, arguably a finding), transliterated Greek (THETA,
  RHO), math-notation OCR (FRAC, COS, SIN top the risers), French
  quotation residue (LES), and citation truncations (KIRW[an],
  BROCH[ant]). Filter by eye, not threshold; the junk is informative
  about the corpus's changing *apparatus* even when it isn't a word.
- Rates are per-10M-token; the 1st edition is 1.9M tokens against the
  8th's 16.8M, so 1st-edition rates are noisy — require raw counts too.
- Case-folding merges proper nouns with common words (SIN the function
  vs sin); check before quoting a mover.

## Outputs

- `analysis/xref_network_summary.csv` — per-edition network statistics
- `analysis/xref_hubs_by_edition.csv` — top 25 hubs per edition, with share
- `analysis/xref_hub_trajectories.csv` — rank and share per topic per edition
- `analysis/xref_hub_movers.csv` — early-vs-late share deltas
- `gap_queue_EB15.json` — 996-item repair queue with neighbour evidence
- `diff_manifest.jsonl` — 27,288 transitions needing a semantic diff, with
  token estimates and chunking flags (the Nibi batch input)
- `britannica.duckdb` — the analytical store (gitignored; rebuild ~4 min
  with text+FTS via `build_store.py --lineages lineages_v4.jsonl`, or
  `--no-text` for the 10s metadata-only build)
- `analysis/roster_religion.json` — 7,432-lineage religion roster with
  per-modality evidence and health verdicts (`build_domain_roster.py`)
- `tags.jsonl` / `tags` table — domain + entity_type for all 40,209
  lineages (Nibi job 18930670; `build_tag_payload.py` + `scripts/nibi/`)
- `analysis/vocab_*.csv` — vocabulary change layer (`vocab_change.py`)
- `analysis/world_*.csv` — world-knowledge metrics (`world_knowledge.py`)
- `analysis/REPORT_PROTOCOL.md` — citation rules + the Finding 9
  rediscovery eval; `analysis/overlays/` — curated dates/authorship
