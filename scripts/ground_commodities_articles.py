#!/usr/bin/env python3
"""Second pass of commodity linking: from the articles to the vocabulary.

The first pass (ground_commodities.py) starts from the names of the htc: concepts, so it misses goods the
encyclopedia files under a period name the vocabulary lacks (ARRACK, CYDER, KERSEY, TOKAY, PETROLEUM). This pass
starts from the articles instead: every version of a thing or taxon article in a trade-related subject that no
first-pass link reached.

  Step A (read): for each article version the LLM says whether it is about a traded good ("commodity"), a plant,
          animal or mineral whose products were traded ("source"), or neither; names the goods as a customs
          ledger would; and gives up to two commodity groups of the vocabulary.
  Step B (match): per commodity group, the articles A placed there are matched against that group's concepts
          only (labels and other names), with the relations of the first pass (about, broader, narrower,
          source). A good with no concept in the group is recorded as a new good: a lead for the vocabulary.

  python3 scripts/ground_commodities_articles.py pool
  python3 scripts/ground_commodities_articles.py a-batches [--sample 120]
  python3 scripts/ground_commodities_articles.py a-run --reasoning low
  python3 scripts/ground_commodities_articles.py b-batches
  python3 scripts/ground_commodities_articles.py b-run --reasoning low
  python3 scripts/ground_commodities_articles.py apply
  python3 scripts/ground_commodities_articles.py b-regroup  # leads already in the vocabulary: match again in
  python3 scripts/ground_commodities_articles.py b-run --only <printed names> ; then apply again  # their group
Work files in grounding/commodities_articles/.
"""
import argparse
import csv
import json
import os
import random
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

from ground_commodities import EDITION_YEAR, GAZ, RELS, ROOT, article_url, article_versions, call_api, norm

POOL_DOMAINS = {"technology_trades", "mineralogy_geology", "commerce_finance", "chemistry", "agriculture",
                "botany", "medicine_anatomy", "zoology", "domestic_everyday"}
POOL_TYPES = {"thing", "species_taxon"}
MIN_CHARS = 60

INSTRUCTIONS_A = """You are reading articles of the Encyclopaedia Britannica (editions 1771-1860) to find the
goods of British overseas trade. You get a JSON list of article versions: id "a", headword, the years of the
editions that printed this text, the subject tag, and the opening of the article.

For EVERY article give:
- kind:
  "commodity": the article is about a good, material or substance bought and sold in long-distance trade in the
    18th and 19th centuries: a raw material, foodstuff, drink, drug of the materia medica, dye, mineral, metal,
    fibre, fabric, timber, or a manufactured article (ARRACK, KERSEY, TOKAY, CYDER, PETROLEUM, NANKEEN).
  "source": the article is about a plant, animal or mineral whose products were traded (ACACIA: gum arabic,
    catechu; PHYSETER: spermaceti, sperm oil; a genus of trees cut for timber).
  "not_trade": anything else: tools and machines in use rather than goods, processes and arts, trades and
    offices, diseases, anatomy, coins and money, measures, laws, plants and animals whose products were not
    traded, things of antiquity.
- goods: for commodity or source, up to 3 English names of the traded goods as a 19th-century customs ledger or
  price current would write them ("Arrack", "Kerseys", "Spermaceti"); [] for not_trade.
- groups: up to 2 commodity groups of those goods, from the list of groups below (each with some of its
  goods); choose by what the good is, e.g. a woollen stuff is woven_fabrics_apparel, a cheese dairy_eggs, a red
  earth used as paint natural_dyestuffs or industrial_minerals; [] for not_trade.
- conf: "high", "medium" or "low".
Decide from the opening and your knowledge of period trade."""

INSTRUCTIONS_B = """You are linking articles of the Encyclopaedia Britannica (editions 1771-1860) to the
concepts of a vocabulary of British overseas trade. The input has one commodity group of the vocabulary with
its concepts (id, label, other names), and articles about a traded good or the plant, animal or mineral it
comes from. A first reader named the goods of each article ("goods").

For EVERY article, list the concepts of this group it concerns, each with a relation:
- "about": the article is about this good (ARRACK for a concept "Spirits Arrack"; CYDER for "Cider").
- "broader": the article is about a wider class of goods that includes it.
- "narrower": the article is about one particular sort of it (TOKAY for "Wine"; KERSEY for "Woollen Cloth").
- "source": the article is about the plant, animal or mineral it comes from.
and conf "high", "medium" or "low". Link only concepts of the list; give links [] when none fits. An article may
link several concepts. If the good the article is about has no concept here that is the same good, put its
trade name in new_good; otherwise new_good is null."""


