#!/usr/bin/env python3
"""Link the commodities of the Open Empire trade vocabulary (htc: concepts) to Britannica articles.

Candidates come from names only: a commodity's preferred and other labels, the same with the trade
qualifier dropped ("Hemp Rough or Undressed" -> HEMP), one word of a longer name (OIL for "Linseed Oil
Pure"), and the genus of its Latin names (MYRISTICA for mace). They are leads; the LLM decides, from the
opening of each article, how the article relates to the commodity:
  about     the article is about this commodity (the good or substance traded under this name)
  broader   the article is about a wider class of goods that includes it (OIL for linseed oil)
  narrower  the article is about one sort of it
  source    the article is about the plant, animal or mineral it comes from (CANNABIS for hemp)
  other     a different thing of the same name (MACE the weapon), or not about the good

The unit decided is an article *version*: the records of one lineage whose openings agree, so that a
headword that changes subject between editions (MACE: the spice 1771-1860, the weapon 1797-1823) is
judged edition by edition, and a text reprinted across editions is judged once.

  python3 scripts/ground_commodities.py candidates          # writes grounding/commodities/items.jsonl
  python3 scripts/ground_commodities.py batches --sample 40 # pilot: one batch of 40 sampled concepts
  python3 scripts/ground_commodities.py prompt
  python3 scripts/ground_commodities.py run-api --reasoning low
  python3 scripts/ground_commodities.py status
  python3 scripts/ground_commodities.py apply               # grounding/commodity_links*.tsv
"""
import argparse
import csv
import json
import os
import random
import re
import sys
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAZ = ROOT.parent / "spark-drive-archive" / "human_trade" / "layer1_human" / "grounding" / "commodity_gazetteer.tsv"
EDITION_YEAR = {"EB.1": 1771, "EB.4": 1778, "EB.5": 1797, "EB.7": 1801, "EB.9": 1810,
                "EB.10": 1815, "EB.11": 1823, "EB.12": 1824, "EB.15": 1842, "EB.16": 1860}
QUAL = re.compile(r"\b(rough|undressed|dressed|pure|unmanufactured|manufactured|raw|refined|unrefined|"
                  r"of all sorts|all sorts|other sorts|not otherwise.*|wrought|unwrought|in bars|in pigs|"
                  r"ground|unground|whole|dried|salted|fresh)\b.*", re.I)
ONE_WORD_TYPES = {"thing", "species_taxon"}  # a single word of a longer name only leads to these articles
RELS = ["about", "broader", "narrower", "source", "other"]
OPENING = 320

INSTRUCTIONS = """You are linking the commodities of a vocabulary of British overseas trade (customs
categories and trade documents, 1800s) to articles of the Encyclopaedia Britannica, editions 1771-1860.

You get a JSON list of commodities. Each has an index i, its label, other names it was traded under, its
group and sector, Latin names of its source if known, and candidate articles. Each candidate (id "a")
is one version of a Britannica article: its headword, the years of the editions that printed this text,
the subject tag of the article, its length in characters and its opening.

For EVERY candidate of EVERY commodity, say how the article relates to the commodity:
- "about": the article's subject is this commodity: the good or substance traded under this name,
  whether the article treats it as a natural product, a drug of the materia medica or a manufacture.
  MACE "the second coat or covering of the kernel of the nutmeg" is about the commodity Mace. A plural
  or old spelling of the headword does not matter.
- "broader": the subject is a wider class of goods that includes this commodity (OIL for Linseed Oil;
  WINE for Port Wine; IRON for Iron in Bars; TIMBER for Oak Timber).
- "narrower": the subject is one particular sort of this commodity.
- "source": the subject is the plant, animal or mineral from which the commodity is obtained, or the
  genus of it (MYRISTICA for Mace; CANNABIS for Hemp; LINUM for Flax; the WALNUT tree for walnut timber).
- "other": anything else: a different thing of the same name (MACE the weapon; BELTS the Danish straits),
  a person, a place, a process or trade, or an article only loosely related to the good.

Give conf "high" when the opening settles it, "medium" when it is likely, "low" when you are guessing.
Decide from the opening and your knowledge of period trade usage. Return one decision for every i,
with one link for every candidate id of that commodity."""

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["decisions"],
    "properties": {"decisions": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["i", "links"],
        "properties": {
            "i": {"type": "integer"},
            "links": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["a", "rel", "conf"],
                "properties": {"a": {"type": "string"}, "rel": {"type": "string", "enum": RELS},
                               "conf": {"type": "string", "enum": ["high", "medium", "low"]}}}}}}}}}


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").upper())
    return re.sub(r"[^A-Z]", "", "".join(c for c in s if not unicodedata.combining(c)))


def keys(k):
    out = {k}
    if k.endswith("IES"):
        out.add(k[:-3] + "Y")
    if k.endswith("S"):
        out.add(k[:-1])
    return out


