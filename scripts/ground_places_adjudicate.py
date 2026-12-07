#!/usr/bin/env python3
"""Tier 2 of place grounding: LLM adjudication of the review queue.

The deterministic matcher (ground_places_match.py) leaves senses in `review` when it has
same-name Wikidata candidates but cannot tell which one, if any, is the place the article
describes. This script packs those senses into batch files (article openings + scored
candidates), runs or collects an LLM's choice for each, validates it against the batch, and
folds accepted choices back into the grounding outputs.

  batches   build grounding/adjudicate/batches/batch_NNNN.json + items.jsonl (global index i)
  prompt    print the adjudication instructions (shared by every executor)
  status    batches / items decided so far
  next      print the next K batch paths with undecided items (for an agent fan-out)
  merge     fold an agent result file ({"decisions":[...]} or [...]) into decisions.jsonl
  run-local adjudicate undecided batches with a local Ollama model (on spark)
  run-api   adjudicate undecided batches through an OpenAI-compatible API (default OpenRouter),
            several batches in parallel; key from --key-file or $OPENROUTER_API_KEY
  apply     write place_senses_adjudicated.jsonl, place_record_qids_llm.tsv and
            place_identified_names.tsv (the model's modern name where no candidate fits)

--tier modern runs the same steps on the candidates ground_places_modern.py found from those
modern names (adjudicate_modern/, a warning that the names were guesses is added to the
instructions); its apply starts from place_senses_adjudicated.jsonl and writes
place_senses_grounded.jsonl and place_record_qids_all.tsv (all three tiers).

Decisions are keyed by the global index i; the sense id and the allowed QIDs come from
items.jsonl, never from the model. A choice outside the item's candidates is dropped.
"""
import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EDITION_YEAR = {"EB.1": 1771, "EB.4": 1778, "EB.5": 1797, "EB.7": 1801, "EB.9": 1810,
                "EB.10": 1815, "EB.11": 1823, "EB.12": 1824, "EB.15": 1842, "EB.16": 1860}

INSTRUCTIONS = """You are linking place articles of the Encyclopaedia Britannica (editions 1771-1860)
to Wikidata items. For each article you get:
  h     the headword
  years the editions in which this article appears
  kind  the place type the article's opening uses (settlement, admin, island, river, water,
        relief) or null
  pt    the latitude/longitude the article prints, if any (period figures, sometimes misread:
        trust it to a few degrees, not exactly)
  text  the opening of the article (one or two editions)
  c     candidate Wikidata items with the same or a similar name: q (QID), name, desc,
        at (lat,lon of the item), km (distance from pt), sl (number of Wikipedia sitelinks)

Decide for EACH article which candidate, if any, is the place the article describes.
  choice = the candidate's q          the candidate is that place
         = "none"                     it is a place, but no candidate is it
         = "not_place"                the article is not about one geographic place (a person,
                                      a people, a term, a festival, an office, several places)
  conf   = "high" | "medium" | "low"  how sure you are of the choice
  modern_name, country = when choice is "none" and you can identify the place, its present
         standard English name and present country (e.g. CABO DE ISTRIA -> "Koper",
         "Slovenia"; BOSNASERAJO -> "Sarajevo", "Bosnia and Herzegovina"); otherwise null.

Rules
- Use your knowledge of historical geography: period names (Hindostan, Livonia, Lower Guinea,
  Mingrelia), old spellings, and towns now known by another name.
- The candidate must fit what the article says: the region or country named in the text, and
  pt when given (a candidate thousands of km from pt is a different place of the same name).
  Same-name places in other countries are the commonest trap; when the text gives no location
  at all and several candidates are plausible, choose "none" or use conf "low".
- Match the type: a town article -> the town/city item, not a parish, municipality, district,
  station, castle or building, unless that is the only item for the place; a river article ->
  the river; an island -> the island; a county or province -> that division; a mountain -> the
  mountain. If both a city and its municipality exist, prefer the city.
- Ancient places (Greek or Roman towns, "anciently called") -> the ancient site/city item if
  present; the modern successor only when the article treats them as the same place.
- Be conservative. A wrong link is worse than no link. Use "high" only when name, location and
  type all agree.
- Return one decision for EVERY article i in the batch, with the same i.
"""