def group_guide(groups):
    lines = []
    for g in sorted(groups):
        labs = sorted({c["label"] for c in groups[g].values() if len(c["label"]) >= 4}, key=lambda x: (len(x), x))[:8]
        lines.append(f"  {g}: {', '.join(labs)}")
    return "\n\nCommodity groups:\n" + "\n".join(lines)


def wdir(args):
    d = Path(args.workdir) / "commodities_articles"
    d.mkdir(parents=True, exist_ok=True)
    return d


def concepts_by_group(gaz_path):
    out = defaultdict(dict)
    for g in csv.DictReader(open(gaz_path), delimiter="\t"):
        grp = g["commodity_group"].replace("htc:grp_", "")
        c = out[grp].setdefault(g["concept_id"], {"id": g["concept_id"], "label": g["pref_label"], "names": []})
        if g["form_type"] in ("altLabel", "text_form") and g["surface_form"] != g["pref_label"] and len(c["names"]) < 4:
            c["names"].append(g["surface_form"])
    return out


def cmd_pool(args):
    import duckdb
    con = duckdb.connect(str(ROOT / "britannica.duckdb"), read_only=True)
    tags = {k: (d, e) for k, d, e in con.execute("select lineage_key, primary_domain, entity_type from tags").fetchall()}
    linked = {r["ref"] for r in csv.DictReader(open(Path(args.workdir) / "commodity_links.tsv"), delimiter="\t")}
    lins = sorted(k for k, (d, e) in tags.items() if d in POOL_DOMAINS and e in POOL_TYPES)
    versions = article_versions(con, lins, tags, MIN_CHARS)
    st = Counter()
    with open(wdir(args) / "pool.jsonl", "w") as fh:
        i = 0
        for lk in sorted(versions):
            for v in versions[lk].values():
                if set(v["refs"]) & linked:
                    st["already_linked"] += 1
                    continue
                fh.write(json.dumps({"i": i, "a": v["a"], "headword": v["headword"], "years": v["years"],
                                     "tag": v["domain"], "entity_type": v["entity_type"], "chars": v["chars"],
                                     "refs": v["refs"], "opening": v["opening"]}, ensure_ascii=False) + "\n")
                st[v["entity_type"]] += 1
                i += 1
    print(f"{len(lins)} lineages in the pool subjects; versions written: {dict(st)}")


def load(path):
    return [json.loads(l) for l in open(path)] if path.exists() else []


def schema_a(groups):
    return {"type": "object", "additionalProperties": False, "required": ["decisions"],
            "properties": {"decisions": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["a", "kind", "goods", "groups", "conf"],
                "properties": {"a": {"type": "string"},
                               "kind": {"type": "string", "enum": ["commodity", "source", "not_trade"]},
                               "goods": {"type": "array", "items": {"type": "string"}},
                               "groups": {"type": "array", "items": {"type": "string", "enum": groups}},
                               "conf": {"type": "string", "enum": ["high", "medium", "low"]}}}}}}


def schema_b(concept_ids):
    return {"type": "object", "additionalProperties": False, "required": ["decisions"],
            "properties": {"decisions": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["a", "links", "new_good"],
                "properties": {"a": {"type": "string"}, "new_good": {"type": ["string", "null"]},
                               "links": {"type": "array", "items": {
                                   "type": "object", "additionalProperties": False,
                                   "required": ["concept", "rel", "conf"],
                                   "properties": {"concept": {"type": "string", "enum": concept_ids},
                                                  "rel": {"type": "string", "enum": RELS[:4]},
                                                  "conf": {"type": "string", "enum": ["high", "medium", "low"]}}}}}}}}}


def cmd_a_batches(args):
    pool = load(wdir(args) / "pool.jsonl")
    done = {d["a"] for d in load(wdir(args) / "a_decisions.jsonl")}
    todo = [p for p in pool if p["a"] not in done]
    prefix = "batch"
    if args.sample:
        random.seed(args.seed)
        todo = sorted(random.sample(todo, args.sample), key=lambda p: p["i"])
        prefix = "pilot"
    bdir = wdir(args) / "a_batches"
    bdir.mkdir(exist_ok=True)
    n = 0
    for n, k in enumerate(range(0, len(todo), args.size)):
        chunk = [{x: p[x] for x in ("a", "headword", "years", "tag", "opening")} for p in todo[k:k + args.size]]
        (bdir / f"{prefix}_{n:04d}.json").write_text(json.dumps(chunk, ensure_ascii=False))
    print(f"{n + 1 if todo else 0} batches, {len(todo)} article versions")


