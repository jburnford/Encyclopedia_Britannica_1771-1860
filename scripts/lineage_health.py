#!/usr/bin/env python3
"""Automated distrust: the trap-check a topic must pass before it is cited.

Every dramatic signal in the religion analysis (FINDINGS.md Finding 9) had to
survive a manual check against a known failure class -- PROVIDENCE (same-name
conflation), SCEPTICISM (weld hole in EB.15), HINDOSTAN (re-spell + rewrite
looked like a death plus a birth). This module runs those checks as code, so a
report agent can (and must) run them on every lineage it quotes.

Checks, each mapped to the artifact that knows about it:

  ambiguity        lineage.ambiguous_in -- editions where >1 same-headword
                   article coexists; any per-edition reading there is suspect
  multi_member     >1 non-redirect member in one edition even without the
                   flag (belt and braces on the same trap)
  gap              GAP_IN events; for EB.15 gaps, joined to the OCR
                   adjudication verdict (not_in_ocr = genuine editorial
                   omission; in_ocr = parser lost it, text is recoverable)
  weld             weld_candidates_v2.json -- text present but absorbed into
                   the preceding record (as absorber OR as absorbed)
  respell          adjudicated merges that touch this lineage (already folded
                   into lineages_v4) plus *unadjudicated* below-threshold
                   candidates that name it -- the residual risk
  char_cliff       >20x char-count swing between consecutive editions
                   present: either a real editorial event worth reading or a
                   conflated lineage; either way, look before quoting

Usage
  python3 scripts/lineage_health.py PROVIDENCE SCEPTICISM "OLYMPIC GAMES"
  python3 scripts/lineage_health.py --json HINDUSTAN
  python3 scripts/lineage_health.py --batch roster_keys.txt --json

Or import: `from lineage_health import HealthChecker`;
`HealthChecker().check("PROVIDENCE")` returns a dict.

Verdicts: clean / caution (cite with the listed caveats) / dirty (do not
cite per-edition claims without reading the underlying records).
"""
import argparse
import json
import os
import re
import sys
import unicodedata

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

LINEAGES = os.path.join(REPO, "lineages_v4.jsonl")
WELDS = os.path.join(REPO, "weld_candidates_v2.json")
GAP_OCR = os.path.join(REPO, "gap_ocr_verdicts_EB15.json")
MERGES = os.path.join(REPO, "variant_merge_final_v2.json")
RESPELL_CANDS = os.path.join(REPO, "respell_candidates.jsonl")
VARIANT_CANDS = os.path.join(REPO, "variant_merge_candidates.jsonl")

# canonical edition order (main editions; supplements sort after their host)
EB_ORDER = ["EB.1", "EB.4", "EB.5", "EB.9", "EB.10", "EB.11", "EB.15", "EB.16"]
EB_ORDINAL = {"EB.1": "1st", "EB.4": "2nd", "EB.5": "3rd", "EB.9": "4th",
              "EB.10": "5th", "EB.11": "6th", "EB.15": "7th", "EB.16": "8th"}

CHAR_CLIFF_RATIO = 20.0


def norm_headword(s: str) -> str:
    """Identical to build_store.py / build_wiki.py -- keys must agree."""
    s = (s or "").upper()
    s = s.replace("Æ", "AE").replace("Œ", "OE").replace("ß", "SS")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


