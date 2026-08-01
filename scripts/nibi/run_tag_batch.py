#!/usr/bin/env python3
"""Domain + entity-type tagging batch over Britannica lineages (vLLM, offline).

Same harness as run_diff_batch.py (resumable, chunked, JSON-extracted); the
task is classification instead of comparison, so prompts are short and the
whole 40k-lineage corpus is one modest GPU run.

Usage (inside the container):
  python3 run_tag_batch.py --payload tag_payload.jsonl --out tags.jsonl \
      --model /path/to/qwen3-30b-a3b-fp8
"""
import argparse
import json
import os
import re
import sys
import time

DOMAINS = [
    "religion_theology", "philosophy_metaphysics", "mythology_antiquity",
    "botany", "zoology", "mineralogy_geology", "medicine_anatomy",
    "chemistry", "natural_philosophy_physics", "astronomy", "mathematics",
    "geography", "history", "biography", "law", "politics_government",
    "military_naval", "commerce_finance", "agriculture",
    "technology_trades", "language_grammar", "literature_rhetoric",
    "music_fine_arts", "domestic_everyday", "reference_apparatus", "other",
]
ENTITY_TYPES = ["person", "place", "people_group", "organization", "event",
                "work", "species_taxon", "thing", "concept"]

SYSTEM = (
    "You classify articles from the Encyclopaedia Britannica (1771-1860 "
    "editions) by knowledge domain and entity type. Judge from the headword "
    "and the article opening as the period understood the topic. Reply with "
    "JSON only."
)

TEMPLATE = """Headword: {display}{variants_line}
Editions present: {editions}
Article opening:
<<<TEXT
{excerpt}
TEXT

Domains: {domains}
Entity types: {entity_types}

Return a JSON object with exactly these keys:
  "primary": the single best domain from the list
  "secondary": list of 0-2 additional domains that genuinely apply (often [])
  "entity_type": one from the entity-type list
  "religion_relevant": true if the article substantially concerns religion,
      belief, unbelief, sacred institutions or practices (not a passing
      mention), else false

Use only values from the lists. JSON only, no prose."""


def extract_json(t):
    t = t.strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    i, j = t.find("{"), t.rfind("}")
    if i == -1 or j == -1 or j < i:
        return None
    try:
        return json.loads(t[i:j + 1])
    except json.JSONDecodeError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--payload", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--max-model-len", type=int, default=4096)
    ap.add_argument("--gpu-mem", type=float, default=0.90)
    ap.add_argument("--tp", type=int, default=1)
    ap.add_argument("--max-tokens", type=int, default=200)
    ap.add_argument("--chunk", type=int, default=2048)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    from vllm import LLM, SamplingParams
    from transformers import AutoTokenizer

    rows = [json.loads(l) for l in open(args.payload)]
    done = set()
    if os.path.exists(args.out):
        for l in open(args.out):
            try:
                done.add(json.loads(l)["id"])
            except Exception:
                pass
        print(f"resume: {len(done)} already done", flush=True)
    rows = [r for r in rows if r["id"] not in done]
    if args.limit:
        rows = rows[:args.limit]
    if not rows:
        print("nothing to do")
        return
    print(f"to process: {len(rows)}", flush=True)

    tok = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    llm = LLM(model=args.model, max_model_len=args.max_model_len,
              gpu_memory_utilization=args.gpu_mem,
              tensor_parallel_size=args.tp, trust_remote_code=True)
    sp = SamplingParams(temperature=0.0, max_tokens=args.max_tokens)

    dom_s, ent_s = ", ".join(DOMAINS), ", ".join(ENTITY_TYPES)

    def prompt_for(r):
        vl = ""
        if r.get("variants"):
            vl = "\nAlso spelled: " + ", ".join(r["variants"])
        user = TEMPLATE.format(
            display=r["display"], variants_line=vl,
            editions=r.get("editions", ""),
            excerpt=(r.get("excerpt") or "(no text recovered)")[:2800],
            domains=dom_s, entity_types=ent_s)
        msgs = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": user}]
        try:
            return tok.apply_chat_template(msgs, tokenize=False,
                                           add_generation_prompt=True,
                                           enable_thinking=False)
        except TypeError:
            return tok.apply_chat_template(msgs, tokenize=False,
                                           add_generation_prompt=True)

    valid_dom, valid_ent = set(DOMAINS), set(ENTITY_TYPES)
    t0, n_ok, n_bad = time.time(), 0, 0
    with open(args.out, "a") as out:
        for s in range(0, len(rows), args.chunk):
            batch = rows[s:s + args.chunk]
            pairs = [(r, prompt_for(r)) for r in batch]
            keep = [(r, p) for r, p in pairs
                    if len(tok(p)["input_ids"])
                    < args.max_model_len - args.max_tokens]
            skipped = len(batch) - len(keep)
            outs = llm.generate([p for _, p in keep], sp)
            for (r, _), o in zip(keep, outs):
                txt = o.outputs[0].text
                obj = extract_json(txt)
                rec = {"id": r["id"], "display": r["display"]}
                if obj is None or obj.get("primary") not in valid_dom:
                    n_bad += 1
                    rec.update({"parse_error": True, "raw": txt[:500]})
                else:
                    n_ok += 1
                    sec = [d for d in (obj.get("secondary") or [])
                           if d in valid_dom][:2]
                    ent = obj.get("entity_type")
                    rec.update({
                        "primary": obj["primary"], "secondary": sec,
                        "entity_type": ent if ent in valid_ent else None,
                        "religion_relevant":
                            bool(obj.get("religion_relevant")),
                    })
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            el, n = time.time() - t0, s + len(batch)
            print(f"  {n}/{len(rows)}  ok={n_ok} unparsed={n_bad} "
                  f"skipped_toolong={skipped}  {el/60:.1f} min "
                  f"({n/max(el,1):.2f} rows/s)", flush=True)

    print(f"DONE ok={n_ok} unparsed={n_bad} in {(time.time()-t0)/60:.1f} min")


if __name__ == "__main__":
    main()