def cmd_b_batches(args):
    """One batch per (group, slice of articles): the group's concepts with the articles step A placed there."""
    groups = concepts_by_group(args.gazetteer)
    pool = {p["a"]: p for p in load(wdir(args) / "pool.jsonl")}
    done = {(d["group"], d["a"]) for d in load(wdir(args) / "b_decisions.jsonl")}
    by_g = defaultdict(list)
    for d in load(wdir(args) / "a_decisions.jsonl"):
        if d["kind"] == "not_trade" or d["conf"] == "low":
            continue
        for g in d["groups"]:
            if g in groups and (g, d["a"]) not in done:
                p = pool[d["a"]]
                by_g[g].append({"a": d["a"], "headword": p["headword"], "years": p["years"], "kind": d["kind"],
                                "goods": d["goods"], "opening": p["opening"]})
    bdir = wdir(args) / "b_batches"
    bdir.mkdir(exist_ok=True)
    n = 0
    for g in sorted(by_g):
        concepts = sorted(groups[g].values(), key=lambda c: c["label"])
        for k in range(0, len(by_g[g]), args.size):
            (bdir / f"{g}__{k // args.size:03d}.json").write_text(json.dumps(
                {"group": g, "concepts": concepts, "articles": by_g[g][k:k + args.size]}, ensure_ascii=False))
            n += 1
    print(f"{n} batches, {sum(len(v) for v in by_g.values())} (group, article) pairs in {len(by_g)} groups")


def cmd_b_regroup(args):
    """Leads whose name is already a form of a concept: step A read the article into another group, so step B
    never saw that concept. Match those articles again, in the concept's own group."""
    groups = concepts_by_group(args.gazetteer)
    group_of = {c: g for g, cs in groups.items() for c in cs}
    pool = {p["a"]: p for p in load(wdir(args) / "pool.jsonl")}
    goods = {d["a"]: d for d in load(wdir(args) / "a_decisions.jsonl")}
    done = {(d["group"], d["a"]) for d in load(wdir(args) / "b_decisions.jsonl")}
    by_g = defaultdict(list)
    for r in csv.DictReader(open(Path(args.workdir) / "commodity_new_goods.tsv"), delimiter="\t"):
        if not r["in_vocabulary_as"]:
            continue
        g = group_of[r["in_vocabulary_as"].split()[0]]
        for a in r["versions"].split("; "):
            if (g, a) not in done and a not in {x["a"] for x in by_g[g]}:
                p = pool[a]
                by_g[g].append({"a": a, "headword": p["headword"], "years": p["years"], "kind": goods[a]["kind"],
                                "goods": goods[a]["goods"], "opening": p["opening"]})
    bdir = wdir(args) / "b_batches"
    bdir.mkdir(exist_ok=True)
    names = []
    for g in sorted(by_g):
        name = f"{g}__regroup"
        (bdir / f"{name}.json").write_text(json.dumps(
            {"group": g, "concepts": sorted(groups[g].values(), key=lambda c: c["label"]), "articles": by_g[g]},
            ensure_ascii=False))
        names.append(name)
    print(f"{len(names)} batches, {sum(len(v) for v in by_g.values())} (group, article) pairs")
    print("--only " + ",".join(names))


