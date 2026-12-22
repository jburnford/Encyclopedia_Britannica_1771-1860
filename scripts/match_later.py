#!/usr/bin/env python3
"""Decide which same-headword articles in a later edition continue an older topic.

The site threads editions 1-8 by word-for-word overlap. The 11th was rewritten,
so LONDON (1860) and LONDON (1911) share almost no phrasing. This compares the
SUBJECT instead, and matches topics rather than single printings:

1. Old topics: start from the site's overlap threads, then merge fragments of one
   topic (a rewrite between two old editions used to look like a second topic).
2. Score each later article against each topic: distinctive opening words, dates,
   forename, regnal number, qualifier (GULF OF, EARLS OF). Conflicts veto.
3. One later article per topic. A general old article ("CHARLES, the name of
   several kings") is a trunk: specific later articles get "split_of" instead.

Hand-labelled check (2026-12-22, one labeller): on headwords with several articles,
about 13% of decisions were wrong with the first record-level matcher and 7-8% with
this one on samples it was not designed on. "also" (possible merges) is unevaluated.

Output: {"matches": {later ref: {"to", "why", "score", "split_of"?, "also"?}},
         "topics": {lineage key: [[old refs of one topic], ...]}}

Run: python3 scripts/match_later.py --lineages L.jsonl --article-dir D \
         --later ED11 --later-dir D11 --out M.json
"""
import argparse
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from build_wiki import EDITION_ORDER, jaccard, norm_headword as norm, sketch

OPEN = 1500
HONORIFIC = {"SIR", "SAINT", "ST", "LORD", "LADY", "COUNT", "BARON", "DUKE", "EARL", "THE", "OF",
             "VON", "DE", "VAN", "JR", "DR", "KING", "QUEEN", "POPE", "MARQUIS", "PRINCE"}
PLACE = re.compile(r"\b(town|city|village|parish|river|county|province|island|borough|department|lake|"
                   r"mountain|seaport|district|capital|kingdom|country|bay|cape|state)\b", re.I)


def fold(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c))


def words(t):
    # crude stem, so boundary/boundaries and Greek/Greeks agree
    return [w[:6] for w in re.findall(r"[a-z]{4,}", fold(t).lower())]


def years(t):
    return set(re.findall(r"\b1[0-8]\d\d\b", t))



EDYEAR = {"EB.1": 1771, "EB.4": 1780, "EB.5": 1797, "EB.7": 1801, "EB.9": 1810, "EB.10": 1817,
          "EB.11": 1823, "EB.12": 1824, "EB.15": 1842, "EB.16": 1860}
ROMAN = re.compile(r"^(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})$")
ROLE = {"GULF", "LAKE", "EARLS", "EARL", "DUKES", "UNIVERSITY", "BATTLE", "BATTLES", "FEAST", "MOUNT", "BARON",
        "BARONS", "GOSPEL", "EPISTLE", "EPISTLES", "BOARD", "LETTERS", "TERRITORIAL", "CAPE", "RIVER", "ISLANDS",
        "ISLAND", "FAMILY", "COUNTY", "SIEGE", "TREATY", "BOOK", "BOOKS", "ORDER", "ORDERS", "HOUSE", "MARQUESSES",
        "VISCOUNTS", "COUNTS", "COUNCIL", "COUNCILS", "ACTS", "LAW", "LAWS", "SEA", "BAY", "FORT", "PEACE", "CONGRESS",
        "CONFERENCE", "CONVENTION", "STRAIT", "STRAITS", "DUCHY", "KINGDOM", "PRINCIPALITY", "WAR", "WARS", "ISLE",
        "TITLE", "LORDS", "CANAL", "FALLS", "MOUNTAINS", "DESERT", "SYNOD", "SYNODS", "DIET", "EDICT", "DUKE", "PORT"}
STOPQ = HONORIFIC | {"OR", "AND", "IN", "LE", "LA", "DU", "DES", "DI", "DA", "DER", "DEN", "ST", "S", "A", "AN"}
GENERAL = re.compile(r"\b(?:the )?name (?:of|borne by|given to|common to) (?:several|many|two|three|four|five|six|seven|"
                     r"eight|numerous|various|a (?:large )?number|some)\b", re.I)
P = dict(bar=0.12, bar_plain=0.07, merge=0.12, merge_lone=0.06, slack=0.10, also=0.15)

def toks(s):
    return re.findall(r"[A-Z]+", fold(s).upper().replace("Æ", "AE").replace("Œ", "OE"))

