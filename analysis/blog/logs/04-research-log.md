# Research log — Post 04, "Basel Only Excepted" (democracy)

*Reconstructed 2026-08-01 from the working session, step by step. Each step
records the action, what came back, and the decision it triggered. Claims
carry an epistemic label:*

- **[corpus]** — read or counted directly from the aligned corpus, verbatim
- **[parametric]** — from the model's trained knowledge, unverified at time of use
- **[parametric→verified]** — recognised from training, later confirmed externally
- **[background]** — standard historical context (dates of Reform Acts, etc.),
  uncontroversial but not from the corpus

---

## Phase 1 — framing (no tools)

**Step 0.** Prompt: "how does the Encyclopedia deal with democracy?" with the
1771–1860 revolutionary chronology. Query plan formed *from parametric
knowledge*: the promising headwords would be DEMOCRACY, REPUBLIC, GOVERNMENT,
SUFFRAGE, BALLOT, REFORM, CHARTISM, PARLIAMENT, ARISTOCRACY; the promising
words would include democratic/republican/jacobin/"rights of man"/"universal
suffrage." **This expansion step is pure prior knowledge** — a model that had
not read heavily in the period could not have proposed CHARTISM's absence as
a thing to test. Risk noted: the same priors could bias what gets looked for;
mitigation is that every hypothesis goes to the corpus before it goes to the
page.

## Phase 2 — structural survey (2 queries)

**Step 1.** `lineage_health` on the nine headwords → char trajectories.
Surprises, all **[corpus]**:
- DEMOCRACY: 258 → 561 chars across all eight editions — never becomes an article
- SUFFRAGE: frozen at ~136 chars, 1st through 7th editions
- GOVERNMENT: ~1,800 chars for six editions, then 96,277 in the 7th
- BALLOT (12,247) and REFORM (74,831) exist only in the 8th
- CHARTISM: no lineage at all
- Health flags logged: REPUBLIC dirty (ambiguity), GOVERNMENT dirty,
  PARLIAMENT dirty, REFORM caution — all treated as read-before-quoting

**Step 2.** `eb_evidence mentions` on ten political terms → the
words-vs-headwords contrast **[corpus]**: democracy 5→133, democratic 0→158,
republican 2→385, jacobin 0 until 3rd ed, chartist 0 until 8th (7). The
post's thesis (concept saturates prose, headword stays frozen) emerged
*here*, from the gap between Step 1 and Step 2.

## Phase 3 — reading the texts (2 queries)

**Step 3.** Full text of DEMOCRACY in 1st/6th/8th + SUFFRAGE 1st + openings
of REFORM/BALLOT/GOVERNMENT (8th/8th/7th). Findings, all **[corpus]**:
- 1771 text complete ("Basil only excepted") — quoted verbatim in post
- 1823 text: the United States praise sentence + "See GOVERNMENT, SUPPLEMENT"
- 8th-ed text: same but "best and wisest" → "best the world has seen"
- REFORM 8th opens "REFORM, PARLIAMENTARY. See PARLIAMENT." then runs into
  REFORMATION text → **trap identified**: the 74,831-char "REFORM article"
  is a parse weld, not a reform article. Disclosed in the post's evidence
  note instead of being cited as a finding.
- GOVERNMENT 7th opens: "The question with respect to Government is a
  question about the adaptation of means to an end."

**⚑ Step 3a — THE MILL MOMENT.** On reading that opening sentence, it was
recognised **from training** as the first line of James Mill's *Essay on
Government*, corroborated by the 1823 DEMOCRACY entry's pointer to
"GOVERNMENT, SUPPLEMENT" (the essay's known venue). **At the time of
writing the post this was [parametric]** — no web search was run, no corpus
signature checked. The draft hedged it ("long attributed to James Mill…
rests on long-standing scholarship, not on the corpus") but the hedge was
itself written from memory. *This is the step the user asked about, and the
honest answer is: training knowledge, checked nowhere at the time.*

**Step 4.** DEMOCRACY in 2nd/4th/5th (dating the 1823 rewrite — text
unchanged 1771–1815 **[corpus]**); GOVERNMENT 8th opening (historical-
organic framing **[corpus]**); semantic-diff verdicts for GOVERNMENT and
PARLIAMENT 7th→8th (substantial_revision; reframings quoted in post as
corroboration **[corpus, LLM-layer]** — the diff layer is itself
model-generated, used here only to corroborate a shift already visible in
the openings).

## Phase 4 — writing (no tools)

**Step 5.** Post drafted. Claim audit at drafting time:
- All quotations: **[corpus]**, from Steps 3–4 verbatim
- All counts and char sizes: **[corpus]**, Steps 1–2
- Macaulay's 1829 critique of Mill; Reform Act dates; Holy Alliance; Era of
  Good Feelings; Chartism's chronology: **[background]**
- Mill authorship: **[parametric]**, hedged
- Cicero *vindex tacitae libertatis*: **[corpus]** (BALLOT text), Latin
  normalised from OCR "tacite"

## Phase 5 — post-hoc verification (this session, after user challenge)

**Step 6.** User asked when the Mill identification happened and whether it
was checked. It hadn't been. User independently ran the question past
Gemini, which agreed — **noted: model-model agreement is NOT verification;
two models trained on the same library are one witness, not two.**

**Step 7.** Web search → Online Library of Liberty, *The Political Writings
of James Mill*: Supplement vol. 4, pp. 491–505, Sept. 1820; and the detail
that Mill's Supplement articles carry the token signature **"(F. F.)"**.
Mill attribution now **[parametric→verified]**.

**Step 8.** The (F. F.) detail sent us back to the corpus: the Supplement's
own GOVERNMENT text (EB.12, 92,378 chars) **ends with "(F. F.)"** — and
with the essay's famous closing sentence about the middle rank. Attribution
upgraded to **[corpus]**: the strongest class available. Bonus finding: the
7th-edition GOVERNMENT record's *tail* is welded foreign matter (a
bibliography of Septuagint editions), so its 96,277-char count is
contaminated; the clean essay is the Supplement's 92,378. **Post corrected**
(both versions): char figure re-anchored to the Supplement, evidence note
rewritten, and a sourced row added to `analysis/overlays/authorship.csv`.

---

## Lessons encoded

1. **The highest-risk, highest-value step was parametric recognition** (3a).
   It produced the post's best paragraph and its only unverified claim —
   simultaneously. The Jacob-comparison holds: a small model would never
   have made the leap; a frontier model must be audited when it does.
2. **Verification order that worked**: parametric recognition → external
   scholarship → *return to the corpus for physical evidence*. The last step
   is the one that upgrades an attribution from "cited" to "shown," and it
   also caught a data defect (the welded tail) nothing else would have found.
3. **Model agreement (Gemini, Claude) is one witness, not two.**
4. This log was reconstructed after the fact from a live session. Going
   forward, the log is written *as the research happens* — see the protocol
   amendment of this date.
