#!/usr/bin/env python3
"""Vocabulary change across editions: what enters, what dies, what moves.

Streams every article body once (article_data/*.jsonl), builds per-edition
unigram counts, and reports:

  vocab_summary.csv    per-edition token/type counts
  vocab_newcomers.csv  words absent before edition E, established from E on
                       (first attestation; requires persistence so a burst
                       of OCR junk in one edition does not qualify)
  vocab_dropouts.csv   words established through edition E, then gone
  vocab_movers.csv     largest early(1st-3rd) vs late(6th-8th) rate shifts,
                       ranked by weighted log-odds (Monroe-style, Dirichlet
                       prior) so common-word noise doesn't dominate
  vocab_phrases.csv    trajectories for a curated phrase list (bigram mining
                       corpus-wide is a later job; curated phrases answer
                       the historical questions now)

Everything is case-folded and [a-z]+ tokenized; that folds the long-s and
ligature classes the OCR already normalised, and spelling reform shows up
honestly (musick dies while music rises -- report both, let the historian
separate orthography from concept).

Usage: python3 scripts/vocab_change.py [--min-len 3]
"""
import argparse
import csv
import glob
import json
import math
import os
import re
import sys
from collections import Counter

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_EDS = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]
ORDINAL = {"EB.1": "1st", "EB.4": "2nd", "EB.5": "3rd", "EB.9": "4th",
           "EB.10": "5th", "EB.11": "6th", "EB.15": "7th", "EB.16": "8th"}

