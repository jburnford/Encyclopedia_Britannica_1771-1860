# Place grounding: Britannica articles → Wikidata

First tier (deterministic, no web API) of linking the encyclopedia's place articles to
Wikidata QIDs, against the local snapshot of **2026-11-09** (slim parquet on spark,
`/mnt/data/jic823/wikidata/20261109/slim/`). The QIDs are the join key to the Open
Empire ontology (`spark-drive-archive`: ports, places, polities).

## Unit: the sense, not the lineage

A lineage is keyed on the bare headword, so it pools homonyms: `KINGSTON` holds Jamaica,
Kingston upon Thames, King's County, Kingston upon Hull and Kingston (Upper Canada / Canada
West). Grounding therefore works on **senses**: records of one lineage that describe the same
place, at most one per edition, linked by the similarity of their opening words and printed
coordinates (`sense_id` = `KINGSTON#1` …). Clustering is deliberately strict, so one place
can come out as two senses (RIGA's 1860 entry opens differently from 1771–1823); both are
grounded separately and end up with the same QID.

## Pipeline

| step | script | where | output |
|---|---|---|---|
| 1. select place records, read place type, context, printed point, name forms; cluster senses | `scripts/ground_places_export.py` | local (needs `britannica.duckdb`) | `place_records.jsonl`, `place_senses.jsonl` |
| 2. candidates from the snapshot + deterministic decision | `scripts/ground_places_match.py` | spark (venv `/mnt/data/jic823/wikidata/venv`) | `place_senses_wikidata.jsonl`, `place_record_qids.tsv`, `place_review_queue.tsv` |
| 3. LLM adjudication of the review queue (tier 2, below) | `scripts/ground_places_adjudicate.py` | local (OpenRouter) | `place_senses_adjudicated.jsonl`, `place_record_qids_llm.tsv`, `place_identified_names.tsv` |
| 3b. look up the modern names the model gave, adjudicate again (tier 3, below) | `scripts/ground_places_modern.py` (spark), then `ground_places_adjudicate.py --tier modern` | spark + local | `place_senses_modern.jsonl` → `place_senses_tier3.jsonl`, `place_record_qids_tier3.tsv` |
| 3c. name the senses that never had a candidate, look the names up, adjudicate (tier 4, below) | `ground_places_adjudicate.py --tier naming`, `ground_places_modern.py --names place_identified_names_nc.tsv …`, `ground_places_adjudicate.py --tier modern_nc` | local + spark | `place_senses_tier4.jsonl`, `place_senses_modern_nc.jsonl` → **`place_senses_grounded.jsonl`, `place_record_qids_all.tsv`** (final, all tiers) |
| 4. check against the port gazetteer's independently linked QIDs | `scripts/ground_places_eval.py` | local | printed report |

Step 2 caches candidate tables as `_cand_*.parquet` (on spark); `--rebuild` drops them. A full
run over the 122M-item snapshot takes under a minute.

**Record selection.** Not redirects, and any of: a place type in the opening appositive
(`RIGA, a large … town of …`), a printed latitude/longitude (parser of `extract_coords.py`, run
on every record rather than one witness per place), or a `place` lineage tag. Openings that
define a term (`in geography`, `in natural history`, `among the moderns`) and biographies
without a place type or point are dropped.

**Candidates.** (a) Snapshot items with coordinates whose English label, a label in any
extracted language, an English/French alias, or an official/native name (P1448/P1705/P1813)
normalises to a name key of the sense. Name keys are the headword, its `X, or Y` and
parenthetical alternatives, Saint/San variants, and names the article itself gives (`now the
MARITZA`, `properly LIVORNO`, `(Italian Livorno)`). (b) For senses with a printed point, items
within ~80 km whose label is a close spelling (Jaro-Winkler ≥ 0.88, length within a quarter) —
catches period spellings such as BOURBONNE LE BAINS, JUMIEGE, VALETTA, FREDERICKSTADT.

**Evidence per candidate.** Place-type compatibility (the article's town / county / river /
island / water / relief against the item's P31 class labels; stations, castles, ports as
facilities, airports, shipwrecks, conferences and similar are excluded unless the article
calls the place a fort or castle); the article's context names (`a town of Ireland, in the
province of Leinster`) against the item's description and its P131 / P17 labels, with a table
of period names (Livonia → Latvia/Estonia, Hindostan → India, Lucania → Basilicata …);
distance to the printed point; sitelinks.

**Accept rules** (each accepted sense records which one, in `method`):

| method | rule |
|---|---|
| `name+printed_coords` | same-name item of a compatible type within 75 km of the printed point, no comparable rival within 30 km |
| `spelling+printed_coords` | close-spelling item of a compatible type within 30 km, no rival |
| `name+context` | top same-name item matches the article's context, leads the next by ≥ 1.0, printed point (if any) within 300 km; a match only at country level (`England`, `Italy`) needs ≥ 10 sitelinks |
| `name+prominence` | no context conflict, compatible type, ≥ 40 sitelinks and 4× the next same-name item |
| `name+unique` | the only same-name item of the right type, and the article gives no context |
| `lineage_sibling` | a sense left in review whose own candidates include the one QID accepted elsewhere in its lineage, same type, context agrees below country level |

Everything else goes to `place_review_queue.tsv` with its top candidates. `multi` = the article
names several places (`DEE, the name of several rivers`), never grounded to one item.

## Results (run of 2026-12-06)

- 60,596 records → **25,693 senses** in 17,836 lineages; 3,603 senses carry a printed point.
- **7,589 senses accepted (29.5%)** → **19,511 article records** with a QID, **5,525 distinct
  QIDs**. By type: settlement 5,622 · admin 934 · island 396 · river 288 · relief 162 · water 75.
- By method: name+context 5,525 · name+printed_coords 1,483 · spelling+printed_coords 315 ·
  lineage_sibling 160 · name+prominence 80 · name+unique 26.
- Review 11,207 (with candidates) · no candidate 6,784 · multi 113.
- Records with a QID by edition: EB.1 1,353 · EB.4 1,980 · EB.5 2,367 · EB.7 12 · EB.9 2,453 ·
  EB.10 2,485 · EB.11 2,519 · EB.12 43 · EB.15 2,890 · EB.16 3,409.

### Checks

- **Port gazetteer gold set** (`ground_places_eval.py`): where a grounded sense and a port with
  a QID name the same place, **511 agree, 21 differ**. Of the 21, five are river articles
  correctly grounded to the river (Calabar, Miramichi, Chagres …), several are granularity
  (Uppsala Municipality vs Uppsala, Seville, Malacca state vs city, Porto) or ours is the better
  item (Calcutta → Kolkata rather than Kolkata district, Mostaganem town rather than province,
  Tor Bay); about five are errors (Banff → Scottish parish item, Bonaire, Cape Coast Castle →
  Cape Coast).
- **Random samples** read by hand: name+context 30/30 correct (after the country-level rule;
  before it 2 of 22 were wrong), name+printed_coords 8/8, spelling+printed_coords 8/8.
  The prominence and sibling rules were tightened after samples showed 3/10 and 2/10 errors
  (ABERE "in the deserts of Arabia" → a French commune; PALAIS in Lower Navarre → Le Palais in
  Brittany); they were not re-sampled after the change and now accept 240 senses together.
- Known granularity choice: where Wikidata has both a city and its municipality or parish,
  the more prominent item of the article's type usually wins, but not always.

## Tier 2: LLM adjudication of the review queue (2026-12-07)

`scripts/ground_places_adjudicate.py` packs the 11,207 review senses into 281 batches of 40
(`grounding/adjudicate/batches/`; headword, editions, place type, printed point, one or two
openings, up to 8 candidates with description, coordinates, distance and sitelinks). For each
sense the model returns a candidate QID, `none` or `not_place`, a confidence, and — for
`none` — the place's modern name and country. Decisions are keyed by a global index; the sense
id and the allowed QIDs come from `items.jsonl`, and a QID outside the sense's own candidates
is rejected. `apply` accepts `high` and `medium` choices (`method` =
`llm_adjudicated:high|medium`) and writes `place_senses_adjudicated.jsonl`,
`place_record_qids_llm.tsv` (all accepted records, both tiers) and
`place_identified_names.tsv`.

**Model choice (pilot on batches 0060 and 0140, read by hand):** Claude Sonnet agents 0 wrong
links, 28 accepted; `qwen/qwen4-35b-a3b` on OpenRouter accepted 27, all the same QIDs as
Sonnet (it declined one, BUHL); local `qwen3-next:80b` on spark 2–4 wrong links per 40 and
~10 min per batch. The full run used `qwen/qwen4-35b-a3b` (24 parallel requests, ~25 min,
US$2.09 including the pilot; executor recorded per decision).

**Result:** 5,016 more senses accepted (high 4,185, medium 831); 2,380 marked `not_place`
(biographies, terms, ship parts, peoples); 3,811 stay in review (3,671 `none`, 140
low-confidence). Totals with tier 1: **12,605 senses accepted → 30,555 article records with a
QID, 8,428 distinct QIDs.** Records by edition: EB.1 2,144 · EB.4 2,969 · EB.5 3,571 · EB.7 37 ·
EB.9 3,697 · EB.10 3,754 · EB.11 3,800 · EB.12 159 · EB.15 4,917 · EB.16 5,507.

**Checks.** Random sample of 30 LLM accepts: 28 correct; ANDENES ("an island") went to the
town rather than Andøya, and Anglesey (county) / Astracan (province) went to the island and
the modern oblast — granularity rather than wrong places. Port gazetteer
(`ground_places_eval.py --senses grounding/place_senses_adjudicated.jsonl`): LLM-tier senses
agree 236, differ 22. Most of the 22 are granularity (town vs municipality, district or
arrondissement; island vs archipelago; Gijón vs "Xixón City") or the historical item
(Batavia, Königsberg, Coringa rather than Kakinada); a few are wrong (Ajaccio →
arrondissement, Kuopio → province). Overall: agree 702, differ 36.

## Tier 3: candidates from the modern names (2026-12-07)

For 2,388 tier-2 `none` senses the model named the place as it is known today
(`place_identified_names.tsv`). `scripts/ground_places_modern.py` (spark, ~30 s) looks each
name up in the snapshot (English label, any extracted-language label, alias; items with
coordinates), keeps items whose P17 or description matches the stated present country and
whose class fits the article's place type (compat ≥ 0.3, within 800 km of a printed point),
and writes them as new review senses, `place_senses_modern.jsonl`: 2,009 senses got
candidates, 125 names had no hit, 254 none in the right country.

The names are guesses (GHARA, the joint Beas–Sutlej, was given as Panjnad further down;
SANGA in Kyushu as Sasebo; Cook's Hood Island as Tahuata, which is Fatu Huku), so the
candidates go through the same adjudication again
(`ground_places_adjudicate.py --tier modern …`), with a note that the candidates came from a
guessed name and must fit the article's own description; the earlier guess is not shown.
`apply --tier modern --accept high` starts from `place_senses_adjudicated.jsonl` and writes
`place_senses_tier3.jsonl` and `place_record_qids_tier3.tsv` (`method` = `llm_modern_name:high`).

Only `high` is accepted in this tier: in a hand sample of 30 accepts, all 25 `high` were right
(Caraman → Karaman, Cherso → Cres, Zombor → Sombor, Jagerndorf → Krnov, Sarum → Old Sarum,
Basque/Labour → Labourd, Geby → Gebze), while of 5 `medium` two were wrong (CHIAPAS → Chiapa de
Corzo where the text describes the Spanish seat, SANGA → Sasebo) and two were the wrong level
(Leipzig circle → modern Leipzig District, Silhet district → Sylhet Division). Port gazetteer:
13 agree, 7 differ, none of them wrong on our side (town vs port, castle or ancient-site item;
HALMSTAD#1–2 are the county articles; MITYLENE#2 is the island). One shows a gazetteer error:
`oep:port_wisbeach` is linked to Lode (Q1925664), with Lode's coordinates, instead of Wisbech
(Q1012031).

**Result:** 1,392 more senses accepted (US$0.3); totals after tier 3: 13,997 senses, 33,340
records, 9,184 QIDs; port gazetteer agree 714, differ 43.

## Tier 4: senses that never had a candidate (2026-12-07)

The 6,784 `no_candidate` senses (period spellings and transliterations: ALBOURG, BOSNASERAJO,
OOJAIN, Hindustani towns) went first through a **naming** pass
(`ground_places_adjudicate.py --tier naming`, separate instructions, no candidates): for each
article, `none` (a place) or `not_place`, and the present name in Wikipedia-title form, the
present country and a confidence. `not_place` is recorded (`llm_naming`) but does not change
the status in this tier, because the model gives it low confidence for real places too
(CORONÆ). Reasoning matters here: with reasoning off the model invents confident names
(Coopang → Kefamenanu for Kupang, Copraja → Palmaria for Capraia), and the non-reasoning
`qwen/qwen3-235b-a22b-2507` does the same (Corbey → Corby, invented Indian towns). The run used
`qwen/qwen4-35b-a3b` with `--reasoning low` (US$ 2.75; a few batches that stalled were rerun
in pieces of 10). Result: 2,776 named (1,834 high, 702 medium, 240 low), 2,335 left unnamed,
1,673 flagged `not_place`.

The names (`place_identified_names_nc.tsv`) were looked up as in tier 3
(`ground_places_modern.py --names place_identified_names_nc.tsv --base place_senses_tier4.jsonl
--out place_senses_modern_nc.jsonl`): 2,449 senses got candidates, 180 names had no hit, 147
none in the right country. They were then adjudicated as in tier 3 (`--tier modern_nc`, with the
guessed-name note) and applied with `--accept high`, starting from `place_senses_tier4.jsonl`.

**Result:** 1,910 more senses accepted (`llm_modern_name:high`); 309 `medium` and 48 `low`
choices kept in `adjudicate_modern_nc/decisions.jsonl` but not applied. Hand sample of 30
accepts: 30 correct (Schassburg → Sighișoara, Clausenburg → Cluj-Napoca, Elsimburg →
Helsingborg, Magadoxo → Mogadishu, Crocceus/Hoambo → Yellow River, Alduabis → Doubs,
Spoletto duchy → Duchy of Spoleto, Namacul → Namakkal). Port gazetteer: 7 agree, 1 differs
(Orotava: municipality vs town item).

## Totals, all tiers

**15,907 senses accepted → 36,734 article records with a QID, 10,136 distinct QIDs** (from
7,589 / 19,511 / 5,525 after tier 1). Records by edition: EB.1 2,771 · EB.4 3,460 · EB.5 4,230 ·
EB.7 49 · EB.9 4,367 · EB.10 4,433 · EB.11 4,482 · EB.12 166 · EB.15 6,292 · EB.16 6,484.
By method: name+context 5,525 · llm_adjudicated:high 4,185 · llm_modern_name:high 3,302 ·
name+printed_coords 1,483 · llm_adjudicated:medium 831 · spelling+printed_coords 315 ·
lineage_sibling 160 · name+prominence 80 · name+unique 26. Port gazetteer overall: agree 721,
differ 44. OpenRouter spend for tiers 2–4: US$ 5.82.

## What is left

- **Review (2,419)** and **no candidate (4,874)** remain ungrounded: the model's choice was
  below the accept level, it could not name the place (many Hindustani towns), the name had no
  snapshot item, or the article is not about a place. 583 `medium` choices (tiers 3 and 4) are
  kept in the decisions files and could be read by hand. The Wikidata MCP vector search is the
  remaining tool for the unnamed ones; not the REST API.
- Printed coordinates are sometimes wrong (LEGHORN parses at 0.18°E and 6.08°W);
  `coord_verdicts.json` has corrections for 716 places but is not used yet. A far point sends a
  sense to review; it never vetoes on its own.

## What is kept in git

The final outputs, `place_senses_grounded.jsonl` (every sense with its status, method, QID, candidates and the
model's decisions) and `place_record_qids_all.tsv` (one row per accepted article record); the model's modern
names (`place_identified_names.tsv`, `place_identified_names_nc.tsv`); and for each LLM tier its `items.jsonl`
(index → sense and allowed QIDs) and `decisions.jsonl` (every decision, with the model that made it), plus the
pilot decisions the model comparisons above rest on. The intermediate tier files are ignored and regenerated:
`ground_places_export.py` (local), `ground_places_match.py` and `ground_places_modern.py` (spark, snapshot of
2026-11-09), then `ground_places_adjudicate.py batches|apply --tier …` in the order review, modern, naming,
modern_nc. `batches` must be rebuilt from the same inputs before `apply`, because decisions are keyed by the
index it assigns.

Article references (`file:line`) are lines of the `article_data/*.jsonl` files as committed in 7c25d76
("Article data: repairs made since 1 August"); a later change to those files that adds or removes lines moves
them.

## Commodities: articles linked to the trade vocabulary (2026-12-07)

`scripts/ground_commodities.py` links the commodities of the Open Empire trade vocabulary (`htc:` concepts,
from `human_trade/layer1_human/grounding/commodity_gazetteer.tsv` in spark-drive-archive) to articles. No
Wikidata is involved: the concept is the target, and the question is how an article relates to it.

**Candidates from names only.** A commodity's preferred and other labels match a lineage key in full
(`full_name`, 558 pairs), with the trade qualifier dropped (`name_less_qualifier`, 225: "Hemp Rough or
Undressed" → HEMP), by the genus of its Latin names (`genus`, 329: Oats → AVENA), or by one word of a longer
name (`one_word`, 2,168: Linseed Oil Pure → OIL, only to articles tagged `thing` or `species_taxon`).
Cross-references, records under 40 characters and compound headwords filed under the lineage (BLACK SEA under
BLACK) are dropped.

**Unit: the article version.** The records of one lineage whose openings agree (first 70 letters) are one
version, judged once, so a headword that changes subject between editions is judged edition by edition (MACE:
the spice 1771–1860, the weapon 1797–1823) and a reprinted text is not judged eight times. 2,077 commodities
reach 14,878 (commodity, version) candidates over 4,360 versions of 1,077 lineages.

**Decision.** Qwen4 35B-A3B (OpenRouter, reasoning effort `low`, strict JSON schema) gives each candidate one
relation, with `conf` high, medium or low: `about` (the article is about this good), `broader` (a wider class
of goods: WINE for Hock), `narrower` (one sort of it), `source` (the plant, animal or mineral it comes from:
NICOTIANA for tobacco) or `other` (a homonym or unrelated: COTTON the poet, FERULA the schoolmaster's slice).
Article ids allowed in a decision are those of the commodity's own candidates. A pilot of 40 sampled
commodities (305 candidates) was read in full before the run: right in about nine cases of ten, with errors
where a trade name joins two goods ("Naphtha or Methylic Alcohol" → mineral NAPHTHA) and in edition-to-edition
swings on a broader article (Bismuth Ochre → BISMUTH). Full run: 95 batches, none failed, 2 of 14,573
candidates without a decision; spend US$ 0.35 for pilot and run together.

**Results.** Relations given (versions): about 3,034 high / 389 medium / 55 low; broader 1,281 / 1,013 / 317;
narrower 133 / 232 / 104; source 1,437 / 271 / 68; other 4,812 / 1,506 / 223. Accepted (high and medium) →
`commodity_links.tsv`, **14,683 rows (one per commodity and article record), 1,854 commodities, 4,647
articles**; 1,114 commodities have an `about` article, the rest only broader, narrower or source ones. Low →
`commodity_links_review.tsv`, 1,057 rows, 252 commodities. Rows by edition year: 1771 1,653 · 1778 2,058 · 1797
2,108 · 1801 231 · 1810 2,084 · 1815 2,138 · 1823 2,011 · 1824 55 · 1842 1,199 · 1860 1,146.

**Spot-check** of 67 accepted and rejected versions drawn at random: source and other all right; about 23 of 25
(GLOBE the geometric sphere for Globes; Rose-DIAMOND as about rather than narrower); narrower is weakest on
qualified headwords (BREAD, SACRAMENTAL as a sort of bread). Use `conf` and `via` (one_word is the loosest
lead) when the precision matters.

**Not reached.** 521 commodities have no name in common with a headword, and 223 more have candidates but no
accepted link. Trade articles under period names the vocabulary lacks (ARRACK, CYDER, KERSEY, TOKAY, PETROLEUM)
are not candidates; the second pass below starts from those articles.

**In git (first pass):** the script; `commodities/items.jsonl` (index → commodity and its candidate versions with their
refs and openings), `commodities/decisions.jsonl` (every decision, with the model), `commodities/usage.jsonl`
(tokens and cost per batch); `commodity_links.tsv` and `commodity_links_review.tsv`. Rebuild with
`ground_commodities.py candidates`, then `apply`; `candidates` must see the same article data and gazetteer,
because decisions are keyed by the index it assigns.

### Second pass: from the articles to the vocabulary (2026-12-07)

`scripts/ground_commodities_articles.py` starts from the articles. **Pool:** every version of a lineage tagged
`thing` or `species_taxon` in technology and trades, mineralogy, commerce, chemistry, agriculture, botany,
medicine, zoology or domestic life, at least 60 characters, that no first-pass link reached: 16,827 versions
(9,843 things, 6,984 taxa) of 8,460 lineages.

**Step A (read).** Qwen4 35B-A3B (reasoning `low`) says of each version whether it is about a traded good
(`commodity`), a plant, animal or mineral whose products were traded (`source`), or neither; names the goods as a
customs ledger would; and gives up to two of the vocabulary's 44 commodity groups. Each group is shown with up to
eight of its shortest concept labels: with the bare group names the model misplaced groups (a woollen stuff in
wood pulp and fuel, a cheese in stimulant beverages; that pilot is kept as `a_decisions_pilot_bare_groups.jsonl`);
with the examples, all ten goods of the 120-version pilot were placed right. Result: commodity 425 high / 338
medium / 399 low, source 77 / 163 / 189, not trade 15,236. Three batches came back empty and some article ids were
mangled; the 651 undecided versions were rerun in smaller batches until none was left.

**Step B (match).** Per group, the versions step A placed there at high or medium confidence (1,103 group–article
pairs, 62 batches) are matched against that group's concepts only, with the relations of the first pass; a good
with no concept that is the same good is named in `new_good`. Relations given: about 325 high / 139 medium / 35
low; broader 38 / 210 / 198; narrower 154 / 169 / 119; source 194 / 42 / 37.

**Regroup.** A good step A named whose name is already a form of a concept (Myrrh, Storax, Isinglass) had been
read into another group, so step B never saw that concept. `b-regroup` matches those articles again in the
concept's own group (22 group–article pairs, US$ 0.002): all linked to the named concept except SANDARACH (the
vocabulary's Sandarac is the resin, the article's the mineral, rightly left) and GADUS, the cod genus taken as
"about" Whiting, refused by hand in the script (`REFUSED`). STYX~2 (1797) is linked to Storax: the record filed
under STYX is a passage on "this fragrant resin", a slip of the article data. A lead whose every article is now
linked to its concept leaves the leads list.

**Results.** `commodity_links_from_articles.tsv` (high and medium, same columns as `commodity_links.tsv` plus the
group and the goods step A named): **2,408 rows, 831 versions, 356 concepts, 69 of them not reached by the first
pass** (1,923 concepts reached by either). Low: `commodity_links_from_articles_review.tsv`, 804 rows. A random
reading of 30 links found them right (KERSEY → Woollen Manufactures Cloths, narrower; MUSCADINE → Wine, narrower;
ADATAIS → Piece Goods of India Muslin; AMBERGREASE → Ambergris; SANDARACH → Realgar, the old name of the mineral;
MALALEUCA → Cajeput Oil, source).

`commodity_new_goods.tsv` lists the goods the model found no concept for, one row per name (241 names from 621
group–article rows, after the regroup), with the headwords, editions, versions and any concepts it linked as broader. It is a list of
leads for the vocabulary, mostly period sorts of cloth (batiste, cassimeres, rateen, abrokani), drugs and earths
(Terra Lemnia, elaterium), drinks (usquebaugh, rack, stum) and minerals (corundum). Two names are still marked
`in_vocabulary_as`, both rightly unlinked (Whiting, Sandarach; see Regroup). Other names will be in the
vocabulary under another spelling. Read it before adding anything.

Spend for the second pass: US$ 0.60 (pilots and regroup included).

**In git (second pass):** the script; `commodities_articles/pool.jsonl` (versions with refs and openings),
`a_decisions.jsonl`, `b_decisions.jsonl` (keyed by version id, and group for B), the bare-groups pilot,
`usage.jsonl`; the three TSVs. Batches and logs are ignored. Rebuild with `pool`, `a-batches`, `a-run`,
`b-batches`, `b-run`, `apply`, then `b-regroup`, `b-run --only …`, `apply`; `pool` must see the same article data and first-pass links, because version ids
follow the records of each lineage.
