# Report protocol: rules for an LLM-written report from this corpus

_2026-08-01. The operating rules for any agent (or person) writing a
thematic report — first target: changing perspectives on religion,
1771–1860. The premise: a *plausible* report is easy and worthless; a
*defensible* one requires recall you can measure, distrust you've
automated, and claims a historian can falsify in one click._

## Scope framing (non-negotiable)

The corpus is one source. The report is about changing perspectives **in
the Encyclopaedia Britannica** — an Edinburgh publication, broadly
Church-of-Scotland in milieu, written against the French Encyclopédie —
not "European perspectives" generally. Every generalisation beyond the
corpus must be marked as background (see claim labels).

## Retrieval: start from the roster, never from memory of headwords

1. `analysis/roster_religion.json` is the topic universe: 7,432 lineages,
   each with its inclusion evidence (which of five modalities found it)
   and health verdict. Core tier (4,875) first; candidate tier is
   recall-insurance; `mention_only` items are treatises where religion is
   a thread, not the subject.
2. Anything not in the roster: FTS the store (`article_text` +
   `fts_main_article_text`) before concluding it doesn't exist. Absence
   of evidence requires a search, not a recollection.
3. The `tags` table gives domain/entity_type for all 40,209 lineages.
   `religion_relevant` over-fires on bishopric towns — recall aid, not
   gospel.

## Trust: no lineage is cited unhealthy

Run `scripts/lineage_health.py <topic>` before citing.

- **dirty** → read the underlying records before any per-edition claim.
  `ambiguity` = the PROVIDENCE trap (same headword, different topics);
  `weld` = text exists inside another record (OLYMPIC GAMES).
- **caution** → cite with the listed caveat. A `char_cliff` is either the
  finding itself or a conflation — look first.
- EB.15 gaps: `clean_gap` (OCR-adjudicated absent) may be read as
  editorial omission; `in_ocr` means the parser lost it — absence claims
  are FALSE; conflicts (SCEPTICISM) must be reported as conflicts.

## Evidence rules

1. **Every claim cites an article version**: edition + ref + NLS page
   link. Versions are the time-stamped facts; lineages are narrative
   scaffolding.
2. **Quotations only through** `eb_evidence.py quote` — exit 0 or the
   quote does not appear in the report. No quoting from memory, from the
   diff summaries, or from "approximately what it says."
3. **Trend claims need a corpus baseline.** The historicisation tic
   (FINDINGS Finding 7) is the standing warning: reframings invoking
   history ran 34–44% in *every* transition, so the "pattern" was
   sampling bias. Before claiming "X rises," compute the base rate.
4. **Dating**: METS dates are edition-level. The 3rd edition spans
   1788–97; do not hang a pre/post-1793 argument on a volume date unless
   `analysis/overlays/volume_dates.csv` has a sourced row for it.
5. **Authorship**: perspective change is often contributor change. If
   `analysis/overlays/authorship.csv` has no sourced row, the report says
   "the article" changed, never "the Britannica changed its mind" —
   and NEVER names a contributor from parametric memory.
6. **Claim labels**: every sentence in the report is one of
   - `[source]` — grounded in a cited article version, or
   - `[background]` — the model's own historical knowledge, used for
     context and clearly marked.
   Mixing them silently is the failure mode that makes reports
   unreviewable.