def run(args, stage):
    from concurrent.futures import ThreadPoolExecutor
    key = os.environ.get("OPENROUTER_API_KEY") or Path(args.key_file).expanduser().read_text().strip()
    w = wdir(args)
    by_group = concepts_by_group(args.gazetteer)
    groups = sorted(by_group)
    dec_path = w / f"{stage}_decisions.jsonl"
    lock, tot = threading.Lock(), Counter()
    todo = sorted((w / f"{stage}_batches").glob("*.json"))
    if args.only:
        todo = [b for b in todo if b.stem in args.only.split(",")]

    def one(b):
        batch = json.loads(b.read_text())
        if stage == "a":
            allowed = {x["a"] for x in batch}
            done = {d["a"] for d in load(dec_path)}
            if allowed <= done:
                return
            instr, schema = INSTRUCTIONS_A + group_guide(by_group), schema_a(groups)
        else:
            allowed = {x["a"] for x in batch["articles"]}
            done = {d["a"] for d in load(dec_path) if d["group"] == batch["group"]}
            if allowed <= done:
                return
            instr, schema = INSTRUCTIONS_B, schema_b([c["id"] for c in batch["concepts"]])
        t = time.time()
        for attempt in range(3):
            try:
                rows, usage = call_api(args, key, batch, instr, schema)
                break
            except Exception as e:  # noqa: BLE001 - retry, then leave the batch undone
                err = e
                time.sleep(5 * (attempt + 1))
        else:
            print(f"{b.name}: failed ({err})", file=sys.stderr, flush=True)
            return
        with lock:
            st = Counter()
            seen = {d["a"] for d in load(dec_path) if stage == "a" or d["group"] == batch["group"]}
            with open(dec_path, "a") as fh:
                for r in rows:
                    if r["a"] not in allowed or r["a"] in seen:
                        st["bad_or_dup"] += 1
                        continue
                    seen.add(r["a"])
                    if stage == "b":
                        r["group"] = batch["group"]
                    r["executor"] = f"api:{args.model}"
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
                    st["added"] += 1
            st["missing"] = len(allowed - seen)
            tot.update(st)
            tot["cost_usd_x1e6"] += int(1e6 * (usage.get("cost") or 0))
            with open(w / "usage.jsonl", "a") as fh:
                fh.write(json.dumps({"stage": stage, "batch": b.name, "usage": usage,
                                     "seconds": round(time.time() - t)}) + "\n")
            print(f"{b.name}: {dict(st)} in {time.time() - t:.0f}s, cost {usage.get('cost')}", flush=True)

    with ThreadPoolExecutor(args.workers) as ex:
        list(ex.map(one, todo))
    print(dict(tot))


# read by hand: decisions refused (group, version prefix) -> reason
REFUSED = {("customs_residuals", "GADUS~"): "the cod genus taken as 'about' Whiting (htc:2039, fish or chalk "
                                          "unknown) and Oil N.E.S.; a genus is a source, never the good"}

LINK_COLUMNS = ["concept_id", "commodity", "relation", "conf", "group", "goods_named", "edition", "year",
                "headword", "version", "version_chars", "ref", "article_url", "executor"]