def wdir(args):
    d = Path(args.workdir) / "commodities"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cmd_candidates(args):
    import duckdb
    con = duckdb.connect(str(ROOT / "britannica.duckdb"), read_only=True)
    known = {k for (k,) in con.execute("select key from lineages").fetchall()}
    tags = {k: (d, e) for k, d, e in con.execute("select lineage_key, primary_domain, entity_type from tags").fetchall()}
    gaz = list(csv.DictReader(open(args.gazetteer), delimiter="\t"))
    concepts, pairs = {}, {}
    rank = {"full_name": 0, "name_less_qualifier": 1, "genus": 2, "one_word": 3}

    def add(c, k, how):
        if how == "one_word" and (len(k) < 4 or tags.get(k, ("", ""))[1] not in ONE_WORD_TYPES):
            return
        if k in known and len(k) >= 3:
            if (c, k) not in pairs or rank[how] < rank[pairs[(c, k)]]:
                pairs[(c, k)] = how

    for g in gaz:
        c = g["concept_id"]
        con_ = concepts.setdefault(c, {"concept": c, "label": g["pref_label"], "names": set(), "latin": set(),
                                       "group": g["commodity_group"].replace("htc:grp_", "").replace("_", " "),
                                       "sector": g["macro_sector"].replace("htc:sec_", "").replace("_", " "),
                                       "source_taxa": g["source_taxa"]})
        f, ft = g["surface_form"], g["form_type"]
        if ft == "latin_binomial":
            con_["latin"].add(f)
            for k in keys(norm(f.split()[0])):
                add(c, k, "genus")
            continue
        if f != g["pref_label"]:
            con_["names"].add(f)
        for k in keys(norm(f)):
            add(c, k, "full_name")
        b = QUAL.sub("", re.sub(r"\(.*?\)", "", f)).strip(" ,;-")
        for k in keys(norm(b)) | keys(norm(b.split(",")[0])):
            add(c, k, "name_less_qualifier")
        w = b.split()
        if len(w) > 1:
            for k in keys(norm(w[-1])) | keys(norm(w[0])):
                add(c, k, "one_word")

    versions = article_versions(con, sorted({k for _, k in pairs}), tags)
    vid = {v["a"]: v for vs in versions.values() for v in vs.values()}

    out = wdir(args)
    by_c = defaultdict(list)
    for (c, k), how in pairs.items():
        for v in versions.get(k, {}).values():
            by_c[c].append((how, v))
    n = 0
    with open(out / "items.jsonl", "w") as fh:
        for i, c in enumerate(sorted(by_c)):
            con_ = concepts[c]
            cands = sorted(by_c[c], key=lambda x: (rank[x[0]], x[1]["a"]))
            fh.write(json.dumps({
                "i": i, "concept": c, "label": con_["label"], "names": sorted(con_["names"])[:12],
                "latin": sorted(con_["latin"])[:6], "group": con_["group"], "sector": con_["sector"],
                "candidates": [{"a": v["a"], "via": how, "headword": v["headword"], "years": v["years"],
                                "tag": v["domain"], "chars": v["chars"], "refs": v["refs"],
                                "opening": v["opening"]} for how, v in cands]}, ensure_ascii=False) + "\n")
            n += len(cands)
    print(f"{len(by_c)} concepts, {n} (concept, version) candidates, {len(vid)} versions "
          f"of {len(versions)} lineages; by match: {dict(Counter(pairs.values()))}")


def article_versions(con, lineage_keys, tags, min_chars=40):
    """lineage -> {opening key -> version}: the records of a lineage whose openings agree (first 70 letters),
    in edition order; cross-references and compound headwords filed under the lineage are left out."""
    recs = con.execute("""select a.ref, a.eb, a.headword, a.base_headword, a.char_count, a.lineage_key, t.body
                          from articles a join article_text t using (ref)
                          where a.lineage_key in (select unnest(?)) and not a.is_cross_reference
                            and a.char_count >= ?""", [list(lineage_keys), min_chars]).fetchall()
    versions = defaultdict(dict)
    for ref, eb, hw, base, chars, lk, body in sorted(recs, key=lambda r: EDITION_YEAR[r[1]]):
        if not ({norm(hw), norm(base)} & ({lk} | keys(lk) | {lk + "S", lk + "ES"})):
            continue  # a compound headword filed under the lineage (BLACK SEA under BLACK)
        text = re.sub(r"\s+", " ", body or "")
        vkey = re.sub(r"[^a-z]", "", text.lower())[:70]
        v = versions[lk].setdefault(vkey, {"headword": hw, "refs": [], "years": [], "chars": 0, "opening": text[:OPENING]})
        v["refs"].append(ref)
        v["years"].append(EDITION_YEAR[eb])
        v["chars"] = max(v["chars"], chars)
    for lk, vs in versions.items():
        for n, v in enumerate(vs.values(), 1):
            v["a"] = f"{lk}~{n}"
            v["domain"] = tags.get(lk, ("", ""))[0]
            v["entity_type"] = tags.get(lk, ("", ""))[1]
    return versions