def covered(t, key):
    return (len(t) >= 3 and t in key) or key.startswith(t[:5]) or t.startswith(key[:5]) or key == t

def parse_new(title, text, key):
    t = re.sub(r"\([^)]*\)", " ", title)
    pre, _, post = t.partition(",")
    num, extra = None, []
    for w in toks(pre):
        if ROMAN.match(w) and len(toks(pre)) > 1: num = w
        elif not covered(w, key) and w not in STOPQ: extra.append(w)
    pw = toks(post)
    role = [w for w in pw if w in ROLE]
    if not role and pw and pw[-1] in ("OF", "THE") and len(pw) >= 2:
        role = [w for w in pw if w not in STOPQ][:1]
    fore = [] if role else [w for w in pw if len(w) >= 3 and w not in STOPQ]
    m = re.match(r"[^()]{0,60}?\(?(?:c\.|b\.|d\.|fl\.)?\s*(\d{3,4})\s*(?:\?)?\s*[–-]\s*(?:c\.\s*)?(\d{3,4})?", text[:90])
    b = int(m[1]) if m else None
    d = int(m[2]) if m and m[2] else None
    if b and d and d < b: b = d = None        # B.C. or junk
    return dict(num=num, extra=extra, role=role, fore=fore, b=b, d=d, general=bool(GENERAL.search(text[:200])),
                plain=not (num or extra or role or fore or b),
                personish=bool(num or fore or b or re.search(r"\b(king|queen|emperor|pope|bishop|duke|prince|saint)s?\b", text[:90], re.I)),
                family=bool(re.search(r"\bfamily\b", text[:80], re.I)))

def parse_old(headword, text, key):
    h = fold(headword).upper()
    T = fold(text).upper()
    pre, _, post = h.partition(",")
    num, extra = None, []
    for w in toks(pre):
        if ROMAN.match(w) and len(toks(pre)) > 1: num = w
        elif not covered(w, key) and w not in STOPQ and w != "NEW": extra.append(w)
    if not num:
        m = re.match(r"\W*[A-Z']+\s+([IVX]{1,5})\b[.,]", T[:40])
        if m and ROMAN.match(m[1]) and m[1] != "I": num = m[1]
    # text after the headword: 'KEY, John, a ...' / 'KEY (Peter John), was'
    after = T[len(h):] if T.startswith(h) else T
    zone = h + " " + T[:len(h) + 60]
    fzone = post + " " + after[:60]
    m = re.search(r"\bBORN\b[^.;]{0,90}?\b(1[0-8]\d\d|[2-9]\d\d)\b", T[:500])
    b = int(m[1]) if m else None
    m2 = re.search(r"\(\s*(1[0-8]\d\d)\s*[-–]\s*(1[0-8]\d\d)\s*\)", T[:160])
    if m2: b = int(m2[1])
    own = re.match(r"\W*\(?\s*((?:ST|SIR|DR)\.?\s+)?([A-Z][A-Z]+)\b", post + " " if post.strip() else after[:40])
    # explicit forename directly after the headword, judged on original case
    raw_after = text[len(headword):len(headword) + 40] if text.upper().startswith(headword.upper()) else ""
    m3 = re.match(r"\s*[,(]\s*((?:Sir|Dr|St)\.?\s+)?([A-Z][a-z]{2,}|[A-Z]{3,})\b", raw_after)
    ownf = None
    if post.strip():
        mm = re.match(r"\s*\(?((?:Sir|Dr|St|Lord|Madame)\.?\s+)?([A-Z][A-Za-z]{2,})", fold(headword.partition(",")[2]))
        ownf = mm[2].upper() if mm and mm[2].upper() not in STOPQ | ROLE | {"SEE", "THE"} else None
    elif m3 and m3[2].upper() not in STOPQ and m3[2][0].isupper() and m3[2].upper() not in ("SEE", "THE", "ONE"):
        ownf = fold(m3[2]).upper()
    g = GENERAL.search(text[:200])
    gwords = [fold(w).upper() for w in re.findall(r"\b[A-Z][a-z]{3,}", re.split(r"[.;]", text[g.end():g.end() + 70])[0])] if g else []
    return dict(num=num, extra=extra, zone=zone, fzone=fzone, b=b, ownf=ownf, gwords=gwords,
                general=bool(GENERAL.search(text[:200])), stub=len(text) < 160 and bool(re.search(r"\bSee\b", text)),
                born=bool(re.search(r"\bborn\b", text[:300])))