DECISION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["decisions"],
    "properties": {"decisions": {"type": "array", "items": {
        "type": "object",
        "additionalProperties": False,
        "required": ["i", "choice", "conf", "modern_name", "country"],
        "properties": {
            "i": {"type": "integer"},
            "choice": {"type": "string"},
            "conf": {"type": "string", "enum": ["high", "medium", "low"]},
            "modern_name": {"type": ["string", "null"]},
            "country": {"type": ["string", "null"]},
        }}}},
}


MODERN_NOTE = """
Note for this batch: the candidates were found by looking up a modern name that an earlier
reader GUESSED for each article. The guess may be wrong (a neighbouring town, a later
foundation, the wrong river reach), so the candidates may all be wrong. Judge each candidate only
against what the article itself says (region, neighbouring places, rivers, distances, pt);
choose "none" unless the article's description really fits that item.
"""

NAMING_INSTRUCTIONS = """You are identifying the places described in articles of the Encyclopaedia Britannica
(editions 1771-1860). No Wikidata item with the headword's spelling was found for these
articles, usually because the headword is a period spelling or transliteration (BOSNASERAJO =
Sarajevo, ALBOURG = Aalborg, ATCHAFALYA = Atchafalaya River, Hindustani and Persian towns).
For each article you get:
  h     the headword
  years the editions in which this article appears
  kind  the place type the article's opening uses (settlement, admin, island, river, water,
        relief) or null
  pt    the latitude/longitude the article prints, if any (period figures, sometimes misread)
  text  the opening of the article (one or two editions)

For EACH article:
  choice = "none"       it is about one geographic place (identified or not)
         = "not_place"  it is not about one geographic place (a person, a people, a term, a
                        festival, an office, a plant or animal, several places of one name)
  modern_name = the place's present standard name, in the form English Wikipedia uses for its
         article title ("Sarajevo", "Atchafalaya River", "Aalborg", "Leptis Magna",
         "Gulf of Paria"); null if you cannot identify the specific place
  country = the present country it lies in (for a region spanning several, the main one)
  conf  = "high" | "medium" | "low": how sure you are that modern_name is this place

Rules
- Use the article's own evidence: the region it names, neighbouring towns and rivers,
  distances, pt. Period names: Hindostan = India, Tartary, Barbary, Negroland, Livonia, etc.
- For an ancient place give the ancient site's usual English name (Wikipedia title) when it has
  one; if the article says what it is now called, the modern place is acceptable.
- Do NOT guess a similar-sounding place. If you cannot tell which place it is, modern_name =
  null. A wrong name is worse than none.
- Return one decision for EVERY article i in the batch, with the same i.
"""

TIERS = {  # tier -> adjudicate dir, candidate senses, base senses for apply, method, outputs
    "review": dict(adir="adjudicate", cands="place_senses_wikidata.jsonl",
                   base="place_senses_wikidata.jsonl", method="llm_adjudicated",
                   out_senses="place_senses_adjudicated.jsonl", out_records="place_record_qids_llm.tsv",
                   out_names="place_identified_names.tsv", note=""),
    "modern": dict(adir="adjudicate_modern", cands="place_senses_modern.jsonl",
                   base="place_senses_adjudicated.jsonl", method="llm_modern_name",
                   out_senses="place_senses_tier3.jsonl", out_records="place_record_qids_tier3.tsv",
                   out_names=None, note=MODERN_NOTE),
    # senses that never had a candidate: ask only for the modern name, then look that up
    "naming": dict(adir="adjudicate_naming", cands="place_senses_tier3.jsonl", queue_status="no_candidate",
                   base="place_senses_tier3.jsonl", method="llm_naming",
                   out_senses="place_senses_tier4.jsonl", out_records=None,
                   out_names="place_identified_names_nc.tsv", instructions=NAMING_INSTRUCTIONS),
    "modern_nc": dict(adir="adjudicate_modern_nc", cands="place_senses_modern_nc.jsonl",
                      base="place_senses_tier4.jsonl", method="llm_modern_name", queue_status="review",
                      apply_status="no_candidate",
                      out_senses="place_senses_grounded.jsonl", out_records="place_record_qids_all.tsv",
                      out_names=None, note=MODERN_NOTE),
}


def instructions(args):
    T = TIERS[args.tier]
    return T.get("instructions") or INSTRUCTIONS + T["note"]


