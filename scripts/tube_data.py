"""Data for the front-page tube map: every volume's range and first article, and the
volume in which each edition printed the map's five topics.  Writes tube_map.json.
usage: tube_data.py LINEAGES OUT.json ARTICLE_DIR [ARTICLE_DIR ...]"""
import glob, json, os, re, sys, unicodedata
from bisect import bisect_right

EDS = ["EB.1", "EB.4", "EB.5", "EB.7", "EB.9", "EB.10", "EB.11", "EB.12", "EB.15", "EB.16", "ED9", "ED11"]
LINES = ["AGRICULTURE", "CHEMISTRY", "ELECTRICITY", "MEDICINE", "SCOTLAND"]

def key(s):
    s = s.replace("Æ", "AE").replace("æ", "ae").replace("Œ", "OE").replace("œ", "oe")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return re.sub("[^A-Z]", "", s.upper())

def ordered(ks):
    """indexes of a longest alphabetical run: skips title pages, errata, plates"""
    tails, at, prev = [], [], [None] * len(ks)
    for i, k in enumerate(ks):
        j = bisect_right(tails, k)
        if j == len(tails): tails.append(k); at.append(i)
        else: tails[j] = k; at[j] = i
        prev[i] = at[j - 1] if j else None
    out, i = [], at[-1]
    while i is not None: out.append(i); i = prev[i]
    return out[::-1]

def main(lineages, out, *dirs):
    vols = {}
    for d in dirs:
        for f in sorted(glob.glob(d + "/*.jsonl")):
            b = os.path.basename(f); eb = b.split("_")[0]
            if eb not in EDS: continue
            rows = [(i, a) for i, a in enumerate(map(json.loads, open(f)))
                    if a["type"] != "plate" and key(a.get("base_headword") or a["headword"])]
            v = vols.setdefault(eb, {}).setdefault(int(rows[0][1]["volume_num"]), {"n": 0, "parts": []})
            v["n"] += len(rows)
            diss = [r for r in rows if r[1]["headword"].upper().startswith("DISSERTATION")]
            if len(diss) >= 3 and len(rows) < 10:
                run = diss
                v["name"] = "Preliminary dissertations"
            else:
                ix = ordered([key(a.get("base_headword") or a["headword"]) for _, a in rows])
                run = [rows[i] for i in ix]
                # the range in the NLS file name, e.g. _v04_CAA-CIC_; start at its first entry
                m = re.search(r"_v\d+_(?:Part\d_)?([A-Za-z][A-Za-z-]*?)-([A-Z][A-Za-z-]*|Appendix)_", b)
                if eb == "ED11":
                    a, z = (re.split(r"[ ,(]", r[1]["headword"])[0] for r in (run[0], run[-1]))
                elif m:
                    a, z = m.group(1).replace("-", " ").upper(), m.group(2).replace("-", " ").upper()
                    if z == "APPENDIX": z = "ZYM"
                    run = [r for r in run if key(r[1]["headword"]).startswith(key(a))] [:1] + run[1:] or run
                else:
                    a = z = (re.search(r"_v\d+_([A-Z])_", b) or [None, ""])[1]
                v["range"] = (v["range"][0] if v.get("range") else a, z)
            v["parts"].append([b, run[0][0], run[0][1]["headword"], run[-1][1]["headword"]])
    lines = {k: {} for k in LINES}
    for l in open(lineages):
        r = json.loads(l)
        if r["key"] in lines:
            for m in r["members"]:
                if m["is_redirect"] or key(m["headword"]) != r["key"]: continue
                o = lines[r["key"]].get(m["eb"])
                if not o or m["chars"] > o["chars"]:
                    lines[r["key"]][m["eb"]] = {x: m[x] for x in ("ref", "vol", "page", "chars")}
    res = {"volumes": {e: {str(v): {"n": x["n"], "name": x.get("name"), "first": x["parts"][0][:3], "range": " – ".join(dict.fromkeys(q for q in x.get("range", ()) if q)), "last": x["parts"][-1][3]}
                           for v, x in sorted(vols.get(e, {}).items())} for e in EDS if e in vols}, "lines": lines}
    json.dump(res, open(out, "w"), ensure_ascii=False, indent=0)
    for e, vs in res["volumes"].items():
        print(e, len(vs), " | ".join(f'{v}: {x["name"] or x["range"]} [{x["first"][2]}]' for v, x in vs.items()))
    for k, m in lines.items(): print(k, {e: (x["vol"], x["chars"]) for e, x in m.items()})

main(*sys.argv[1:])