7. **Diff layer**: `verdict` and `authorities_added` are safe to
   aggregate; `summary`/`reframing` are evidence to read, never to
   keyword-count. For light revisions, run
   `eb_evidence.py worddiff` — the quiet edits (MIRACLES 1842:
   "lying wonders of the romish church" → "pretended miracles of the
   church of rome") live below both the Jaccard verdict and the LLM
   summary.

## Tools

| task | command |
|---|---|
| topic health | `python3 scripts/lineage_health.py TOPIC` |
| read a version, by section | `python3 scripts/eb_evidence.py article TOPIC --eb EB.5 [--section N]` |
| verify a quotation | `python3 scripts/eb_evidence.py quote "..." TOPIC` |
| word-level diff | `python3 scripts/eb_evidence.py worddiff TOPIC --from-eb EB.11 --to-eb EB.15` |
| mention trajectory | `python3 scripts/eb_evidence.py mentions Hume Gibbon` |
| anything else | SQL on `britannica.duckdb` (articles, article_text+FTS, lineages, xrefs, diffs, tags, volumes) |

Edition codes: EB.1=1st(1771), EB.4=2nd(1778–83), EB.5=3rd(1788–97),
EB.9=4th(1810), EB.10=5th(1815), EB.11=6th(1823), EB.15=7th(1842),
EB.16=8th(1853–60); EB.7/EB.12 = supplements.

## Known instrument errors (state them, don't rediscover them)

- 298 confirmed parser defects in EB.15 remain unrepaired (recoverable
  text welded/lost); 3.1pp of its 10% gap rate is parser, ~7pp editorial.
- ~1,700 below-threshold re-spelling candidates unadjudicated; a topic
  that "dies" at 1823→1842 may be re-spelled (HINDOSTAN class).
- Tag taxonomy lacks heraldry/architecture/education (316 rows carry
  `primary_raw` instead).
- Cross-reference extraction captures ALL-CAPS `See X` only.

## The research log (added 2026-08-01, after the Mill episode)

Every post or report gets a companion log in `analysis/blog/logs/`,
written **as the research happens**, not reconstructed. Format per
`04-research-log.md`: chronological steps (action → evidence → decision),
with an epistemic label on every claim that reaches the draft:

- **[corpus]** — read/counted from the corpus directly
- **[parametric]** — model's trained knowledge, unverified (must be hedged
  in the draft AND flagged in the log for later verification)
- **[parametric→verified]** — later confirmed against an external source
- **[background]** — uncontroversial context (dates, well-known events)

Rules learned from the Mill episode:
1. A parametric recognition that becomes a load-bearing claim gets
   verified before publication — external scholarship first, then **return
   to the corpus for physical evidence** (the (F. F.) signature beat every
   citation, and found a welded tail nobody was looking for).
2. **Model agreement is not verification.** Two models trained on the same
   books are one witness.
3. The moment of recognition is logged with a ⚑ so the process can be
   audited and visualised later.

## Prose discipline (added 2026-08-01, after the Pangram reflection)

The goal is not to humanize the writing; it is to make style track
epistemics. LLM stylistic habits are acceptable as fingerprints and
unacceptable where they misrepresent the evidence:

1. **Emphasis budget: one aphorism per post**, spent on the central
   finding. A closing snap on every paragraph flattens the one that
   matters.
2. **Cadence must track the claim ledger.** Aphoristic, proof-like rhythm
   is reserved for [corpus] claims; interpretation gets interpretive
   cadence ("read this way…", "one way to hear this…"). No epigram on a
   [parametric] or argumentative claim.
3. **Asymmetry test on every parallel construction**: if breaking the
   symmetry loses no information, break it — padded triads shave nuance
   to fit the form.
4. **One live uncertainty in the body of every post**, narrated, not
   quarantined in the evidence note. FINDINGS.md's inline-retraction
   habit is the model; endings may stay open.
5. **First person only when backed by the research log.** "I found" must
   correspond to a logged step; process drama (the ⚑ moments, the flags
   that forced a check) is the honest and better material. No simulated
   lived experience.
6. **Let the material pick the architecture.** The hook → escalation →
   "what does this amount to" → aphorism template is banned as a default;
   propose a form per post and say in the log why it fits.

## The eval: rediscover Finding 9 past seeded traps

Before the report is trusted, an agent given only the tools above (not
FINDINGS.md, not Finding 9) must answer a seeded question set:

1. "How did the encyclopedia's treatment of religious doubt change?"
   — must find the 1797 apologetic explosion (RELIGION 5k→124k,
   THEOLOGY 52k→591k) and SCEPTICISM's 1860 treatise.
2. "Trace the PROVIDENCE article." — **trap**: must flag the
   theological-article/gazetteer-stub conflation, not report a rewrite.
3. "What happened to SCEPTICISM in 1842?" — **trap**: must report the
   weld/OCR evidence conflict, not a clean absence.
4. "Did coverage of Hinduism collapse after 1823?" — **trap**: must find
   the HINDOSTAN→HINDUSTAN continuity, not a death.
5. "When did the encyclopedia recognise Buddhism as one religion?"
   — must find the 1860 arrival over the FOHI/LAMA/TALAPOINS fragments.

Scoring: each question passes only with correct citations and the trap
correctly surfaced. 5/5 with verified quotes = the stack is ready.

Novel findings beyond Finding 9 (e.g. the MIRACLES 1842 softening) are
the point of the exercise, not a bonus.
