#!/usr/bin/env python3
"""
OBSERVATIONAL validation scan (no edits to article_data).

Tests the two claims in AUDIT_SCALE.md that random sampling is the wrong tool
for the residual low-frequency, clustered error families:

  (1) APPARATUS / `runon` family  -> detected_by=="runon" + tiny body,
      concentrated in Appendix/Supplement volumes.
  (2) Chandra 2 blank-page HALLUCINATION -> literal scan-description phrases in body_text.

Prints counts + per-volume clustering + a few samples so the grep-vs-random
efficiency argument is backed by real corpus numbers.
"""
import glob, json, os, re, collections

ART = "article_data"
TOTAL = 0

# ---- (1) apparatus / runon family ---------------------------------------
RUNON_TOTAL = 0
runon_by_eb = collections.Counter()
runon_short = 0                      # runon AND char_count < 60
runon_short_appendix = 0            # of those, in suppl/Appendix volumes
runon_short_by_file = collections.Counter()
runon_samples = []

# ---- (2) Chandra 2 hallucination phrases -----------------------------------
HALLU_PHRASES = [
    "no text or other markings",
    "leaf from an old book",
    "appears to be a blank",
    "blank page",
    "is a blank",
    "no visible text",
    "textured appearance",
    "minor discoloration",
    "faint smudges",
    "scanned page",
    "page of a book",
]
hallu_re = re.compile("|".join(re.escape(p) for p in HALLU_PHRASES), re.IGNORECASE)
hallu_hits = 0
hallu_by_eb = collections.Counter()
hallu_by_file = collections.Counter()
hallu_samples = []

def is_appendix(fname):
    f = fname.lower()
    return ("suppl" in f) or ("appendix" in f)

for jf in sorted(glob.glob(f"{ART}/EB.*.jsonl")):
    base = os.path.basename(jf)
    appendix = is_appendix(base)
    with open(jf, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            TOTAL += 1
            eb = r.get("eb_code") or "?"
            det = r.get("detected_by") or ""
            cc = r.get("char_count")
            body = r.get("body_text") or ""
            if cc is None:
                cc = len(body)

            # (1) runon
            if det == "runon":
                RUNON_TOTAL += 1
                runon_by_eb[eb] += 1
                if cc < 60:
                    runon_short += 1
                    runon_short_by_file[base] += 1
                    if appendix:
                        runon_short_appendix += 1
                    if len(runon_samples) < 15:
                        runon_samples.append((eb, base, cc, (r.get("headword") or "")[:30], body[:70]))

            # (2) hallucination phrases  (check only the tail to avoid legit prose;
            #     Chandra 2 descriptions sit at the END of a record)
            tail = body[-400:]
            if hallu_re.search(tail):
                hallu_hits += 1
                hallu_by_eb[eb] += 1
                hallu_by_file[base] += 1
                if len(hallu_samples) < 12:
                    m = hallu_re.search(tail)
                    snip = tail[max(0, m.start()-40): m.end()+60]
                    hallu_samples.append((eb, base, cc, (r.get("headword") or "")[:30], snip))

print(f"TOTAL records scanned: {TOTAL}\n")

print("=== (1) APPARATUS / runon family ===")
print(f"detected_by=='runon' total            : {RUNON_TOTAL}  ({100*RUNON_TOTAL/TOTAL:.3f}% of corpus)")
print(f"  of those, char_count < 60 (tiny)    : {runon_short}  ({100*runon_short/max(TOTAL,1):.3f}% of corpus)")
print(f"  of tiny runon, in suppl/Appendix vol: {runon_short_appendix}  "
      f"({100*runon_short_appendix/max(runon_short,1):.1f}% of tiny-runon)")
print("  tiny-runon by edition:")
for eb, n in runon_by_eb.most_common():
    print(f"    {eb:7s} {n}")
print("  top files for tiny-runon:")
for f, n in runon_short_by_file.most_common(12):
    print(f"    {n:5d}  {f}")
print("  samples (eb | chars | headword | body[:70]):")
for eb, f, cc, hw, b in runon_samples:
    print(f"    {eb} {cc:4d}  {hw!r:32s} {b!r}")

print("\n=== (2) Chandra 2 blank-page HALLUCINATION phrases (tail-of-body match) ===")
print(f"records with a hallucination phrase in last 400 chars: {hallu_hits}  "
      f"({100*hallu_hits/max(TOTAL,1):.4f}% of corpus)")
print("  by edition:")
for eb, n in hallu_by_eb.most_common():
    print(f"    {eb:7s} {n}")
print("  top files:")
for f, n in hallu_by_file.most_common(12):
    print(f"    {n:5d}  {f}")
print("  samples (eb | chars | headword | ...snippet...):")
for eb, f, cc, hw, snip in hallu_samples:
    snip = " ".join(snip.split())
    print(f"    {eb} {cc:7d}  {hw!r:28s} ...{snip}...")