class HealthChecker:
    def __init__(self, lineages_path=LINEAGES):
        self.lineages = {}
        self.by_name = {}  # norm(display / member headword) -> key
        for line in open(lineages_path):
            l = json.loads(line)
            self.lineages[l["key"]] = l
            # lineage keys use the *base* headword (OLYMPIC GAMES -> OLYMPIC),
            # so index full display names and member headwords for resolution
            for name in ([l.get("display")] + (l.get("name_variants") or [])
                         + [m.get("headword") for m in l.get("members") or []]):
                nk = norm_headword(name or "")
                if nk and nk != l["key"]:
                    self.by_name.setdefault(nk, l["key"])

        self.welds_by_key = {}      # absorbed article -> weld record
        self.welds_by_absorber = {}  # absorbing article -> [weld records]
        if os.path.exists(WELDS):
            for w in json.load(open(WELDS)):
                self.welds_by_key[w["key"]] = w
                self.welds_by_absorber.setdefault(w["absorber"], []).append(w)

        self.gap_ocr = {}
        if os.path.exists(GAP_OCR):
            raw = json.load(open(GAP_OCR))
            # file is keyed by display headword; index by normalized key too
            for disp, v in raw.items():
                self.gap_ocr[norm_headword(disp)] = v

        # merges already applied (v4): drop_key -> keep_key
        self.applied_merges = {}
        if os.path.exists(MERGES):
            for m in json.load(open(MERGES)):
                self.applied_merges[m["drop_key"]] = m

        # unadjudicated candidates that touch a key (residual risk)
        self.pending_by_key = {}
        applied_pairs = {(m["drop_key"], m["keep_key"])
                         for m in self.applied_merges.values()}
        for path in (RESPELL_CANDS, VARIANT_CANDS):
            if not os.path.exists(path):
                continue
            for line in open(path):
                c = json.loads(line)
                pair = (c["drop_key"], c["keep_key"])
                if pair in applied_pairs:
                    continue
                for k in pair:
                    self.pending_by_key.setdefault(k, []).append(c)

    # ------------------------------------------------------------------
    def resolve(self, name: str):
        """Accept a display headword or a key; follow applied merges."""
        key = norm_headword(name)
        if key in self.lineages:
            return key
        m = self.applied_merges.get(key)
        if m and m["keep_key"] in self.lineages:
            return m["keep_key"]
        alias = self.by_name.get(key)
        if alias and alias in self.lineages:
            return alias
        return None

    def check(self, name: str) -> dict:
        key = self.resolve(name)
        if key is None:
            return {"query": name, "key": None, "verdict": "unknown",
                    "issues": [{"check": "resolve", "severity": "dirty",
                                "note": "no lineage found under this "
                                        "headword or any applied merge"}]}
        l = self.lineages[key]
        issues = []

        # -- ambiguity ---------------------------------------------------
        amb = l.get("ambiguous_in") or []
        if amb:
            issues.append({
                "check": "ambiguity", "severity": "dirty", "editions": amb,
                "note": "multiple same-headword articles coexist in "
                        f"{', '.join(EB_ORDINAL.get(e, e) for e in amb)}; "
                        "per-edition char counts and diffs may conflate "
                        "distinct topics (the PROVIDENCE trap)"})

        # -- multi_member (redundant net under the same trap) -------------
        per_ed = {}
        for m in l.get("members") or []:
            if not m.get("is_redirect"):
                per_ed.setdefault(m["eb"], []).append(m)
        multi = {e: len(ms) for e, ms in per_ed.items()
                 if len(ms) > 1 and e not in amb}
        if multi:
            issues.append({
                "check": "multi_member", "severity": "caution",
                "editions": sorted(multi, key=lambda e: (
                    EB_ORDER.index(e) if e in EB_ORDER else 99)),
                "note": f"multiple non-redirect records per edition {multi} "
                        "not covered by the ambiguous_in flag"})

        # -- gaps + OCR adjudication --------------------------------------
        gaps = [e["eb"] for e in (l.get("events") or [])
                if e.get("event") == "GAP_IN"]
        for eb in gaps:
            item = {"check": "gap", "severity": "caution", "editions": [eb]}
            if eb == "EB.15":
                v = self.gap_ocr.get(key)
                weld = self.welds_by_key.get(key)
                if weld:
                    item["severity"] = "dirty"
                    item["note"] = ("text EXISTS in EB.15 but is welded "
                                    f"into {weld['absorber']} "
                                    f"({weld['absorber_ref']}); an "
                                    "edition-absent reading is false "
                                    "(the SCEPTICISM trap)")
                    item["weld"] = {k: weld[k] for k in
                                    ("absorber", "absorber_ref", "context")}
                elif v and v.get("ocr") == "in_ocr":
                    item["severity"] = "dirty"
                    item["note"] = ("headword found in EB.15 raw OCR -- the "
                                    "parser lost it; text is recoverable, "
                                    "absence is NOT editorial")
                elif v and v.get("ocr") == "not_in_ocr":
                    if v.get("classified") == "weld":
                        # the two diagnostics disagree (SCEPTICISM case):
                        # loose v1 said welded, OCR search says not printed
                        item["severity"] = "caution"
                        item["note"] = ("conflicting evidence: v1 loose "
                                        "diagnostic filed this as welded "
                                        "into the preceding record, but "
                                        "weld v2 did not confirm and the "
                                        "headword is not in the raw OCR; "
                                        "read the preceding EB.15 record "
                                        "before asserting omission")
                    else:
                        item["severity"] = "clean_gap"
                        item["note"] = ("adjudicated against raw OCR: EB.15 "
                                        "genuinely does not print it; safe "
                                        "to read as an editorial omission")
                else:
                    item["note"] = "EB.15 gap not in the adjudication file"
            else:
                item["note"] = (f"gap in {EB_ORDINAL.get(eb, eb)} edition; "
                                "only EB.15 gaps are OCR-adjudicated -- "
                                "verify before reading as editorial")
            issues.append(item)

        # -- welds where this lineage is the absorber ----------------------
        for w in self.welds_by_absorber.get(key, []):
            issues.append({
                "check": "weld_host", "severity": "caution",
                "note": f"this article absorbed {w['display']} in EB.15; "
                        "its EB.15 char count and diff include foreign text"})

        # -- unadjudicated re-spelling candidates --------------------------
        for c in self.pending_by_key.get(key, [])[:5]:
            other = c["keep_key"] if c["drop_key"] == key else c["drop_key"]
            issues.append({
                "check": "respell_pending", "severity": "caution",
                "note": f"unadjudicated variant candidate vs {other} "
                        f"(string {c['string_ratio']:.2f}, content "
                        f"J {c['content_jaccard']:.2f}); if real, part of "
                        "this topic's history lives under the other key "
                        "(the HINDOSTAN trap)"})

        # -- char cliffs ----------------------------------------------------
        cbe = l.get("chars_by_edition") or {}
        seq = [(e, cbe[e]) for e in EB_ORDER if e in cbe]
        for (e1, c1), (e2, c2) in zip(seq, seq[1:]):
            lo, hi = min(c1, c2), max(c1, c2)
            if lo > 0 and hi / lo >= CHAR_CLIFF_RATIO and hi >= 5000:
                issues.append({
                    "check": "char_cliff", "severity": "caution",
                    "editions": [e1, e2],
                    "note": f"{c1:,} -> {c2:,} chars "
                            f"({EB_ORDINAL[e1]} -> {EB_ORDINAL[e2]}); real "
                            "editorial event or a conflated lineage -- read "
                            "before quoting"})

        sev = {i["severity"] for i in issues}
        verdict = ("dirty" if "dirty" in sev
                   else "caution" if "caution" in sev else "clean")
        return {
            "query": name, "key": key, "display": l.get("display"),
            "verdict": verdict,
            "editions_present": l.get("editions_present"),
            "chars_by_edition": cbe,
            "name_variants": l.get("name_variants") or [],
            "issues": issues,
        }