def wd(args):
    return Path(args.workdir)


def adir(args):
    return wd(args) / TIERS[args.tier]["adir"]


def fmt_pt(p):
    if not p:
        return None
    lat, lon = p
    return f"{abs(lat):.2f}{'N' if lat >= 0 else 'S'} {abs(lon):.2f}{'E' if lon >= 0 else 'W'}"


def years(eds):
    ys = sorted(EDITION_YEAR.get(e, 0) for e in eds)
    return str(ys[0]) if len(ys) == 1 else f"{ys[0]}-{ys[-1]}"


def cmd_batches(args):
    senses = [json.loads(l) for l in open(wd(args) / TIERS[args.tier]["cands"])]
    want = TIERS[args.tier].get("queue_status", "review")
    queue = [s for s in senses if s["status"] == want and (s.get("top") or want != "review")]
    queue.sort(key=lambda s: s["sense_id"])
    # second opening: the latest edition's record, when it reads differently
    recs = {}
    for l in open(wd(args) / "place_records.jsonl"):
        r = json.loads(l)
        recs[r["ref"]] = r
    out = adir(args) / "batches"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("batch_*.json"):
        old.unlink()
    items = []
    for i, s in enumerate(queue):
        refs = s["refs"] if isinstance(s["refs"], list) else json.loads(s["refs"].replace("'", '"'))
        texts = [s["opening"][:300]]
        last = [recs[r] for r in refs if r in recs]
        if last:
            lo = max(last, key=lambda r: r["year"])["opening"][:300]
            if lo[:60] != texts[0][:60]:
                texts.append(lo)
        cands = []
        for c in s.get("top") or []:
            e = {"q": c["qid"], "name": c["label"] or "(no English label)",
                 "desc": (c["desc"] or "")[:110], "sl": c["sitelinks"]}
            if c.get("wd_coords"):
                e["at"] = f"{c['wd_coords'][0]:.1f},{c['wd_coords'][1]:.1f}"
            if c.get("km") is not None:
                e["km"] = round(c["km"])
            cands.append(e)
        items.append({"i": i, "sense_id": s["sense_id"], "allowed": [c["qid"] for c in s.get("top") or []],
                      "payload": {"i": i, "h": s["display"], "years": years(s["editions"]),
                                  "kind": s["kind"], "pt": fmt_pt(s["coords"]), "text": texts,
                                  "c": cands}})
        if not cands:
            del items[-1]["payload"]["c"]
    with open(adir(args) / "items.jsonl", "w") as fh:
        for it in items:
            fh.write(json.dumps({k: it[k] for k in ("i", "sense_id", "allowed")}) + "\n")
    n = 0
    for b in range(0, len(items), args.size):
        chunk = [it["payload"] for it in items[b:b + args.size]]
        (out / f"batch_{b // args.size:04d}.json").write_text(json.dumps(chunk, ensure_ascii=False))
        n += 1
    print(f"{len(items)} items in {n} batches of <= {args.size} -> {out}")


def load_items(args):
    return {it["i"]: it for it in map(json.loads, open(adir(args) / "items.jsonl"))}


def decided(args):
    p = adir(args) / args.decisions
    return {json.loads(l)["i"] for l in open(p)} if p.exists() else set()


def batch_ids(path):
    return {x["i"] for x in json.loads(path.read_text())}


def undone_batches(args):
    done = decided(args)
    return [b for b in sorted((adir(args) / "batches").glob("batch_*.json"))
            if not batch_ids(b) <= done]


def merge_rows(args, rows, executor):
    items = load_items(args)
    done = decided(args)
    st = Counter()
    with open(adir(args) / args.decisions, "a") as fh:
        for d in rows:
            i = d.get("i")
            if i not in items:
                st["unknown_i"] += 1
                continue
            if i in done:
                st["already"] += 1
                continue
            ch = (d.get("choice") or "").strip()
            if ch not in ("none", "not_place") and ch not in items[i]["allowed"]:
                st["invalid_choice"] += 1
                continue
            rec = {"i": i, "sense_id": items[i]["sense_id"], "choice": ch,
                   "conf": d.get("conf"), "modern_name": d.get("modern_name"),
                   "country": d.get("country"), "executor": executor}
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            done.add(i)
            st["added"] += 1
    return st


