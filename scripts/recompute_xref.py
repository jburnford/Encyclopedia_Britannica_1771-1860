#!/usr/bin/env python3
"""Recompute is_cross_reference from body SHAPE, fixing the systematic
misclassification in both directions (STATUS review #1).

The parser's original is_cross_reference() only returns True when the residual
before the first "See" is empty after stripping the headword + one paren + one
domain clause. That misclassifies:

  * False-NEGATIVES: a qualifier / apposition / alt-name between the headword and
    "See" defeats the empty-residual test:
        "RUBBER, INDIA. See CAOUTCHOUC."
        "BUCKINGHAM, John Sheffield, duke of. See SHEFFIELD."
        "ABEL TREE, or ABELE TREE, an obsolete name... See POPULUS, BOTANY Index."
  * False-POSITIVES: a full article that merely OPENS with "See X" then continues
    at length is flagged True:
        "COAL-MINE. See COALERY. Maliciously setting fire to coal-mines..." (96 KB)

Method: strip the leading headword, ALL "See TARGET..." directives (to the next
period), parenthticals, a leading "or <ALTNAME>" apposition, and one domain
clause; count the LETTERS remaining = descriptive residual. Then:
  * residual >= BIG  -> article  (flip a wrong is_xref=True to False)
  * residual <= SMALL-> redirect (flip a wrong is_xref=False to True)
  * SMALL < residual < BIG -> leave the existing flag untouched (gray zone)

Two-sided + a dead-band in the middle keeps genuine short glosses
("ABLACTATION, or weaning a child from the breast. See WEANING.") untouched.

Usage:
  python3 scripts/recompute_xref.py            # dry-run: histogram + samples
  python3 scripts/recompute_xref.py --apply    # rewrite article_data/*.jsonl
"""
import json, glob, re, sys, collections

SMALL = 12      # <= this many descriptive letters -> redirect
BIG    = 200    # >= this many descriptive letters -> article

_SEE_DIR = re.compile(r"\bSee\b[^.]*\.?")
_PAREN   = re.compile(r"\([^)]*\)")
_APPOS   = re.compile(r"^\s*,?\s*or\s+[A-Z][A-Za-z-]+(?:\s+[A-Z][A-Za-z-]+)?", re.I)
_DOMAIN  = re.compile(
    r"^(?:a\s+(?:term|word|name)\s+(?:used\s+)?(?:in|of|among|amongst)"
    r"|in|among|amongst|of|used\s+(?:in|among|amongst))\s+[^,.]+", re.I)
_HASSEE  = re.compile(r"\bSee\b")


def descriptive_residual(headword: str, body: str) -> int:
    b = (body or "").strip()
    hw = (headword or "").strip()
    if hw and b[:len(hw)].upper() == hw.upper():
        b = b[len(hw):]
    b = b.strip(" ,.;:")
    b = _APPOS.sub("", b).strip(" ,.;:")          # "or ABELE TREE"
    b = _DOMAIN.sub("", b, count=1).strip(" ,.;:")  # "in Botany" / "INDIA"? (caps qualifier handled below)
    # a bare caps qualifier ("INDIA", "John Sheffield, duke of") before the first See
    m = _HASSEE.search(b)
    pre = b[:m.start()] if m else b
    # strip See-directives from the whole remaining body
    b = _SEE_DIR.sub(" ", b)
    b = _PAREN.sub(" ", b)
    letters = re.sub(r"[^A-Za-z]", "", b)
    return len(letters), pre.strip(" ,.;:")


def classify(headword, body, cur_flag):
    if not _HASSEE.search(body or ""):
        return cur_flag, "no-see"
    resid, pre = descriptive_residual(headword, body)
    if resid >= BIG:
        return False, f"article(resid={resid})"
    if resid <= SMALL:
        return True, f"redirect(resid={resid})"
    return cur_flag, f"grayband(resid={resid})"


def main():
    apply = "--apply" in sys.argv
    files = sorted(glob.glob("article_data/*.jsonl"))
    n = flip_to_true = flip_to_false = unchanged = 0
    band = collections.Counter()
    ex_true, ex_false = [], []
    per_file = {}
    for fn in files:
        out = []
        changed = 0
        for line in open(fn):
            if not line.strip():
                continue
            r = json.loads(line)
            n += 1
            cur = r.get("is_cross_reference")
            new, why = classify(r.get("headword", ""), r.get("body_text", ""), cur)
            band[why.split("(")[0]] += 1
            if new != cur:
                if new:
                    flip_to_true += 1
                    if len(ex_true) < 8:
                        ex_true.append((r["eb_code"], r.get("headword"), (r.get("body_text") or "")[:130]))
                else:
                    flip_to_false += 1
                    if len(ex_false) < 8:
                        ex_false.append((r["eb_code"], r.get("headword"), r.get("char_count"), (r.get("body_text") or "")[:110]))
                if apply:
                    prov = r.setdefault("provenance", {})
                    prov["xref_recomputed"] = {"from": cur, "to": new, "why": why}
                    r["is_cross_reference"] = new
                changed += 1
            else:
                unchanged += 1
            out.append(r)
        if apply and changed:
            with open(fn, "w") as fh:
                for r in out:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        if changed:
            per_file[fn.split("/")[-1]] = changed

    print(f"records scanned:   {n}")
    print(f"band breakdown:    {dict(band)}")
    print(f"flip -> True (redirect): {flip_to_true}")
    print(f"flip -> False (article): {flip_to_false}")
    print(f"unchanged:         {unchanged}")
    print()
    print("=== sample flip -> True (now redirect) ===")
    for e in ex_true:
        print(f"  {e[0]} {e[1]!r} :: {e[2]}")
    print("\n=== sample flip -> False (now article) ===")
    for e in ex_false:
        print(f"  {e[0]} {e[1]!r} cc={e[2]} :: {e[3]}")
    if apply:
        print("\nAPPLIED. files changed:", len(per_file))


if __name__ == "__main__":
    main()
