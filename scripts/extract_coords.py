#!/usr/bin/env python3
"""Extract printed coordinates from gazetteer entries -> places.jsonl.

The Britannica's own convention (strongest in eds 1-6): entries close with
'W. Long. 3. 11. N. Lat. 55. 57.' — degrees and minutes separated by periods.
Later editions occasionally use '55° 57′ N.' forms. We parse the encyclopedia's
OWN coordinates (no external grounding): W/S negative, degrees+minutes/60.

Gates: gazetteer-scale records only (char_count < 20k, not redirects); the
match nearest the entry's END wins (the closing convention — an interior match
may describe some other place); ranges validated (|lat|<=90, |lon|<=180).

Run: python3 scripts/extract_coords.py [--article-dir article_data] [--out places.jsonl]
"""
import argparse
import json
import re
from pathlib import Path

NUM = r"(\d{1,3})[.,°:\s]\s?(\d{1,2})?"
RE_LONGLAT = re.compile(
    r"([EW])\.?\s?[Ll]ong\w{0,5}\.?\s?" + NUM + r"[.,;:\s]{0,6}"
    r"([NS])\.?\s?[Ll]at\w{0,5}\.?\s?" + NUM)
RE_LATLONG = re.compile(
    r"([NS])\.?\s?[Ll]at\w{0,5}\.?\s?" + NUM + r"[.,;:\s]{0,6}"
    r"([EW])\.?\s?[Ll]ong\w{0,5}\.?\s?" + NUM)
RE_DEG = re.compile(
    r"(\d{1,3})°\s?(\d{1,2})?[′']?\s?([NS])\.?,?[^.;]{0,20}?"
    r"(\d{1,3})°\s?(\d{1,2})?[′']?\s?([EW])")


def val(deg, minute):
    return int(deg) + (int(minute) if minute else 0) / 60.0


def lon_val(lod, lom, lam, dotted=True):
    """Longitude, decoding the sub-degree convention: whole degrees are printed
    with an explicit minutes field ('W. Long. 27. 0.'), so a minute-LESS
    longitude next to a minuted latitude is minutes of a dropped 0° field
    ('ANCASTER ... W. Long. 30. N. Lat. 52. 30.' = 0°30'W — Ancaster is at
    0°32'W; reading it as 30° put half of Britain in the mid-Atlantic).
    Applies to the DOTTED notation only: an explicit degree symbol ('Long. 10°',
    Leghorn) is literal degrees."""
    if dotted and lom is None and lam is not None and int(lod) <= 59:
        return int(lod) / 60.0
    return val(lod, lom)


def parse(text):
    """Return (pos, lat, lon, raw) for the match closest to the entry end."""
    cands = []
    for m in RE_LONGLAT.finditer(text):
        ew, lod, lom, ns, lad, lam = m.groups()
        cands.append((m.start(), val(lad, lam) * (1 if ns.upper() == "N" else -1),
                      lon_val(lod, lom, lam) * (1 if ew.upper() == "E" else -1), m.group(0)))
    for m in RE_LATLONG.finditer(text):
        ns, lad, lam, ew, lod, lom = m.groups()
        cands.append((m.start(), val(lad, lam) * (1 if ns.upper() == "N" else -1),
                      lon_val(lod, lom, lam) * (1 if ew.upper() == "E" else -1), m.group(0)))
    for m in RE_DEG.finditer(text):
        lad, lam, ns, lod, lom, ew = m.groups()
        cands.append((m.start(), val(lad, lam) * (1 if ns.upper() == "N" else -1),
                      lon_val(lod, lom, lam, dotted=False) * (1 if ew.upper() == "E" else -1),
                      m.group(0)))
    cands = [c for c in cands if abs(c[1]) <= 90 and abs(c[2]) <= 180]
    if not cands:
        return None
    return max(cands, key=lambda c: c[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--article-dir", default="article_data")
    ap.add_argument("--out", default="places.jsonl")
    args = ap.parse_args()
    n = 0
    with open(args.out, "w") as out:
        for path in sorted(Path(args.article_dir).glob("*.jsonl")):
            for i, line in enumerate(path.open()):
                r = json.loads(line)
                if r["is_cross_reference"] or r["char_count"] >= 20000 or r["char_count"] < 40:
                    continue
                hit = parse(r["body_text"])
                if not hit:
                    continue
                pos, lat, lon, raw = hit
                out.write(json.dumps({
                    "headword": r["headword"], "base": r["base_headword"],
                    "eb": r["eb_code"], "lat": round(lat, 4), "lon": round(lon, 4),
                    "raw": raw[:60], "chars": r["char_count"],
                    "ref": f"{path.name}:{i}"}, ensure_ascii=False) + "\n")
                n += 1
    print(f"{n} placed entries -> {args.out}")


if __name__ == "__main__":
    main()