def cmd_status(args):
    bs = sorted((adir(args) / "batches").glob("batch_*.json"))
    done = decided(args)
    total = sum(len(batch_ids(b)) for b in bs)
    print(f"batches {len(bs) - len(undone_batches(args))}/{len(bs)} done | "
          f"items decided {len(done)}/{total}")


def cmd_next(args):
    print(" ".join(str(b) for b in undone_batches(args)[: args.count]))


def cmd_merge(args):
    raw = json.loads(Path(args.inbox).read_text())
    rows = raw.get("decisions", raw) if isinstance(raw, dict) else raw
    if rows and isinstance(rows[0], list):  # list of per-batch lists
        rows = [d for r in rows for d in r]
    print(dict(merge_rows(args, rows, args.executor)))
    cmd_status(args)


def cmd_run_local(args):
    import urllib.request
    todo = undone_batches(args)
    if args.only:
        todo = [b for b in todo if b.stem in args.only.split(",")]
    if args.count:
        todo = todo[: args.count]
    schema = DECISION_SCHEMA
    for b in todo:
        batch = json.loads(b.read_text())
        body = {"model": args.model, "stream": False, "format": schema,
                "options": {"temperature": 0, "num_ctx": 32768},
                "messages": [{"role": "system", "content": instructions(args)},
                             {"role": "user", "content": json.dumps(batch, ensure_ascii=False)}]}
        if args.no_think:
            body["think"] = False
        t = time.time()
        req = urllib.request.Request(args.url + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            resp = json.load(urllib.request.urlopen(req, timeout=3600))
            rows = json.loads(resp["message"]["content"])["decisions"]
        except Exception as e:  # noqa: BLE001 - keep going, the batch stays undone
            print(f"{b.name}: failed ({e})", file=sys.stderr)
            continue
        st = merge_rows(args, rows, f"ollama:{args.model}")
        print(f"{b.name}: {dict(st)} in {time.time() - t:.0f}s", flush=True)


def schema_for(args):
    if TIERS[args.tier].get("instructions") is NAMING_INSTRUCTIONS:
        sch = json.loads(json.dumps(DECISION_SCHEMA))
        sch["properties"]["decisions"]["items"]["properties"]["choice"] = {
            "type": "string", "enum": ["none", "not_place"]}
        return sch
    return DECISION_SCHEMA


def call_api(args, key, batch):
    import urllib.request
    body = {"model": args.model, "temperature": 0,
            "messages": [{"role": "system", "content": instructions(args)},
                         {"role": "user", "content": json.dumps(batch, ensure_ascii=False)}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "decisions", "strict": True, "schema": schema_for(args)}}}
    if args.reasoning == "off":
        body["reasoning"] = {"enabled": False}
    elif args.reasoning:
        body["reasoning"] = {"effort": args.reasoning}
    req = urllib.request.Request(args.api_url + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {key}"})
    resp = json.load(urllib.request.urlopen(req, timeout=900))
    txt = resp["choices"][0]["message"]["content"]
    txt = txt.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
    return json.loads(txt)["decisions"], resp.get("usage", {})


def cmd_run_api(args):
    import os
    import threading
    from concurrent.futures import ThreadPoolExecutor
    key = os.environ.get("OPENROUTER_API_KEY") or Path(args.key_file).expanduser().read_text().strip()
    todo = undone_batches(args)
    if args.only:
        todo = [b for b in todo if b.stem in args.only.split(",")]
    if args.count:
        todo = todo[: args.count]
    lock = threading.Lock()
    tot = Counter()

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
            st = merge_rows(args, rows, f"api:{args.model}")
            tot.update(st)
            tot["prompt_tokens"] += usage.get("prompt_tokens", 0)
            tot["completion_tokens"] += usage.get("completion_tokens", 0)
            missing = len(batch) - st.get("added", 0) - st.get("already", 0)
            print(f"{b.name}: {dict(st)}{' MISSING ' + str(missing) if missing else ''} "
                  f"in {time.time() - t:.0f}s", flush=True)

    with ThreadPoolExecutor(args.workers) as ex:
        list(ex.map(one, todo))
    print(dict(tot))


def cmd_apply(args):
    items = load_items(args)
    dec = {d["sense_id"]: d for d in map(json.loads, open(adir(args) / args.decisions))}
    accept_conf = set(args.accept.split(","))
    T = TIERS[args.tier]
    tops = {s["sense_id"]: s.get("top") or [] for s in map(json.loads, open(wd(args) / T["cands"]))}
    status_in = T.get("apply_status", T.get("queue_status", "review"))
    senses = [json.loads(l) for l in open(wd(args) / T["base"])]
    st = Counter()
    rec_out = open(wd(args) / (T["out_records"] or "/dev/null"), "w")
    rec_out.write("ref\teb\tsense_id\tqid\twd_label\tmethod\n")
    names = open(wd(args) / (T["out_names"] or "/dev/null"), "w")
    names.write("sense_id\tdisplay\tkind\tyears\tmodern_name\tcountry\tconf\topening\n")
    with open(wd(args) / T["out_senses"], "w") as fh:
        for s in senses:
            d = dec.get(s["sense_id"])
            if d and s["status"] == status_in:
                s["llm" if args.tier == "review" else "llm_" + args.tier] = {
                    k: d[k] for k in ("choice", "conf", "modern_name", "country", "executor")}
                if d["choice"].startswith("Q") and d["conf"] in accept_conf:
                    c = next(c for c in tops[s["sense_id"]] if c["qid"] == d["choice"])
                    s.update(status="accepted", method=f"{T['method']}:{d['conf']}",
                             qid=c["qid"], wd_label=c["label"], wd_desc=c["desc"],
                             km=c.get("km"), wd_coords=c.get("wd_coords"))
                    st["accepted:" + d["conf"]] += 1
                elif d["choice"] == "not_place" and args.tier == "review":
                    s["status"] = "not_place"
                    st["not_place"] += 1
                else:
                    st[f"{d['choice'] if not d['choice'].startswith('Q') else 'low_conf'}"] += 1
                    if d["choice"] == "none" and d.get("modern_name"):
                        names.write("\t".join(str(x) for x in (
                            s["sense_id"], s["display"], s["kind"], years(s["editions"]),
                            d["modern_name"], d.get("country") or "", d["conf"],
                            s["opening"][:200].replace("\t", " "))) + "\n")
                        st["none_with_name"] += 1
            if s["status"] == "accepted":
                refs = s["refs"] if isinstance(s["refs"], list) else json.loads(s["refs"].replace("'", '"'))
                for r in refs:
                    rec_out.write("\t".join(str(x) for x in (
                        r, r.split("_")[0], s["sense_id"], s["qid"], s["wd_label"], s["method"])) + "\n")
                    st["records_with_qid"] += 1
            fh.write(json.dumps(s, ensure_ascii=False) + "\n")
    rec_out.close()
    names.close()
    print(dict(st))
    print(Counter(s["status"] for s in senses))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["batches", "prompt", "status", "next", "merge", "run-local", "run-api", "apply"])
    ap.add_argument("--workdir", default=str(ROOT / "grounding"))
    ap.add_argument("--tier", choices=list(TIERS), default="review",
                    help="review: tier-1 review queue; modern: candidates from the modern names")
    ap.add_argument("--size", type=int, default=40)
    ap.add_argument("--count", type=int, default=0)
    ap.add_argument("--inbox")
    ap.add_argument("--executor", default="claude-agent")
    ap.add_argument("--model", default="qwen3-next:80b")
    ap.add_argument("--url", default="http://localhost:11434")
    ap.add_argument("--no-think", action="store_true")
    ap.add_argument("--accept", default="high,medium")
    ap.add_argument("--decisions", default="decisions.jsonl", help="file name inside adjudicate/")
    ap.add_argument("--api-url", default="https://openrouter.ai/api/v1")
    ap.add_argument("--key-file", default="~/.config/openrouter_key")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--reasoning", default=None, help="reasoning effort for the API model")
    ap.add_argument("--only", help="comma-separated batch stems, e.g. batch_0140")
    args = ap.parse_args()
    if args.cmd == "prompt":
        print(instructions(args))
        return
    {"batches": cmd_batches, "status": cmd_status, "next": cmd_next, "merge": cmd_merge,
     "run-local": cmd_run_local, "run-api": cmd_run_api, "apply": cmd_apply}[args.cmd](args)


if __name__ == "__main__":
    main()