def cmd_apply(args):
    groups = concepts_by_group(args.gazetteer)
    label = {c["id"]: c["label"] for g in groups.values() for c in g.values()}
    pool = {p["a"]: p for p in load(wdir(args) / "pool.jsonl")}
    goods = {d["a"]: d for d in load(wdir(args) / "a_decisions.jsonl")}
    accept = set(args.accept.split(","))
    rows, new, st = {True: []}, [], Counter()
    rows[False] = []
    for d in load(wdir(args) / "b_decisions.jsonl"):
        p = pool[d["a"]]
        if any(d["group"] == g and d["a"].startswith(v) for g, v in REFUSED):
            st["refused_by_hand"] += 1
            continue
        for l in d["links"]:
            st[f"{l['rel']}:{l['conf']}"] += 1
            for ref in p["refs"]:
                eb = ref.split("_")[0]
                rows[l["conf"] in accept].append({
                    "concept_id": l["concept"], "commodity": label[l["concept"]], "relation": l["rel"],
                    "conf": l["conf"], "group": d["group"], "goods_named": "; ".join(goods[d["a"]]["goods"]),
                    "edition": eb, "year": EDITION_YEAR[eb], "headword": p["headword"], "version": d["a"],
                    "version_chars": p["chars"], "ref": ref, "article_url": article_url(ref),
                    "executor": d["executor"]})
        if d["new_good"]:
            new.append({"new_good": d["new_good"], "group": d["group"], "kind": goods[d["a"]]["kind"],
                        "headword": p["headword"], "years": ",".join(map(str, sorted(set(p["years"])))),
                        "linked_concepts": "; ".join(f"{l['concept']} {l['rel']}" for l in d["links"]),
                        "version": d["a"], "article_url": article_url(p["refs"][-1]),
                        "opening": p["opening"][:200]})
    accepted = defaultdict(set)  # version -> concepts linked at an accepted confidence
    for r in rows[True]:
        accepted[r["version"]].add(r["concept_id"])
    for ok, name in ((True, "commodity_links_from_articles.tsv"), (False, "commodity_links_from_articles_review.tsv")):
        rs = sorted(rows[ok], key=lambda r: (r["concept_id"], r["relation"], r["headword"], r["year"]))
        with open(Path(args.workdir) / name, "w", newline="") as fh:
            w = csv.DictWriter(fh, LINK_COLUMNS, delimiter="\t", lineterminator="\n")
            w.writeheader()
            w.writerows(rs)
        print(f"{name}: {len(rs)} rows, {len({r['concept_id'] for r in rs})} concepts, "
              f"{len({r['version'] for r in rs})} versions")
    # one row per good named (normalised), with every article that names it; a name the gazetteer already
    # has (in any group) is marked, since step A may have placed the good in another group
    forms = {}
    for g in csv.DictReader(open(args.gazetteer), delimiter="\t"):
        forms.setdefault(norm(g["surface_form"]), f"{g['concept_id']} {g['pref_label']}")
    merged = {}
    for r in new:
        k = norm(r["new_good"])
        m = merged.setdefault(k, {"new_good": r["new_good"], "in_vocabulary_as": forms.get(k) or forms.get(k.rstrip("S"), ""),
                                  "groups": set(), "headwords": set(), "years": set(), "linked_concepts": set(),
                                  "versions": [], "article_url": r["article_url"], "opening": r["opening"]})
        m["groups"].add(r["group"])
        m["headwords"].add(r["headword"])
        m["years"].update(r["years"].split(","))
        m["linked_concepts"].update(x for x in r["linked_concepts"].split("; ") if x)
        m["versions"].append(r["version"])
    out, resolved = [], []
    for m in merged.values():
        cid = m["in_vocabulary_as"].split()[0] if m["in_vocabulary_as"] else None
        if cid and all(cid in accepted[a] for a in m["versions"]):
            resolved.append(m["new_good"])  # the regroup step linked every article that names it
            continue
        out.append({**m, "groups": "; ".join(sorted(m["groups"])), "headwords": "; ".join(sorted(m["headwords"])),
                    "years": ",".join(sorted(m["years"])), "linked_concepts": "; ".join(sorted(m["linked_concepts"])),
                    "versions": "; ".join(sorted(set(m["versions"])))})
    out.sort(key=lambda r: (bool(r["in_vocabulary_as"]), r["groups"], r["new_good"].lower()))
    cols = ["new_good", "in_vocabulary_as", "groups", "headwords", "years", "linked_concepts", "versions",
            "article_url", "opening"]
    with open(Path(args.workdir) / "commodity_new_goods.tsv", "w", newline="") as fh:
        w = csv.DictWriter(fh, cols, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    print(f"commodity_new_goods.tsv: {len(out)} goods named ({sum(1 for r in out if r['in_vocabulary_as'])} "
          f"already in the gazetteer under that name), from {len(new)} (group, article) rows; "
          f"{len(resolved)} names left out, linked to their concept by the regroup step: {sorted(resolved)}")
    print(dict(sorted(st.items())))


def cmd_status(args):
    w = wdir(args)
    a = load(w / "a_decisions.jsonl")
    print(f"pool {len(load(w / 'pool.jsonl'))}; step A decided {len(a)}: "
          f"{dict(Counter((d['kind'], d['conf']) for d in a))}; step B decided {len(load(w / 'b_decisions.jsonl'))}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["pool", "a-batches", "a-run", "b-batches", "b-regroup", "b-run", "apply", "status"])
    ap.add_argument("--workdir", default=str(ROOT / "grounding"))
    ap.add_argument("--gazetteer", default=str(GAZ))
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--size", type=int, default=60)
    ap.add_argument("--only")
    ap.add_argument("--model", default="qwen/qwen4-35b-a3b")
    ap.add_argument("--api-url", default="https://openrouter.ai/api/v1")
    ap.add_argument("--key-file", default="~/.config/openrouter_key")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--reasoning", default=None)
    ap.add_argument("--accept", default="high,medium")
    args = ap.parse_args()
    {"pool": cmd_pool, "a-batches": cmd_a_batches, "b-batches": cmd_b_batches, "apply": cmd_apply,
     "status": cmd_status, "b-regroup": cmd_b_regroup, "a-run": lambda a: run(a, "a"), "b-run": lambda a: run(a, "b")}[args.cmd](args)


if __name__ == "__main__":
    main()