def has(zone, w, k=4):
    return bool(re.search(rf"\b{re.escape(w[:k])}", zone))

def same_name(a, b):
    """ERNST/ERNEST, FRANCISCO/FRANCESCO, JOHN/JOHANN"""
    return a[:4] == b[:4] or (len(a) >= 5 and len(b) >= 5 and a[:3] == b[:3] and abs(len(a) - len(b)) <= 2 and a[-1] == b[-1])

def run(D, P=P):
    text, df, n = D["text"], D["df"], D["n"]
    def vec(ref, key):
        c = Counter(w for w in words(text[ref][:1500]) if not key.startswith(w.upper()))
        v = {w: (1 + math.log(k)) * math.log(n / (1 + df[w])) for w, k in c.items()}
        z = math.sqrt(sum(x * x for x in v.values())) or 1
        return {w: x / z for w, x in v.items()}
    def cos(a, b):
        if len(a) > len(b): a, b = b, a
        return sum(x * b.get(w, 0) for w, x in a.items())
    out, topics_out, stats = {}, {}, Counter()
    for l in D["lin"]:
        key = l["key"]
        old = [m for m in l["members"] if m["eb"] != D["later"] and not m["is_redirect"]]
        new = [m for m in l["members"] if m["eb"] == D["later"] and not m["is_redirect"]]
        V = {m["ref"]: vec(m["ref"], key) for m in old + new}
        PO = {o["ref"]: parse_old(o["headword"], text[o["ref"]], key) for o in old}
        PN = {m["ref"]: parse_new(m["headword"], text[m["ref"]], key) for m in new}
        mem = {m["ref"]: m for m in l["members"]}
        # ---------- 1. old TOPICS: site threads, then merge fragments ----------
        topics = [list(t) for t in l["old_threads"]]
        lone = max(Counter(o["eb"] for o in old).values()) == 1
        def compat(a, b):      # structured evidence must not conflict
            pa, pb = PO[a], PO[b]
            if pa["num"] and pb["num"] and pa["num"] != pb["num"]: return False
            if pa["b"] and pb["b"] and abs(pa["b"] - pb["b"]) > 5: return False
            if pa["ownf"] and pb["ownf"] and pa["ownf"][:4] != pb["ownf"][:4]: return False
            ea, eb_ = set(x[:5] for x in pa["extra"]), set(x[:5] for x in pb["extra"])
            if ea != eb_ and (ea or eb_) and not (ea <= set(w[:5] for w in toks(pb["zone"])) and eb_ <= set(w[:5] for w in toks(pa["zone"]))):
                return False
            return True
        def tsim(A, B):
            best = -1
            for a in A:
                for b in B:
                    if not compat(a, b): return -1
                    ta, tb = text[a][:160].lower(), text[b][:160].lower()
                    na, nb = re.sub(r"[^a-z]", "", ta)[:70], re.sub(r"[^a-z]", "", tb)[:70]
                    s = 1.0 if (len(na) > 25 and (na[:40] == nb[:40])) else cos(V[a], V[b])
                    if s < 1 and min(len(text[a]), len(text[b])) < 200:   # short stubs: word overlap of the whole stub
                        wa, wb = set(words(ta)), set(words(tb))
                        if wa and wb: s = max(s, len(wa & wb) / len(wa | wb) * 0.8)
                    eq_head = norm(mem[a]["headword"]) == norm(mem[b]["headword"]) and norm(mem[a]["headword"]) != key
                    if eq_head: s += 0.15
                    best = max(best, s)
            return best
        while True:
            cand = []
            for i in range(len(topics)):
                ei = {mem[r]["eb"] for r in topics[i]}
                for j in range(i + 1, len(topics)):
                    if ei & {mem[r]["eb"] for r in topics[j]}: continue
                    s = tsim(topics[i], topics[j])
                    if s >= (P["merge_lone"] if lone else P["merge"]): cand.append((s, i, j))
            if not cand: break
            s, i, j = max(cand)
            topics[i] += topics[j]; del topics[j]
            stats["thread merges"] += 1
        topic_of = {r: ti for ti, t in enumerate(topics) for r in t}
        topics_out[key] = topics
        order = {m["ref"]: k for k, m in enumerate(old)}
        # ---------- 2. pair scores (record level), then topic level ----------
        def pair(m, o):
            pn, po = PN[m["ref"]], PO[o["ref"]]
            tm, to = text[m["ref"]][:1500], text[o["ref"]][:1500]
            s = cos(V[m["ref"]], V[o["ref"]]) + 0.08 * min(len(years(tm[:400]) & years(to[:700])), 2)
            why, veto = "subject words", False
            gen = po["general"] and not pn["general"]
            if pn["num"] and not gen:
                if po["num"] == pn["num"]: s, why = s + 0.05, "regnal number"
                elif po["num"]: s, veto = s - 0.30, True
            elif po["num"] and not pn["general"] and not pn["extra"]:
                s -= 0.10
            if pn["extra"]:
                if all(has(po["zone"], w, 5) for w in pn["extra"]): s, why = s + 0.25, "qualified headword"
                else: s, veto = s - 0.25, True
            elif po["extra"] and not all(has(fold(m["headword"] + " " + tm[:70]).upper(), w, 5) for w in po["extra"]):
                s, veto = s - 0.25, True
            if pn["fore"]:
                if (same_name(po["ownf"], pn["fore"][0]) if po["ownf"] and po["ownf"] not in ("MADAME", "LORD", "LADY") else
                        any(has(po["fzone"], f) for f in pn["fore"][:2]) or has(po["zone"], pn["fore"][0])):
                    s, why = s + 0.12, "forename"
                else:
                    s, veto = s - (0.35 if po["ownf"] else 0.25), True
            elif pn["role"]:
                if any(has(po["zone"], r) for r in pn["role"]): s, why = s + 0.10, "qualifier"
                else: s, veto = s - 0.30, True
            elif PLACE.search(tm[:200]) and PLACE.search(to[:200]):
                s, why = s + 0.04, "place"
            if pn["b"]:
                if po["b"]:
                    dlt = abs(pn["b"] - po["b"])
                    if dlt <= 3: s, why = s + 0.25, "birth year"
                    elif (sum(x != y for x, y in zip(str(pn["b"]), str(po["b"]))) == 1 and why == "forename"
                          and pn["d"] and str(pn["d"]) in text[o["ref"]]):
                        pass                      # one-digit slip in a transcription, same death year in the old text
                    elif dlt >= 8: s, veto = s - 0.35, True
                    else: s -= 0.10
                if EDYEAR[o["eb"]] < pn["b"] + 20: s, veto = s - 0.5, True
                yo = [int(y) for y in years(to[:700])]
                if not po["b"] and yo and max(yo) < pn["b"] - 5 and not gen: s, veto = s - 0.30, True
            if re.search(r"U\.S\.A|Canada|Australia|New Zealand", tm[:220]) and not re.search(
                    r"United States|America|Canada|Australia|New Zealand|New Holland|New England", to[:400]):
                s, veto = s - 0.2, True
            pl_n, pl_o = bool(PLACE.search(tm[:120])), bool(PLACE.search(to[:120]))
            per_o = bool(po["born"] or po["ownf"] or po["num"])
            if pl_n != pl_o and (re.search(r"\bborn\b", tm[:300]) or po["born"]):
                s -= 0.1
            elif (pn["personish"] and not pl_n and pl_o and not per_o) or (pl_n and not pn["personish"] and per_o and not pl_o):
                s, veto = s - 0.15, True
            if pn["family"] and not re.search(r"\bfamily\b", to[:200], re.I):
                s, veto = s - 0.10, True
            if gen and po["gwords"] and not any(has(fold(tm[:250]).upper(), w, 5) for w in po["gwords"]):
                s, veto = s - 0.20, True
            return s, why, veto
        sc = defaultdict(dict)      # new ref -> topic -> (score, old ref, why, veto)
        for m in new:
            for o in old:
                s, why, veto = pair(m, o)
                ti = topic_of[o["ref"]]
                cur = sc[m["ref"]].get(ti)
                if cur is None or (round(s, 2), order[o["ref"]]) > (round(cur[0], 2), order[cur[1]]):
                    sc[m["ref"]][ti] = (s, o["ref"], why, veto)
        def bar(m, ti):
            s, o, why, veto = sc[m["ref"]][ti]
            plain_old = (all(not PO[r]["extra"] and not PO[r]["num"] and not PO[r]["ownf"] and not PO[r]["born"]
                             for r in topics[ti]) and not all(PO[r]["stub"] for r in topics[ti]))
            return P["bar_plain"] if (PN[m["ref"]]["plain"] and plain_old and not veto) else P["bar"]
        def tgeneral(ti):
            return any(PO[r]["general"] and not PO[r]["stub"] for r in topics[ti])
        cands = sorted(((s, m, ti) for m in new for ti, (s, o, w, v) in sc[m["ref"]].items()),
                       key=lambda x: (-round(x[0], 2), -x[1]["chars"]))
        best = {m["ref"]: max(v[0] for v in sc[m["ref"]].values()) for m in new}
        used_new, used_top = {}, {}
        # a general old article ("CHARLES, the name of several kings ...") is a trunk: only a general 11th
        # article continues it; the specific kings branch off it (split_of)
        for s, m, ti in cands:
            r = m["ref"]
            if r in used_new or s < bar(m, ti): continue
            if s < best[r] - P["slack"]: continue        # no forced pairing far below own best
            o, why = sc[r][ti][1], sc[r][ti][2]
            if tgeneral(ti) and not PN[r]["general"] and PN[r]["personish"]:
                used_new[r] = None
                out[r] = {"to": None, "split_of": o, "score": round(s, 3), "why": "split of general article"}
                stats["split_of"] += 1
                continue
            if ti in used_top: continue
            used_new[r] = ti; used_top[ti] = r
            out[r] = {"to": o, "why": why, "score": round(s, 3)}
        for m in new:
            r = m["ref"]
            if r in out:
                if out[r]["to"]:
                    stats["matched"] += 1
                    ti = used_new[r]
                    if PN[r]["plain"] or PN[r]["general"]:       # merges: other untaken topics this article also covers
                        also = [sc[r][tj][1] for tj in sc[r] if tj != ti and tj not in used_top
                                and sc[r][tj][0] >= P["also"] and not sc[r][tj][3]]
                        if also: out[r]["also"] = also; stats["with merged-in topics"] += 1
                continue
            bt = max(sc[r], key=lambda t: sc[r][t][0])
            out[r] = {"to": None, "best": sc[r][bt][1], "score": round(sc[r][bt][0], 3)}
            stats["separate"] += 1
        for m in new:      # shortlist for a second opinion on hard cases
            r = m["ref"]
            top = sorted(sc[r].values(), key=lambda x: -x[0])[:6]
            out[r]["cands"] = [[x[1], round(x[0], 3)] for x in top]
    return out, topics_out, stats


