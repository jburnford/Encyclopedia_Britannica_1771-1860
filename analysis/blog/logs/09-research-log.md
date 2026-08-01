# Research log — Post 09, "Strata" (deep time), written live 2026-08-01

*Labels: [corpus]; [parametric]; [background]. Topic chosen by the model
(user delegated): the age of the earth, because the eight editions
bracket Hutton (1788–95), Cuvier, Lyell (1830–33, between 6th and 7th),
and Vestiges (1844, between 7th and 8th), and the question "when did the
Flood stop being geology?" has a checkable answer per edition.*

**Step 1 — structural survey** [corpus]:
- DELUGE: 634 chars (1771) → 28,244 (2nd) → **136,185 (3rd)** → held to
  6th → 101,353/101,439 (7th/8th; near-identical = reprint)
- CREATION: 186 → 31,401 (3rd) → 24,313 (7th) → **617 (8th)** — the
  treatise dies between 1842 and 1860
- EARTH: 97,147 (2nd) → 216,287 (3rd) → 315 chars from 4th on — the
  cosmogony treatise dies in 1810
- CHRONOLOGY: grows monotonically, 68,720 (2nd) → 280,799 (8th)
- GEOLOGY lineage is BROKEN as data: the 4th-ed record (788,475 chars)
  opens with geography text — a weld or misassignment; **not used for
  size claims** (instrument honesty, narrated in essay). The 7th-ed
  record is genuine and 178 chars; the 8th-ed 195-char record is a
  contributor-credit fragment (parse artifact).

**Step 2 — vocabulary** [corpus]: "Mosaic account" 0→23 (3rd) →7 (8th);
"6000 years" 5→2; "age of the world" 19–22 (3rd–6th) →9; Lyell 0×6 then
37/77; Werner 4→225 (7th!) →59; "millions of years" ≤3 per edition until
5 in the 8th. Hutton counts NOT used: polluted by Charles Hutton the
mathematician [flagged].

**Step 3 — reads** [corpus, all verbatim]:
- DELUGE 1771 (complete, 634 chars): natural-cause attempts "have only
  tended to discredit philosophy, and to render their authors
  ridiculous."
- DELUGE 3rd: same opening, now heading a 136k treatise (myths as
  distorted memories of Noah — corroborated by diff verdict 4th→5th... 
  transitions; diffs read).
- GEOLOGY 7th (complete, 178 chars): "The rapidly progressive state of
  this science has induced us to defer the consideration of it till we
  reach the head of MINERALOGY."
- MINERALOGICAL SCIENCE 8th (1,227,470 chars): reader should "look upon
  single beds of shale… as the possible representative of a century or
  two, and upon small groups of beds as the product of thousands, or
  perhaps even millions of years."
- DISSERTATION FIFTH 8th: earth-cooling calculation, "it would take
  millions of years even to reduce it by one half" (contra Buffon).
- DELUGE 8th: 'geolog*' hits 0 in the 6th-ed text, 8 in the 8th-ed text;
  the 8th still argues "remarkable geological facts which place it
  beyond a doubt, not only that that event did happen, but that the
  deluge was universal." Diluvialism with updated vocabulary,
  unchanged verdict. [Background: Buckland's retreat from diluvialism,
  1830s.]
- CREATION 8th (617 chars): definitional stub; diff 7th→8th confirms
  "deferring substantive discussion to specialized articles."
- JOGUES 8th: Hindu cosmology's "fourteen millions of years" — deep time
  admitted freely when it is someone else's.

**Diff-layer corroboration** [corpus, LLM layer]: DELUGE 1st→2nd "from
theological affirmation of the deluge as miraculous to a scientific
inquiry"; 4th→5th "shifted... to a mythological and theological argument
for its universal historicity"; 6th→7th "to geological and empirical
evidence for a universal flood" — the article ARMS itself with geology
rather than yielding to it.

**Step 4 — THE REPAIR (user asked "can you fix the data?", same day).**
Diagnosis [corpus]: triple weld in vol 9 of EB.9/EB.10/EB.11 —
GEOGRAPHICAL MILE record carries GEOGRAPHY's opening ("1Definition.
GEOGRAPHY is that part of knowledge…"); the 785–788k "GEOLOGY" record is
GEOGRAPHY's continuation (resumes mid-word across the page break:
"…some consi|[si]derable parts of the earth") + the true GEOLOGY
treatise from the spaced-caps heading "G E O L O G Y. INTRODUCTION." at
offset ~308–313k. No separate GEOGRAPHY record existed in these
editions. Fix: `scripts/repair_geog_geol_weld.py` (house pattern of
split_suppl_welds.py + one splice across the OCR duplication; page
ranges apportioned by offset, flagged estimated; originals backed up to
repair_archive/geogeol_backup/). Result per edition: MILE 135 chars,
GEOGRAPHY ~310–314k, GEOLOGY ~475–476k. 212 diffs.jsonl refs remapped
(+1 past the insertion). lineages_v4.jsonl and britannica.duckdb
rebuilt. **The repair answered this log's open question**: the 4th–6th
editions carried a ~476k Wernerian GEOLOGY treatise ("This science has
been called by Werner, GEOGNOSY") — consistent with Werner's 83–85
mentions in exactly those editions — so the 1842 deferral withdrew a
standing treatise rather than awaiting a first one. Essay updated
(LUXURY-style: the earlier uncertainty left visible, then resolved).

**Form decision (rule 6):** the finding is that the 1860 edition
contains beds of different epistemic ages — so the essay is written as a
stratigraphy of one edition, with the DELUGE/MINERALOGICAL SCIENCE
contact as the unconformity. Aphorism budget: one (the alphabet line).
Narrated uncertainty (rule 4): the broken GEOLOGY lineage — what the
4th–6th editions did with geology between the death of EARTH and the
1842 deferral is left explicitly open pending lineage repair. First
person: Step 1's broken-record discovery and the Hutton exclusion.
