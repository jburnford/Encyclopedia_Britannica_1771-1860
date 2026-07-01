# GraphRAG Plan: Knowledge Transformation 1771–1860

_Drafted 2026-07-01. High-level roadmap from parsed articles → knowledge graph →
retrieval system. Two co-equal audiences: LLM question-answering AND historian
search/read/sort tools._

## Where we are

- 215,114 article records, 161 volume JSONLs, 10 edition-units (1st–8th eds +
  supplements), ~127k pages, 1771–1860.
- Records carry: headword, type (entry/treatise/redirect), cross_refs, printed +
  image page ranges, treatise outlines, provenance to NLS page images.
- Wikidata headword grounding piloted in the separate `1815EncyclopediaBritannicaNLS`
  repo (~3,052/4,353 for EB.1).

## Design theses

1. **The core unit is the article *lineage*, not the article.** A lineage is one
   topic tracked across editions (with renames, splits, merges, births, deaths).
   Every change-over-time capability — diachronic diffs, topic birth/death, the
   reorganization of knowledge — hangs off this alignment layer. Build it first.

2. **Vanilla GraphRAG will fail here, for three reasons:**
   - Cosine similarity *homogenizes*: nearest-neighbour retrieval over one big
     pool will surface the most modern-sounding treatment of a concept and bury
     the divergent early ones — which are exactly what the historian wants.
   - Modern embedding models flatten period vocabulary and spelling
     (CHYMISTRY, phlogiston, "physic", long-s artifacts).
   - Microsoft-style community summaries are synchronic — they average away time.

3. **One API, two consumers.** Build the historian's search/browse/compare API
   first; the LLM then uses the *same* API as agent tools (search, get_lineage,
   diff, neighbors). This unifies the two use-cases and beats single-shot
   vector-stuffing RAG for accuracy, because the model can iterate and cite.

4. **Batch enrichment runs on Nibi, not API tokens.** Abstracts, NER, domain
   tags, diff summaries are embarrassingly parallel over 215k records — run open
   models (GPT-OSS-120B / Qwen) on H100s. Reserve API models for the ambiguous
   tail and for interactive answering.

## Phase 0 — Parsing closeout (small, targeted)

- Finish in-flight items: supplement weld splits (`split_suppl_welds.py`),
  apparatus/blank-page flags, audit sampling (`audit/`).
- Define acceptance thresholds per edition from stratified samples (e.g. <1%
  segmentation error) rather than pursuing exhaustive perfection.
- **Then stop.** Phase 1 alignment is a better error detector than more
  within-edition auditing: a headword present in eds 3, 4, 5, 7, 8 but missing
  in 6 is almost certainly a parse miss in 6. Let cross-edition consistency
  drive the last round of targeted repairs.

## Phase 1 — Article lineage alignment (the pivotal layer)

Cheap-first cascade, deterministic before statistical:

1. Normalized exact headword match (spelling variants, æ/ae, long-s residue,
   CHYMISTRY↔CHEMISTRY variant table).
2. Redirect resolution — `See X` records connect name variants within and
   across editions.