def load_items(args):
    return [json.loads(l) for l in open(wdir(args) / "items.jsonl")]


def for_model(it):
    return {"i": it["i"], "commodity": it["label"], "other_names": it["names"], "latin": it["latin"],
            "group": it["group"], "sector": it["sector"],
            "candidates": [{"a": c["a"], "headword": c["headword"], "years": c["years"], "tag": c["tag"],
                            "chars": c["chars"], "opening": c["opening"]} for c in it["candidates"]]}


def cmd_batches(args):
    items = load_items(args)
    bdir = wdir(args) / "batches"
    bdir.mkdir(exist_ok=True)
    if args.sample:
        random.seed(args.seed)
        items = random.sample(items, args.sample)
        items.sort(key=lambda x: x["i"])
        batches = [items]
        prefix = "pilot"
    else:
        done = decided(args)
        items = [it for it in items if it["i"] not in done]
        batches, cur, size = [], [], 0
        for it in items:  # pack by candidate count, not by commodity count
            if cur and (len(cur) >= args.size or size + len(it["candidates"]) > args.max_cands):
                batches.append(cur)
                cur, size = [], 0
            cur.append(it)
            size += len(it["candidates"])
        if cur:
            batches.append(cur)
        prefix = "batch"
    for n, b in enumerate(batches):
        (bdir / f"{prefix}_{n:04d}.json").write_text(json.dumps([for_model(it) for it in b], ensure_ascii=False))
    print(f"{len(batches)} batches, {sum(len(b) for b in batches)} commodities, "
          f"{sum(len(it['candidates']) for b in batches for it in b)} candidates")


def decided(args):
    p = wdir(args) / "decisions.jsonl"
    return {d["i"] for d in map(json.loads, open(p))} if p.exists() else set()


def merge(args, rows, executor, usage):
    items = {it["i"]: it for it in load_items(args)}
    done = decided(args)
    st = Counter()
    with open(wdir(args) / "decisions.jsonl", "a") as fh:
        for r in rows:
            it = items.get(r.get("i"))
            if not it:
                st["bad_i"] += 1
                continue
            if it["i"] in done:
                st["already"] += 1
                continue
            allowed = {c["a"] for c in it["candidates"]}
            links = [l for l in r["links"] if l["a"] in allowed]
            st["bad_a"] += len(r["links"]) - len(links)
            st["missing_a"] += len(allowed - {l["a"] for l in links})
            fh.write(json.dumps({"i": it["i"], "concept": it["concept"], "links": links, "executor": executor},
                                ensure_ascii=False) + "\n")
            done.add(it["i"])
            st["added"] += 1
    return st


