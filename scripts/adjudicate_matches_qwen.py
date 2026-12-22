#!/usr/bin/env python3
"""Second opinion from Qwen (OpenRouter) on hard 11th-edition topic matches.

Reads match_later.py output, asks which of the shortlisted older topics (or none)
an 11th article continues. Only encyclopaedia text is sent. Resumable: answers are
appended to --out, one JSON line per article. Answers are a machine first pass.

Run: python3 scripts/adjudicate_matches_qwen.py --matches M.json --article-dir D \\
        --later-dir D11 --out qwen.jsonl [--refs refs.txt] [--workers 12]
"""
import argparse
import json
import os
import re
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KEY = Path(os.environ.get("OPENROUTER_KEY_FILE") or Path.home() / ".config/openrouter_key")
ED = {"EB.1": 1771, "EB.4": 1780, "EB.5": 1797, "EB.7": 1801, "EB.9": 1810, "EB.10": 1815,
      "EB.11": 1823, "EB.12": 1824, "EB.15": 1842, "EB.16": 1860}
PROMPT = """You are matching encyclopaedia articles. Below is one article from the 1911 Encyclopaedia Britannica, then numbered articles from earlier editions (1771-1860) with the same or a similar headword. Decide which earlier article is about the SAME SUBJECT as the 1911 article.

Same subject means: the same person, the same place, or the same sense of the word, even if the wording, spelling, facts or length differ. The 1911 article may be broader or more modern than the earlier one.
Not the same subject: a different person with the same surname or royal name; a different town of the same name; a person versus a place; a county or province versus the town it is named after; a different sense of the word.
Someone born after an earlier article was printed cannot be its subject.
If an earlier article only covers a whole group (for example "the name of several kings"), it is not the same subject as an article on one member.
If more than one earlier article fits, choose the fullest. If none fits, or you would have to guess, answer 0.

Reply with JSON only: {"choice": <number or 0>, "reason": "<at most 15 words>"}

"""


def main():
    ap = argparse.ArgumentParser()
    for a in ("--matches", "--article-dir", "--later-dir", "--out"):
        ap.add_argument(a, required=True)
    ap.add_argument("--refs", help="file of 11th refs to ask about (default: all)")
    ap.add_argument("--model", default="qwen/qwen4-35b-a3b")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--max-cost", type=float, default=2.0, help="stop asking past this many dollars")
    ap.add_argument("--reasoning", action="store_true", help="let the model think first")
    a = ap.parse_args()
    spent = [0.0]
    key = os.environ.get("OPENROUTER_API_KEY") or KEY.read_text().strip()
    M = json.load(open(a.matches))["matches"]
    refs = open(a.refs).read().split("\n") if a.refs else list(M)
    out = Path(a.out)
    done = {json.loads(l)["ref"] for l in open(out)} if out.exists() else set()
    todo = [r for r in refs if r in M and r not in done]
    need = set(todo) | {c[0] for r in todo for c in M[r]["cands"]}
    byfile = {}
    for r in need:
        f, i = r.rsplit(":", 1)
        byfile.setdefault(f, set()).add(int(i))
    T = {}
    for f, ix in byfile.items():
        p = Path(a.article_dir) / f
        p = p if p.exists() else Path(a.later_dir) / f
        for i, line in enumerate(open(p)):
            if i in ix:
                d = json.loads(line)
                T[f"{f}:{i}"] = (d["headword"], " ".join(d["body_text"].split()), d["eb_code"])

    def ask(ref):
        hw, tx, _ = T[ref]
        cands = [c[0] for c in M[ref]["cands"]]
        q = PROMPT + f"1911 ARTICLE\n{hw}: {tx[:600]}\n\nEARLIER ARTICLES\n" + "\n".join(
            f"{k}. ({ED.get(T[c][2])}) {T[c][0]}: {T[c][1][:400]}" for k, c in enumerate(cands, 1))
        body = {"model": a.model, "temperature": 0, "max_tokens": 6000 if a.reasoning else 200,
                "response_format": {"type": "json_object"}, "reasoning": {"enabled": a.reasoning},
                "messages": [{"role": "user", "content": q}]}
        err = None
        if spent[0] > a.max_cost:
            return {"ref": ref, "error": "cost cap reached"}
        for k in range(4):
            try:
                req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions",
                                             json.dumps(body).encode(),
                                             {"Content-Type": "application/json", "Authorization": "Bearer " + key})
                res = json.load(urllib.request.urlopen(req, timeout=120))
                spent[0] += (res.get("usage") or {}).get("cost") or 0
                m = re.search(r"\{.*\}", res["choices"][0]["message"]["content"], re.S)
                ans = json.loads(m[0])
                c = int(ans["choice"])
                if not 0 <= c <= len(cands):
                    raise ValueError(f"choice {c}")
                return {"ref": ref, "to": cands[c - 1] if c else None, "reason": str(ans.get("reason"))[:200],
                        "model": a.model, "review_status": "machine_first_pass",
                        "cost": (res.get("usage") or {}).get("cost")}
            except Exception as e:
                err = repr(e)[:200]
                time.sleep(3 * (k + 1))
        return {"ref": ref, "error": err}
    cost, bad, t0 = 0, 0, time.time()
    with ThreadPoolExecutor(a.workers) as ex, open(out, "a") as f:
        for r in ex.map(ask, todo):
            if "error" in r:
                bad += 1
                print("failed", r["ref"], r["error"], flush=True)
                continue
            cost += r["cost"] or 0
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
    print(f"asked {len(todo)} failed {bad} cost ${cost:.3f} in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