3. Wikidata QID as join key where grounded.
4. Fuzzy headword + first-sentence embedding match for the residue only.
5. Explicit lineage *events*: CONTINUED, RENAMED, SPLIT_INTO, MERGED_INTO,
   NEW_IN, DROPPED_AFTER. (Treatises fragment into entries between editions and
   vice versa — model it, don't force 1:1.)

Output: a lineage table (lineage_id → ordered ArticleVersions + events). This is
itself a publishable research artifact — the birth/death/reorganization of
topics *is* the history of knowledge transformation.

## Phase 2 — Knowledge graph (Neo4j, layered)

- **Structural layer:** Edition → Volume → ArticleVersion; ArticleVersion →
  Lineage; page provenance to NLS images on every version.
- **Navigation layer:** cross-reference edges per edition (already extracted).
  Each edition's xref network is *that era's own map of knowledge*; comparing
  networks across editions gives measurable reorganization (e.g. the collapse of
  NATURAL PHILOSOPHY as a hub while specialized sciences gain centrality).
- **Entity layer:** Wikidata-grounded headwords as the concept spine; later,
  batch NER (people, places, cited authorities) attached to versions.
- **Domain layer:** knowledge-domain tags per version (decide: a modern facet
  set, the period's own classification from the 7th/8th-ed. dissertations, or
  both as parallel taxonomies).
- **Temporal rule:** every content-derived claim attaches to an ArticleVersion,
  never to a Lineage. Versions are the time-stamped facts.
- Keep it a plain property graph. CIDOC-CRM/LINCS mapping only if
  interoperability becomes a goal — it's a later export, not a starting schema.

**Batch enrichment passes (Nibi):**
- Per version: 2–3 sentence abstract, domain tags, entities, frame descriptors
  ("phlogiston framework", "biblical chronology assumed", "humoral medicine").
- Per lineage transition: a structured **diff record** — claims added/dropped,
  reframings, new authorities cited, tone shifts. These are the killer artifact:
  precomputed, citable answers to "how did X change between eds N and N+1".

## Phase 3 — Retrieval architecture: a wiki, not an embedding index

_(Revised 2026-07-01 after discussing wiki-building approaches vs. embeddings.)_

**Decision: the primary retrieval substrate is a generated wiki — a linked,
human-readable knowledge layer that both historians and agents navigate — with
lexical search over it. Embeddings are demoted to an optional recall assist,
added later only if navigation demonstrably misses things.**

Why a wiki fits this corpus unusually well:

1. **The corpus is already an encyclopedia.** Headwords are page names;
   cross-references are links. We are not imposing wiki structure — we are
   *restoring* it, and adding the one axis the originals lack: time.
2. **The dual-audience requirement collapses.** The historian-facing artifact
   and the retrieval substrate become the same thing. Every intermediate the
   LLM would use (lineage summaries, diffs, entity pages) is a page a historian
   can read, cite, and correct.
3. **Bounded, static corpus.** ~211k records, ~350 MB text, never changes. Wiki
   generation is a one-time batch job (Nibi, open models), regenerable and
   sample-testable. No freshness problem — the classic wiki weakness vanishes.
4. **Provenance survives.** A wiki page cites its source records and page
   images; an embedding hit is opaque. For scholarship this is decisive.
5. **Agentic navigation beats similarity search for change-over-time.** An
   agent greps the wiki, opens a lineage page, follows links to versions and
   diffs — the same way Claude Code navigates a codebase without embeddings.
   Cosine similarity's homogenization problem never arises.

**Wiki page types** (generated batch, every claim linked to source record +
page image; extractive/structured style to limit hallucination):

- **Lineage page** (one per topic): timeline strip, per-edition version table
  (length, type, volume/page), transition diffs, name variants, QID, links.
- **Version page** (one per article-version): abstract, outline, entities,
  frame descriptors, full-text link, page-image links.
- **Diff page** (one per lineage transition): claims added/dropped, reframings,
  authorities cited — the citable answer to "what changed between eds N/N+1".
- **Entity page** (person/place/concept): every article mentioning it, by
  edition — the entity's trajectory through the corpus.
- **Index pages**: per-domain, per-edition, new-in-edition, dropped-after,
  most-changed. The macroscope views, as browsable pages.

**Access layer over the wiki:** full-text search (BM25/SQLite-FTS/DuckDB) over
pages AND raw article text; graph queries (Neo4j) for structural questions; the
LLM gets `search`, `open_page`, `follow_link`, `grep` tools — nothing more.

**What embeddings would still buy, and how we cover it instead:** vocabulary
drift (modern query "gas chemistry" → PNEUMATIC CHEMISTRY) is handled by the
Wikidata concept spine + name-variant tables on lineage pages + LLM query
expansion at ask time. If sampling shows recall gaps, add a small vector index
over version abstracts as a fallback net — cheap, and by then we can measure
whether it earns its place.

- **Chunking** (for FTS + any later embeddings): short entries are natural
  units; treatises (up to 2.3 MB — BRITAIN) chunk by the parser's outline
  sections, labels retained.

## Phase 4 — Historian tools (co-equal, and built *before* the LLM layer)

- **Faceted search/browse:** edition, domain, type, length, lineage status
  (new-in-edition / dropped-after / heavily-revised), entity, has-illustration.
  Sort by change magnitude, length delta, xref degree.
- **Lineage reader:** side-by-side version comparison with diff highlighting; a
  timeline strip of the topic's presence/length per edition.
- **Provenance everywhere:** every result links to printed page + NLS page
  image. Non-negotiable for scholarly use.
- **Macroscope views:** topic birth/death by domain and edition; xref network
  evolution; CSV export for offline analysis.
- **LLM layer last:** agent tools over the same API (`search`, `get_lineage`,
  `diff_versions`, `neighbors`, `get_page_image_ref`) so answers are iterative,
  grounded, and cite what the historian can verify in one click.

## Sequencing

| Step | What | Cost profile |
|------|------|--------------|
| 0 | QA closeout + weld splits | local code, small |
| 1 | Lineage alignment table | mostly deterministic code; LLM only for tail |
| 2 | Neo4j skeleton + FTS index → **search MVP** | local; delivers historian value early, surfaces parse errors |
| 3 | Batch enrichment (abstracts, domains, NER, diffs) | Nibi H100s, open models |
| 4 | Embeddings + hybrid retrieval + lineage-stratified ranking | moderate |
| 5 | Historian UI (faceted search, lineage reader) | web app |
| 6 | Agentic LLM layer over the same API | API tokens, interactive only |

## Open decisions (flag for discussion)

1. Domain taxonomy: modern facets, period's own classification, or both?
2. Embedding model: off-the-shelf vs. one known to handle historical English
   (worth a small benchmark on period spelling variants before committing).
3. UI stack and hosting (local Flask like the wikidata_linker, or something
   more durable).
4. Whether the grounding work in `1815EncyclopediaBritannicaNLS` moves into this
   repo or stays separate with an ID crosswalk.
