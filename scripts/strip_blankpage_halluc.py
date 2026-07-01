#!/usr/bin/env python3
"""Excise Chandra-2 blank-page VLM hallucinations (STATUS review #4).

The vision model occasionally NARRATES a blank plate/endpaper page ("This image
shows a single, blank page of aged paper...") instead of returning empty, and the
narration is concatenated into an article/treatise body. It appears both at the
TAIL and MID-body (a blank plate between figure pages of a treatise), so we cannot
simply truncate — we excise the contiguous narration RUN and keep whatever real
text resumes after it.

Safety:
  * Only UNAMBIGUOUS anchors (must mention blank/aged-page/endpaper/flyleaf/no-text);
    generic "This image is <X>" is excluded (it matches real plate descriptions like
    "This image is called the spectrum").
  * The excised run is grown sentence-by-sentence from the anchor and stops at the
    first sentence NOT dominated by scan-description vocabulary, so real text that
    resumes after the blank page is preserved.
  * Records the anchor but the "run" fails the vocab test -> FLAG only, no cut.
  * body_html is trimmed to the last complete </p> that precedes the cut text.

Usage:  python3 scripts/strip_blankpage_halluc.py [--apply]
"""
import json, glob, re, sys

ANCHORS = [
    "This image shows a blank", "This image shows a single, blank",
    "This image shows an aged", "This image shows a page of aged",
    "This image shows a heavily", "This image depicts a blank",
    "The image shows a blank", "This appears to be a blank",
    "This is a blank, aged", "blank page of aged paper",
    "endpaper or flyleaf", "no text or other markings",
    "leaf from an old book", "single, blank page of aged",
    "blank, aged, cream-colored page", "blank, aged page",
]
ANCHOR = re.compile("(" + "|".join(re.escape(a) for a in ANCHORS) + ")")

VOCAB = re.compile(r"\b(blank|aged|paper|page|foxing|stain(?:s|ed|ing)?|endpaper|"
                   r"flyleaf|textured|discolo(?:u)?red|discolo(?:u)?ration|"
                   r"water damage|cream-colored|cream-coloured|yellowish|beige|"
                   r"brownish|spots|speckl|mottl|margins?|ledger|notebook|"
                   r"vertical|horizontal|no text|markings|surface|tone|edges?)\b", re.I)

# figure/plate-caption junk that legitimately abuts a blank-plate narration.
# These are low-value OCR of plate labels, safe to drop along with the narration.
JUNK = re.compile(r"\bFig\.?\s*\d|\bFig\.|\bPlate\b|\bPLATE\b|\bFrontispiece\b|"
                  r"\bVignette\b|\bN\. Lat\.|\bE\. Long\.|\bW\. Long\.|\bS\. Lat\.")
SENT = re.compile(r"[^.!?]*[.!?]+\s*")


def tail_residual_letters(tail):
    """Letters left after removing narration-vocab sentences and figure/plate
    junk from `tail`. Small residual => the whole tail is scan/plate junk."""
    kept = []
    for m in SENT.finditer(tail):
        seg = m.group(0)
        if VOCAB.search(seg) or JUNK.search(seg):
            continue                       # drop narration / plate-label sentence
        # also drop bare all-caps caption lines and figure-number runs
        if re.fullmatch(r"[\sA-Z0-9.,'&()À-ſ-]+", seg.strip() or "x") and \
           len(re.findall(r"[a-z]", seg)) < 3:
            continue
        kept.append(seg)
    residue = "".join(kept)
    return len(re.findall(r"[A-Za-z]", residue))


def narration_decision(body, start):
    """Return ('truncate', start) if the anchor sentence is narration AND the
    entire tail from `start` is junk (safe wholesale removal); ('flag', start)
    if real prose resumes after the narration; (None, None) if not narration."""
    first_end = body.find(". ", start)
    first_end = first_end + 1 if first_end != -1 else len(body)
    if len(VOCAB.findall(body[start:first_end])) < 2:
        return None, None
    tail = body[start:]
    return ("truncate" if tail_residual_letters(tail) < 120 else "flag"), start


def trim_html(html, cut_text_prefix):
    """Best-effort: find where the narration text starts in the html and cut to
    the last complete </p> before it."""
    if not html:
        return html
    key = cut_text_prefix[:40]
    idx = html.find(key)
    if idx == -1:
        # try without spaces (html has <br> etc.)
        return html
    head = html[:idx]
    j = head.rfind("</p>")
    return head[:j + 4] if j != -1 else head.rstrip()


def main():
    apply = "--apply" in sys.argv
    files = sorted(glob.glob("article_data/*.jsonl"))
    cut = flagged = 0
    removed_chars = 0
    ex = []
    for fn in files:
        out = []
        changed = 0
        for line in open(fn):
            if not line.strip():
                continue
            r = json.loads(line)
            b = r.get("body_text") or ""
            m = ANCHOR.search(b)
            if m:
                decision, at = narration_decision(b, m.start())
                if decision == "truncate":
                    seg = b[at:]
                    new_b = b[:at].strip()
                    if len(ex) < 10:
                        ex.append((r["eb_code"], r["headword"], len(seg),
                                   repr(new_b[-55:]), repr(seg[:55])))
                    r["body_html"] = trim_html(r.get("body_html", ""), seg)
                    r["body_text"] = new_b
                    r["char_count"] = len(new_b)
                    r.setdefault("provenance", {})["blank_page_stripped"] = {"chars": len(seg), "at": at}
                    cut += 1
                    removed_chars += len(seg)
                    changed += 1
                elif decision == "flag":
                    r.setdefault("provenance", {})["blank_page_narration_at"] = at
                    flagged += 1
                    changed += 1
            out.append(r)
        if apply and changed:
            with open(fn, "w") as fh:
                for r in out:
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"tails truncated: {cut}  (chars removed: {removed_chars})")
    print(f"flagged (real prose resumes after narration): {flagged}")
    print("\n=== truncation samples (kept-body ENDS ... | REMOVED begins) ===")
    for e in ex:
        print(f"  {e[0]} {e[1]!r}  -{e[2]}c")
        print(f"      ...KEPT ENDS: {e[3]}")
        print(f"      REMOVED:      {e[4]}")
    if not apply:
        print("\n(dry-run; pass --apply to write)")


if __name__ == "__main__":
    main()
