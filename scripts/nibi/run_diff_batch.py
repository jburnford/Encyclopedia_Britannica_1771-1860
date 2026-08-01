#!/usr/bin/env python3
"""Semantic-diff batch over Britannica lineage transitions (vLLM, offline).

Reads diff_payload*.jsonl (each row carries both sides' text) and emits one
structured diff record per transition. Resumable: rows whose id already
appears in the output are skipped, so a requeued job continues where it
stopped.

The deterministic layer (word-level diff, shingle verdict) already lives on
the wiki lineage pages. This pass supplies only the judgement that layer
cannot make -- what conceptual framework changed, which authorities entered,
what claims were dropped.

Usage (inside the container):
  python3 run_diff_batch.py --payload diff_payload.jsonl --out diffs.jsonl \
      --model /path/to/qwen3-30b-a3b-fp8
"""
import argparse
import json
import os
import re
import sys
import time

SYSTEM = (
    "You are a historian of knowledge analysing successive editions of the "
    "Encyclopaedia Britannica (1771-1860). You compare two versions of the "
    "same article and report what changed in substance, not in wording. "
    "Base every statement strictly on the two texts given. If the texts are "
    "substantially the same, say so plainly. Never speculate about context "
    "outside the texts. Reply with JSON only."
)

TEMPLATE = """Article: {display}
Earlier version — {from_eb} (headword: {from_headword})
<<<EARLIER
{from_text}
EARLIER

Later version — {to_eb} (headword: {to_headword})
<<<LATER
{to_text}
LATER

Return a JSON object with exactly these keys:
  "verdict": one of "reprint", "light_revision", "substantial_revision", "rewrite"
  "summary": 2-3 sentences on what changed in substance
  "claims_added": the most significant claims present in the later version only
  "claims_dropped": the most significant claims present in the earlier version only
  "reframing": how the conceptual framework shifted, or null if unchanged
  "authorities_added": named people/works cited in the later version only
  "topic_shift": null, or a short note if the article is now about something different

AT MOST 6 items in any list, each at most 25 words -- select the most
historically significant, do not enumerate exhaustively. If the article is a
list (of abbreviations, species, place-names), describe the change in kind
rather than itemising entries.
Use [] for empty lists and null for empty scalars. JSON only, no prose."""


def extract_json(t):
    """Models wrap JSON in prose or fences often enough to be worth handling."""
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
    ap.add_argument("--max-model-len", type=int, default=16384)
    ap.add_argument("--gpu-mem", type=float, default=0.90)
    ap.add_argument("--tp", type=int, default=1, help="tensor parallel size")
    ap.add_argument("--max-tokens", type=int, default=1200)
    ap.add_argument("--chunk", type=int, default=512,
                    help="rows per generate() call; bounds loss on a crash")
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
              gpu_memory_utilization=args.gpu_mem, tensor_parallel_size=args.tp,
              trust_remote_code=True)
    sp = SamplingParams(temperature=0.0, max_tokens=args.max_tokens)

    def prompt_for(r):
        msgs = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": TEMPLATE.format(**r)}]
        try:      # Qwen3 exposes a thinking toggle; off is much faster
            return tok.apply_chat_template(msgs, tokenize=False,
                                           add_generation_prompt=True,
                                           enable_thinking=False)
        except TypeError:
            return tok.apply_chat_template(msgs, tokenize=False,
                                           add_generation_prompt=True)

    t0, n_ok, n_bad = time.time(), 0, 0
    with open(args.out, "a") as out:
        for s in range(0, len(rows), args.chunk):
            batch = rows[s:s + args.chunk]
            prompts = [prompt_for(r) for r in batch]
            # truncate defensively: an over-long prompt would abort the call
            keep = [(r, p) for r, p in zip(batch, prompts)
                    if len(tok(p)["input_ids"]) < args.max_model_len - args.max_tokens]
            skipped = len(batch) - len(keep)
            outs = llm.generate([p for _, p in keep], sp)
            for (r, _), o in zip(keep, outs):
                txt = o.outputs[0].text
                obj = extract_json(txt)
                rec = {"id": r["id"], "lineage_key": r["lineage_key"],
                       "display": r["display"], "from_eb": r["from_eb"],
                       "to_eb": r["to_eb"], "from_ref": r["from_ref"],
                       "to_ref": r["to_ref"], "jaccard": r["jaccard"],
                       "clipped": r.get("clipped", False)}
                if obj is None:
                    n_bad += 1
                    rec.update({"parse_error": True, "raw": txt[:2000]})
                else:
                    n_ok += 1
                    rec.update({k: obj.get(k) for k in
                                ("verdict", "summary", "claims_added",
                                 "claims_dropped", "reframing",
                                 "authorities_added", "topic_shift")})
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            el = time.time() - t0
            n = s + len(batch)
            print(f"  {n}/{len(rows)}  ok={n_ok} unparsed={n_bad} "
                  f"skipped_toolong={skipped}  {el/60:.1f} min "
                  f"({n/max(el,1):.2f} rows/s)", flush=True)

    print(f"DONE ok={n_ok} unparsed={n_bad} in {(time.time()-t0)/60:.1f} min")


if __name__ == "__main__":
    main()
