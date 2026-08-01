# Research log — Post 06, "The Death of the Moral Economy" (written live, 2026-08-01)

*Labels: [corpus] read/counted directly; [parametric] trained knowledge,
unverified; [parametric→verified] confirmed externally; [background]
standard context.*

**Step 0 — framing (no tools).** User prompt: Thompson's moral economy →
political economy; look in the theory AND in "less obvious places" showing
an epistemological shift. ⚑ Query plan from parametric knowledge: the old
moral-legal apparatus of the regulated market — FORESTALLING, REGRATING,
ENGROSSING (Thompson's own market offences), USURY, the ASSIZE of bread,
MONOPOLY, WAGES-regulation, POOR relief, LUXURY/sumptuary law — should
migrate from *crime/duty* to *curiosity/error* while POLITICAL ECONOMY
builds its cathedral. Repeal dates carried as [background]: forestalling
statutes 1772, common-law prosecutions ~1800, offences abolished 1844;
usury laws 1854; New Poor Law 1834; Statute-of-Artificers wage clauses
1813.

**Step 1 — structural survey** (`lineage_health`, 18 headwords). All
[corpus]:
- POLITICAL ECONOMY born 4th ed (1810) at 112,565 chars; 398,433 in 7th;
  404,102 in 8th
- FORESTALLING ~750 chars stable 1st–6th → 220 (7th) → 4,920 (8th)
- USURY 527 → ~1,073 stable → 1,760 (7th) → **20 chars (8th)**;
  INTEREST 10,433 stable → 63,068 (7th) → 81,242 (8th)
- WAGES: nothing but a 20-char stub before a 44,640-char treatise in 8th;
  LABOUR: 255-char stub through 6th, then NO records in 7th/8th (Step 4
  confirmed by direct query on articles table)
- POOR 150 → 23,700 (3rd–6th) → 147 (7th); MONOPOLY 1,894 → 58 (7th)
- LUXURY 12k (3rd–7th), absent 8th — **uncertainty, kept live in the
  post**: EB.16 gaps are not OCR-adjudicated (only EB.15's are), so
  "LUXURY dropped in 1860" could be a parse miss; phrased accordingly
- REGRATING/ENGROSSING/PAUPERISM/CORN LAWS unresolved at first → Step 4

**Step 2 — word trajectories** (`mentions`). All [corpus]:
"supply and demand" 0,0,0,0,0,0,11,23 — the phrase does not exist in the
corpus before 1842. "free trade" 0→68. "laissez faire" once, ever (8th).
Adam Smith 0,0,3,9,…,44,96; Ricardo 0×6 then 106/97; Malthus 1→75;
McCulloch 3→71.

**Step 3 — reading the entries.** All [corpus], quoted verbatim:
- FORESTALLING 1771: live crime with escalating punishments ("two months
  imprisonment and the loss of the goods…")
- FORESTALLING 1860: legal history, quoting 12 Geo. III c.71's repeal of
  restraints "which by preventing a free trade in corn and other victuals,
  had a tendency to discourage the growth and enhance the price of the
  same" — repeal narrated in Smithian idiom; notes the offences remained
  indictable at common law and the 1800 prosecution [the Rusby case —
  [background] identification, not named in the corpus text]
- USURY 1860, complete: "USURY. See INTEREST."
- INTEREST 7th: "the sum which the borrower of a capital obliges himself
  to pay to the lender for its use," immediately debating repeal of rate
  laws
- MONOPOLY 7th, complete: "See on this head COMMERCE and POLITICAL
  ECONOMY."
- WAGES 8th opens "(in Political Economy)" — the headword itself branded
- POLITICAL ECONOMY 4th ed (1810): "the science which relates to the
  production, multiplication and distribution of Wealth" — ⚑ suspicion
  raised (112k article vs only ~34 phrase-mentions that edition) and
  dismissed by reading: the treatise is genuine. Logged as an example of
  checking one's own instrument.
- LUXURY 3rd: moral vice + Roman sumptuary law

**Step 4 — resolving the missing headwords** (articles-table scan). All
[corpus]:
- CORN LAWS AND CORN TRADE: Supplement 168,257 → 7th 206,114 → 8th
  214,928 chars
- POOR-LAWS: Supplement 87,206 → 7th 185,898 → 8th 170,326 — while POOR
  collapses to 147; the poor become the Poor-Laws
- REGRATOR: persists 2nd–7th at ~886 chars (not used in post beyond the
  inventory)
- LABOUR confirmed absent from 7th/8th

**Step 5 — Supplement authorship.** EB.12 POLITICAL ECONOMY (397,760
chars) ends with token signature **"(S. S.)"** [corpus]. ⚑ Parametric:
the Supplement's Political Economy is J. R. McCulloch's. Web search
confirms McCulloch wrote it (Encyclopedia.com; Britannica; with Malthus's
letter to Napier doubting McCulloch and Mill fitness for the task) →
[parametric→verified] for authorship. **The (S.S.)↔McCulloch key itself
remains unverified** — the signature table (SupplEB vol. 5 p. 587) was not
consulted; the post says "signed (S.S.), an article the scholarship
assigns to McCulloch," no stronger. Row added to overlays/authorship.csv
with that precision.

**Form decision (protocol rule 6).** Not the house arc. The material is an
inventory of retired legal-moral categories, so the post is built as a
**museum walk**: paired exhibits (1771 entry vs 1860 entry), the
redirect-as-obituary at the centre. Aphorism budget (rule 1): spent once,
on "USURY. See INTEREST." Uncertainty narrated in body (rule 4): LUXURY's
1860 disappearance. First person (rule 5): only the Step-3 ⚑ suspicion
episode and Step-0 expectations, both logged above.

**Step 6 — LUXURY resolved by page image (user check, same day).** The
NLS scan of EB.16 vol. 13, printed p. 742 (cv=754) passes directly from
LUXOR to LUZON: **LUXURY is genuinely absent from the eighth edition** —
editorial omission, not parser loss. [corpus, page-image verified].
Post body and evidence note updated from "unresolved" to resolved-with-
provenance; verdict recorded as the first entry in
`gap_verdicts_EB16.json`. Method note: the check was one page because the
alphabetical window (LUXOR → LUZON) pinned the slot to a single column.

**Excluded:** ASSIZE (25-char entries too thin to bear weight); REGRATOR
detail; VALUE (dirty flag); "capital" word-counts (hopelessly polysemous:
city/letter/stock).
