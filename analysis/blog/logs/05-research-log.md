# Research log — Post 05, "A Thousand Times Guiltier" (slavery)

*Written live during research, 2026-08-01, per the protocol amendment.
Labels: [corpus] read/counted directly; [parametric] trained knowledge,
unverified; [parametric→verified] confirmed externally; [background]
uncontroversial context.*

---

**Step 0 — topic choice (no tools).** Prompt gave full freedom. Slavery
chosen because (a) the eight editions bracket Somerset (1772) → 1807 act →
1833 emancipation → the American crisis, so the corpus's time axis has
maximum leverage; (b) an existing diff-layer signal (SLAVERY 6th→7th:
"historical account of British abolition… compensation, and
post-emancipation governance") promised the 7th edition would repay
reading; (c) it adjoins the user's own research field (compensation
records). Choice driven by **[background]** chronology + one **[corpus]**
signal already in FINDINGS.

**Step 1 — structural survey.** `lineage_health` on SLAVERY, SLAVE TRADE,
NEGRO, NEGROES, ABOLITION, EMANCIPATION, WEST INDIES, WILBERFORCE,
CLARKSON, GUINEA. All **[corpus]**:
- SLAVERY: **no article in 1st or 2nd editions**; born 3rd ed at 79,615
  chars; ~stable size to 8th (76,019)
- NEGRO: 27,415 (3rd) stable → 12,258 (7th) → 1,261 (8th); DIRTY flag,
  ambiguity in 7th/8th — later confirmed critical (the 8th-ed records are
  rivers)
- EMANCIPATION: frozen ~1,224 chars across all eight editions
- WILBERFORCE: article only from 7th (d. 1833); CLARKSON only 8th (366)
- GUINEA: 83,653 (3rd) → 6,100 (7th); DIRTY (coin/region conflation) —
  **excluded from the post as unquotable without repair**
- Health flags on ABOLITION/WEST INDIES → not used for size claims

**Step 2 — word trajectories.** `mentions`, all **[corpus]**: the phrase
"slave trade" is absent from 1st AND 2nd editions (0,0), then
9,8,9,10,46,71; "slavery" 9→396; emancipation 6→166; Wilberforce
0,0,1,21…; "middle passage" nearly absent throughout (peak 6).

**Step 3 — reading the texts.** All **[corpus]**, quoted verbatim in post:
- SLAVERY 3rd/7th/8th share an identical opening ("SLAVERY is a word, of
  which though generally understood…" + the "excellent moral writer"
  definition). ⚑ **Parametric recognition: the unnamed moralist's
  definition is William Paley's** (Principles of Moral and Political
  Philosophy, 1785). At recognition time: [parametric].
- EMANCIPATION 1st = Roman law (patria potestas), confirming the frozen
  pattern; Step 6 confirmed the 8th-ed text is still organised around
  emancipatio.
- NEGRO 3rd ed: the racist catalogue confirmed verbatim ("…ugliness, and
  irregularity of shape…"; "Vices the most notorious seem to be the
  portion of this unhappy race…").
- NEGRO 8th ed (largest record): Rio Negro, Patagonia — a river.
- SLAVE 1st ed (1,179 chars): slavery covered ONLY as biblical/Roman
  antiquity (curse of Canaan, Roman manumission) — no Atlantic trade at
  all in 1771.
- Semantic diffs corroborate: NEGRO 6th→7th "biological determinist →
  socio-historical… products of slavery and environment"; NEGRO 7th→8th
  "rewrite… to geographical description of a river"; SLAVERY 6th→7th the
  abolition-history reframing. **[corpus, LLM-layer]** — used as
  corroboration only; primary evidence is the read text.

**Step 4 — targeted passages in 7th-ed SLAVERY.** String-search for
compensation/1807/1834/apprentice, all **[corpus]**:
- the "twenty millions sterling" passage with the editorial judgment
  "…the nation was a thousand times guiltier than the planter" → post
  title
- 1807 parliamentary narrative with division numbers
- the apprenticeship debate; the international treaty campaign (Denmark,
  Sardinia 1834, Prussia's "reluctance")
- the sardonic "beginning to think dangerously, (that is, justly,)" on
  West-Indian assemblies

**Step 5 — the 8th-edition NEGRO check (ambiguity flag follow-up).** All
EB.16 records with base headword NEGRO*: NEGROES (35 chars), NEGRO (1,261 —
Rio Negro, Patagonia), NEGRO (691 — Rio Negro, Amazon tributary), NEGROS
(993 — geographic). **The human-variety article does not exist in 1860.**
ETHNOLOGY's 107k treatise mentions "negro" 27 times → the topic migrated
from a dictionary headword to a chapter of the new science. **[corpus]**

**Step 6 — Paley verification.** Web search → Yale GLC excerpt of Paley's
*Principles* (1785) confirms the definition verbatim. Upgraded to
**[parametric→verified]**. (Protocol note: first search phrasing failed;
the hit came via Paley + happiness-of-inferiors context.)

**Claims audit at drafting:**
- All quotations [corpus]; Paley attribution [parametric→verified]
- Somerset 1772, 1807 act, 1833 act + £20M + apprenticeship, Wilberforce
  d. 1833, Uncle Tom era: [background]
- NOT claimed: anything from GUINEA (dirty), anything from ABOLITION/WEST
  INDIES sizes (ambiguity), "slave trade absent from 2nd ed" is phrased as
  the *phrase* being absent, not the subject (the 2nd-ed SLAVE entry and
  'slavery' word-count show the subject present in the antiquarian frame)

**Traps caught this session:** the NEGRO 8th-ed "collapse to 1,261 chars"
would read as a quiet shrinkage in any mechanical trend; it is actually a
*replacement* — race article gone, rivers remaining. The ambiguity flag
raised in Step 1 is what forced the Step 5 check.
