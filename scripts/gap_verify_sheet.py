#!/usr/bin/env python3
"""Build a page-image verification sheet for unattributed sandwich gaps.

No further inference from the parsed tables can distinguish "the 7th edition
genuinely dropped this entry" from "the parser missed it" -- both look
identical in the data. Only the page scans can settle it.

This emits a stratified sample as a small HTML sheet: for each gap, the
neighbouring editions' evidence and a deep link to the NLS page image at the
place in the target edition where the entry should appear (located by
interpolating between the printed pages of the alphabetically adjacent
records that *were* parsed).

Verdict per row is one of:
  present  -> parser miss (the headword is visibly on the page)
  absent   -> genuine editorial omission
  unclear  -> damaged/missing scan, or the alphabetical bracket is too wide

Usage: python3 scripts/gap_verify_sheet.py [--n 40] [--out gap_verify_EB15.html]
"""
import argparse
import bisect
import html
import json
import random
import re
import unicodedata

import duckdb

NLS = ("https://digital.nls.uk/encyclopaedia-britannica/archive/"
       "{ident}#?c=0&m=0&s=0&cv={cv}")


def norm(s):
    s = (s or "").upper().replace("Æ", "AE").replace("Œ", "OE")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^A-Z]", "", s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="britannica_v2.duckdb")
    ap.add_argument("--queue", default="gap_queue_EB15.json")
    ap.add_argument("--eb", default="EB.15")
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=20260731)
    ap.add_argument("--out", default="gap_verify_EB15.html")
    args = ap.parse_args()
    con = duckdb.connect(args.db, read_only=True)
    gq = json.load(open(args.queue))

    # only rows the cheap tests could NOT explain -- those are the open question
    items = [r for r in gq["items"] if r.get("likely_cause") == "absent"]
    random.seed(args.seed)
    # stratify by size so the sample is not all one-line stubs
    big = [r for r in items if r["rank_size"] >= 1000]
    small = [r for r in items if r["rank_size"] < 1000]
    n_big = min(len(big), args.n // 2)
    sample = random.sample(big, n_big) + random.sample(small, min(len(small), args.n - n_big))
    random.shuffle(sample)

    # alphabetical index of what WAS parsed in the target edition, with pages
    recs = con.execute(
        "SELECT base_headword, headword, identifier, printed_page_start, "
        "image_page_start FROM articles WHERE eb=? AND base_headword IS NOT NULL "
        "AND headword NOT LIKE 'DISSERTATION%' AND image_page_start IS NOT NULL",
        [args.eb]).fetchall()
    tab = sorted(((norm(b), hw, ident, pp, ip) for b, hw, ident, pp, ip in recs),
                 key=lambda r: r[0])
    keys = [r[0] for r in tab]

    rows = []
    for r in sample:
        k = r["key"]
        j = bisect.bisect_left(keys, k)
        before = tab[j - 1] if j > 0 else None
        after = tab[j] if j < len(tab) else None
        # VOLUME BOUNDARY: when the predecessor is the last entry of one volume
        # and the successor opens the next, the entry could be at the end of
        # the first OR the start of the second. Linking only to the
        # predecessor's page sends the checker to the wrong book -- this is how
        # PLATA (last-of-vol-17 predecessor, actually printed first in vol 18)
        # was nearly recorded as absent. Give both links and say so.
        spans = before and after and before[2] != after[2]
        links = []
        if before:
            links.append(("end of " + str(before[2]),
                          NLS.format(ident=before[2],
                                     cv=max(int(before[4]) - 1, 0))))
        if spans and after:
            links.append(("start of " + str(after[2]),
                          NLS.format(ident=after[2],
                                     cv=max(int(after[4]) - 1, 0))))
        rows.append({"gap": r, "before": before, "after": after,
                     "links": links, "spans_volumes": bool(spans)})

    esc = html.escape
    out = ["<!doctype html><meta charset=utf-8>",
           f"<title>{args.eb} gap verification</title>",
           "<style>body{font:15px/1.5 system-ui;margin:2rem;max-width:70rem}"
           "table{border-collapse:collapse;width:100%}"
           "td,th{border:1px solid #ccc;padding:.45rem;vertical-align:top;font-size:14px}"
           "th{background:#f0f0f0;text-align:left}code{font-size:12px;color:#555}"
           ".v{white-space:nowrap}</style>",
           f"<h1>{args.eb} — unattributed sandwich gaps ({len(rows)} of "
           f"{len(items)})</h1>",
           "<p>Each row is a topic present in the editions before and after "
           f"{args.eb} but absent from it, which neither the OCR-variant test "
           "nor the weld test could explain. Open the page image and mark "
           "whether the headword is visibly printed there.</p>",
           "<p><b>present</b> = parser miss &middot; <b>absent</b> = genuine "
           "editorial omission &middot; <b>unclear</b> = bad scan or bracket "
           "too wide</p>",
           "<table><tr><th>topic</th><th>neighbour evidence</th>"
           "<th>should fall between</th><th>page image</th><th>verdict</th></tr>"]
    for x in rows:
        g = x["gap"]
        ev = " ".join(f"{e}:{v['chars']}c{'(redir)' if v['is_redirect'] else ''}"
                      for e, v in (g.get("evidence") or {}).items())
        b = f"{x['before'][1]} (p.{x['before'][3]})" if x["before"] else "?"
        a = f"{x['after'][1]} (p.{x['after'][3]})" if x["after"] else "?"
        lk = "<br>".join(f'<a href="{u}" target=_blank>{esc(lbl[:14])} ↗</a>'
                         for lbl, u in x["links"]) or "—"
        if x["spans_volumes"]:
            lk += '<br><b style="color:#b00">volume boundary — check both</b>' 
        out.append(f"<tr><td><b>{esc(g['display'])}</b><br><code>{esc(g['key'])}"
                   f"</code></td><td><code>{esc(ev)}</code></td>"
                   f"<td>{esc(b)}<br>{esc(a)}</td><td class=v>{lk}</td>"
                   f"<td class=v>☐ present ☐ absent ☐ unclear</td></tr>")
    out.append("</table>")
    open(args.out, "w").write("\n".join(out))
    print(f"unattributed gaps: {len(items)}   sampled: {len(rows)}")
    print(f"wrote {args.out}")
    print("\nA 'present' rate materially above ~0 means the 7th edition still "
          "has a parse problem;\nnear-0 means the gap excess is genuine "
          "editorial omission and Finding 1 stands as measured.")


if __name__ == "__main__":
    main()