def format_report(r: dict) -> str:
    out = [f"{r.get('display') or r['query']}  [{r['verdict'].upper()}]"]
    if r.get("key") and r["key"] != r["query"]:
        out[0] += f"  (key {r['key']})"
    cbe = r.get("chars_by_edition") or {}
    if cbe:
        traj = "  ".join(f"{EB_ORDINAL.get(e, e)}:{cbe[e]:,}"
                         for e in EB_ORDER if e in cbe)
        out.append(f"  chars: {traj}")
    for i in r["issues"]:
        out.append(f"  - [{i['severity']}] {i['check']}: {i['note']}")
    if not r["issues"]:
        out.append("  no known traps")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="*", help="headwords or lineage keys")
    ap.add_argument("--batch", help="file with one headword/key per line")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--lineages", default=LINEAGES)
    args = ap.parse_args()

    names = list(args.names)
    if args.batch:
        names += [ln.strip() for ln in open(args.batch) if ln.strip()]
    if not names:
        ap.error("no headwords given")

    hc = HealthChecker(args.lineages)
    results = [hc.check(n) for n in names]
    if args.json:
        json.dump(results, sys.stdout, indent=1)
        print()
    else:
        for r in results:
            print(format_report(r))
            print()


if __name__ == "__main__":
    main()