def call_api(args, key, batch, instructions=INSTRUCTIONS, schema=SCHEMA):
    import urllib.request
    body = {"model": args.model, "temperature": 0,
            "messages": [{"role": "system", "content": instructions},
                         {"role": "user", "content": json.dumps(batch, ensure_ascii=False)}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "decisions", "strict": True,
                                                                       "schema": schema}},
            "usage": {"include": True}}
    if args.reasoning == "off":
        body["reasoning"] = {"enabled": False}
    elif args.reasoning:
        body["reasoning"] = {"effort": args.reasoning}
    req = urllib.request.Request(args.api_url + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    resp = json.load(urllib.request.urlopen(req, timeout=900))
    txt = resp["choices"][0]["message"]["content"]
    txt = txt.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    return json.loads(txt)["decisions"], resp.get("usage", {})


def cmd_run_api(args):
    from concurrent.futures import ThreadPoolExecutor
    key = os.environ.get("OPENROUTER_API_KEY") or Path(args.key_file).expanduser().read_text().strip()
    done = decided(args)
    todo = [b for b in sorted((wdir(args) / "batches").glob("*.json"))
            if not {x["i"] for x in json.loads(b.read_text())} <= done]
    if args.only:
        todo = [b for b in todo if b.stem in args.only.split(",")]
    if args.count:
        todo = todo[: args.count]
    lock, tot = threading.Lock(), Counter()

    def one(b):
        batch = json.loads(b.read_text())
        t = time.time()
        for attempt in range(3):
            try:
                rows, usage = call_api(args, key, batch)
                break
            except Exception as e:  # noqa: BLE001 - retry, then leave the batch undone
                err = e
                time.sleep(5 * (attempt + 1))
        else:
            print(f"{b.name}: failed ({err})", file=sys.stderr, flush=True)
            return
        with lock:
            st = merge(args, rows, f"api:{args.model}", usage)
            tot.update(st)
            for k in ("prompt_tokens", "completion_tokens"):
                tot[k] += usage.get(k, 0)
            tot["cost_usd_x1e6"] += int(1e6 * (usage.get("cost") or 0))
            with open(wdir(args) / "usage.jsonl", "a") as fh:
                fh.write(json.dumps({"batch": b.name, "usage": usage, "seconds": round(time.time() - t)}) + "\n")
            print(f"{b.name}: {dict(st)} in {time.time() - t:.0f}s, cost {usage.get('cost')}", flush=True)

    with ThreadPoolExecutor(args.workers) as ex:
        list(ex.map(one, todo))
    print(dict(tot))


SITE_ARTICLES = {  # as in build_wiki.py
    "EB.1": "https://jimclifford.ca/britannica-articles-1", "EB.4": "https://jimclifford.ca/britannica-articles-1",
    "EB.5": "https://jimclifford.ca/britannica-articles-1", "EB.7": "https://jimclifford.ca/britannica-articles-1",
    "EB.9": "https://jimclifford.ca/britannica-articles-3", "EB.10": "https://jimclifford.ca/britannica-articles-2",
    "EB.11": "https://jimclifford.ca/britannica-articles-2", "EB.12": "https://jimclifford.ca/britannica-articles-3",
    "EB.15": "https://jimclifford.ca/britannica-articles-4", "EB.16": "https://jimclifford.ca/britannica-articles-4"}
LINK_COLUMNS = ["concept_id", "commodity", "relation", "conf", "via", "edition", "year", "headword", "version",
                "version_chars", "ref", "article_url", "executor"]


def article_url(ref):
    file, line = ref.split(":")
    eb = file.split("_")[0]
    return f"{SITE_ARTICLES[eb]}/a/{eb}/{file.rsplit('_', 1)[-1].split('.jsonl')[0]}/{line}.html"


def cmd_apply(args):
    """One row per (commodity, article record) for every link not judged 'other'. Links at an accepted
    confidence go to commodity_links.tsv, the rest to commodity_links_review.tsv."""
    items = {it["i"]: it for it in load_items(args)}
    accept = set(args.accept.split(","))
    out = {True: [], False: []}
    st = Counter()
    for d in map(json.loads, open(wdir(args) / "decisions.jsonl")):
        it = items[d["i"]]
        cands = {c["a"]: c for c in it["candidates"]}
        for l in d["links"]:
            st[f"{l['rel']}:{l['conf']}"] += 1
            if l["rel"] == "other":
                continue
            c = cands[l["a"]]
            for ref in c["refs"]:
                eb = ref.split("_")[0]
                out[l["conf"] in accept].append({
                    "concept_id": it["concept"], "commodity": it["label"], "relation": l["rel"], "conf": l["conf"],
                    "via": c["via"], "edition": eb, "year": EDITION_YEAR[eb], "headword": c["headword"],
                    "version": c["a"], "version_chars": c["chars"], "ref": ref, "article_url": article_url(ref),
                    "executor": d["executor"]})
    for ok, name in ((True, "commodity_links.tsv"), (False, "commodity_links_review.tsv")):
        rows = sorted(out[ok], key=lambda r: (r["concept_id"], r["relation"], r["headword"], r["year"]))
        with open(Path(args.workdir) / name, "w", newline="") as fh:
            w = csv.DictWriter(fh, LINK_COLUMNS, delimiter="\t", lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        print(f"{name}: {len(rows)} rows, {len({r['concept_id'] for r in rows})} commodities")
    print(dict(sorted(st.items())))


def cmd_status(args):
    items = load_items(args)
    print(f"{len(decided(args))} / {len(items)} commodities decided")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["candidates", "batches", "prompt", "run-api", "status", "apply"])
    ap.add_argument("--workdir", default=str(ROOT / "grounding"))
    ap.add_argument("--gazetteer", default=str(GAZ))
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--size", type=int, default=40)
    ap.add_argument("--max-cands", type=int, default=160)
    ap.add_argument("--count", type=int, default=0)
    ap.add_argument("--only")
    ap.add_argument("--model", default="qwen/qwen4-35b-a3b")
    ap.add_argument("--api-url", default="https://openrouter.ai/api/v1")
    ap.add_argument("--key-file", default="~/.config/openrouter_key")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--reasoning", default=None)
    ap.add_argument("--accept", default="high,medium")
    args = ap.parse_args()
    if args.cmd == "prompt":
        print(INSTRUCTIONS)
        return
    {"candidates": cmd_candidates, "batches": cmd_batches, "run-api": cmd_run_api, "status": cmd_status,
     "apply": cmd_apply}[args.cmd](args)


if __name__ == "__main__":
    main()