def old_threads(l, sk, later):
    """The site's overlap threads over the old members (build_wiki pass 2)."""
    order = {e: i for i, e in enumerate(EDITION_ORDER)}
    subs = sorted((m for m in l["members"] if not m["is_redirect"] and m["eb"] != later),
                  key=lambda m: (order[m["eb"]], -m["chars"]))
    threads = []
    for m in subs:
        best, bj = None, 0.15
        for ti, t in enumerate(threads):
            if any(x["eb"] == m["eb"] for x in t):
                continue
            j = jaccard(sk.get(t[-1]["ref"], b""), sk.get(m["ref"], b""))
            if j is not None and j > bj:
                best, bj = ti, j
        if best is None:
            threads.append([m])
        else:
            threads[best].append(m)
    return [[m["ref"] for m in t] for t in threads]


def main():
    ap = argparse.ArgumentParser()
    for a in ("--lineages", "--article-dir", "--later", "--later-dir", "--out"):
        ap.add_argument(a, required=True)
    a = ap.parse_args()
    lin = [l for l in map(json.loads, open(a.lineages))
           if any(m["eb"] == a.later and not m["is_redirect"] for m in l["members"])
           and any(m["eb"] != a.later and not m["is_redirect"] for m in l["members"])]
    need = {m["ref"]: m["chars"] for l in lin for m in l["members"] if not m["is_redirect"]}
    text, sk, df, n = {}, {}, Counter(), 0
    for d in (a.article_dir, a.later_dir):
        for p in sorted(Path(d).glob("*.jsonl")):
            for i, line in enumerate(open(p)):
                t = json.loads(line)["body_text"]
                df.update(set(words(t[:OPEN])))
                n += 1
                ref = f"{p.name}:{i}"
                if ref in need:
                    text[ref] = t[:4000]
                    if need[ref] > 120:
                        sk[ref] = sketch(t)
    for l in lin:
        l["old_threads"] = old_threads(l, sk, a.later)
    out, topics, stats = run({"lin": lin, "text": text, "df": df, "n": n, "later": a.later})
    json.dump({"matches": out, "topics": topics}, open(a.out, "w"))
    print(len(lin), "shared headwords", dict(stats))


if __name__ == "__main__":
    main()