PHRASES = [
    # science reorganising itself
    "natural philosophy", "natural history", "physical science",
    "exact sciences", "men of science", "scientific men",
    "laws of nature", "experimental philosophy",
    # chemistry's revolution
    "phlogiston", "caloric", "oxygen", "hydrogen", "atomic theory",
    # earth and life sciences
    "geology", "stratum", "fossil remains", "extinct species",
    "natural selection", "transmutation of species", "comparative anatomy",
    # technology and economy
    "steam engine", "rail-way", "railway", "railroad", "electric telegraph",
    "manufactory", "political economy", "division of labour", "capital",
    # medicine
    "vaccination", "inoculation", "animal magnetism", "phrenology",
    # empire and peoples
    "civilized nations", "savage nations", "aborigines", "missionary",
    "slave trade", "abolition of slavery", "east india company",
    # belief
    "natural religion", "revealed religion", "divine revelation",
    "infidel philosophy", "german theology", "biblical criticism",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--articles", default=os.path.join(REPO, "article_data"))
    ap.add_argument("--outdir", default=os.path.join(REPO, "analysis"))
    ap.add_argument("--min-len", type=int, default=3)
    args = ap.parse_args()

    tok_re = re.compile(r"[a-z]+")
    counts = {eb: Counter() for eb in MAIN_EDS}
    totals = Counter()
    phrase_counts = {eb: Counter() for eb in MAIN_EDS}
    phr_res = [(p, re.compile(r"\b" + p.replace(" ", r"\s+") + r"\b"))
               for p in PHRASES]

    files = sorted(glob.glob(os.path.join(args.articles, "*.jsonl")))
    for n, f in enumerate(files, 1):
        eb = os.path.basename(f).split("_")[0]
        if eb not in counts:
            continue  # supplements excluded from the main trajectory
        c, pc = counts[eb], phrase_counts[eb]
        for line in open(f):
            body = json.loads(line).get("body_text") or ""
            low = body.lower()
            toks = [t for t in tok_re.findall(low) if len(t) >= args.min_len]
            c.update(toks)
            totals[eb] += len(toks)
            for p, rx in phr_res:
                k = len(rx.findall(low))
                if k:
                    pc[p] += k
        if n % 30 == 0:
            print(f"  ...{n}/{len(files)} files", file=sys.stderr)

    os.makedirs(args.outdir, exist_ok=True)
    rate = lambda eb, w: counts[eb][w] / totals[eb] * 1e7  # per 10M tokens

    # ---------- summary ----------
    with open(os.path.join(args.outdir, "vocab_summary.csv"), "w") as f:
        w = csv.writer(f)
        w.writerow(["eb", "ordinal", "tokens", "types",
                    "types_per_million_tokens"])
        for eb in MAIN_EDS:
            w.writerow([eb, ORDINAL[eb], totals[eb], len(counts[eb]),
                        round(len(counts[eb]) / totals[eb] * 1e6, 1)])

    # ---------- newcomers / dropouts ----------
    # attested = rate >= 1/10M or raw count >= 5 in that edition
    attested = {eb: {t for t, n in counts[eb].items()
                     if n >= 5 or n / totals[eb] * 1e7 >= 1.0}
                for eb in MAIN_EDS}
    ever = set().union(*attested.values())

    newcomers, dropouts = [], []
    for t in ever:
        pres = [t in attested[eb] for eb in MAIN_EDS]
        first = pres.index(True)
        last = len(MAIN_EDS) - 1 - pres[::-1].index(True)
        n_present = sum(pres)
        # newcomer: absent (not merely rare -- raw count <=1) in ALL earlier
        # eds, attested in >=2 eds from first on, and solid where it lands
        if first >= 1 and n_present >= 2:
            before = max(counts[eb][t] for eb in MAIN_EDS[:first])
            if before <= 1:
                peak = max(rate(eb, t) for eb in MAIN_EDS[first:])
                newcomers.append((t, MAIN_EDS[first], round(peak, 1),
                                  sum(counts[eb][t] for eb in MAIN_EDS)))
        # dropout: attested in >=2 eds up to last, dead (count<=1) after
        if last <= len(MAIN_EDS) - 2 and n_present >= 2:
            after = max(counts[eb][t] for eb in MAIN_EDS[last + 1:])
            if after <= 1:
                peak = max(rate(eb, t) for eb in MAIN_EDS[:last + 1])
                dropouts.append((t, MAIN_EDS[last], round(peak, 1),
                                 sum(counts[eb][t] for eb in MAIN_EDS)))

    newcomers.sort(key=lambda r: -r[3])
    dropouts.sort(key=lambda r: -r[3])
    with open(os.path.join(args.outdir, "vocab_newcomers.csv"), "w") as f:
        w = csv.writer(f)
        w.writerow(["word", "first_edition", "peak_rate_per10M",
                    "total_count"])
        w.writerows(newcomers)
    with open(os.path.join(args.outdir, "vocab_dropouts.csv"), "w") as f:
        w = csv.writer(f)
        w.writerow(["word", "last_edition", "peak_rate_per10M",
                    "total_count"])
        w.writerows(dropouts)

    # ---------- movers: weighted log-odds, early vs late ----------
    early_eds, late_eds = ["EB.1", "EB.4", "EB.5"], ["EB.11", "EB.15", "EB.16"]
    early, late = Counter(), Counter()
    for eb in early_eds:
        early.update(counts[eb])
    for eb in late_eds:
        late.update(counts[eb])
    ne, nl = sum(early.values()), sum(late.values())
    bg = early + late
    nbg = ne + nl
    a0 = 500.0  # prior strength
    movers = []
    for t in set(early) | set(late):
        if early[t] + late[t] < 40:
            continue
        pe = bg[t] / nbg
        le = math.log((early[t] + a0 * pe) / (ne + a0 - early[t] - a0 * pe))
        ll = math.log((late[t] + a0 * pe) / (nl + a0 - late[t] - a0 * pe))
        var = 1.0 / (early[t] + a0 * pe) + 1.0 / (late[t] + a0 * pe)
        movers.append((t, (ll - le) / math.sqrt(var),
                       round(early[t] / ne * 1e7, 1),
                       round(late[t] / nl * 1e7, 1)))
    movers.sort(key=lambda r: r[1])
    with open(os.path.join(args.outdir, "vocab_movers.csv"), "w") as f:
        w = csv.writer(f)
        w.writerow(["word", "zscore_late_vs_early", "early_rate_per10M",
                    "late_rate_per10M"])
        for t, z, re_, rl in movers:
            w.writerow([t, round(z, 1), re_, rl])

    # ---------- phrases ----------
    with open(os.path.join(args.outdir, "vocab_phrases.csv"), "w") as f:
        w = csv.writer(f)
        w.writerow(["phrase"] + [ORDINAL[e] for e in MAIN_EDS] +
                   ["rate_" + ORDINAL[e] for e in MAIN_EDS])
        for p in PHRASES:
            row = [phrase_counts[eb][p] for eb in MAIN_EDS]
            rates = [round(phrase_counts[eb][p] / totals[eb] * 1e7, 1)
                     for eb in MAIN_EDS]
            w.writerow([p] + row + rates)

    print(f"\nwrote 5 CSVs to {args.outdir}", file=sys.stderr)
    print(f"newcomers: {len(newcomers)}  dropouts: {len(dropouts)}  "
          f"movers scored: {len(movers)}", file=sys.stderr)


if __name__ == "__main__":
    main()
