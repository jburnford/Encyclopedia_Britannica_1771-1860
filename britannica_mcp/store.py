"""Query layer: plain Python over the SQLite index. No language model, no embeddings."""
import json, os, re, sqlite3, threading, unicodedata
from collections import Counter, defaultdict
from difflib import get_close_matches

# `code` is the shelfmark used in the site's addresses. EB.9 and EB.11 are the 4th and
# 6th editions there, so callers only ever see `ed`.
EDITIONS = [dict(zip(("ed", "code", "year", "label"), x)) for x in (
    ("1", "EB.1", 1771, "1st ed. (1771)"), ("2", "EB.4", 1783, "2nd ed. (1778–83)"), ("3", "EB.5", 1797, "3rd ed. (1797)"),
    ("3S", "EB.7", 1801, "Supplement to the 3rd ed. (1801)"), ("4", "EB.9", 1810, "4th ed. (1810)"),
    ("5", "EB.10", 1815, "5th ed. (1815)"), ("6", "EB.11", 1823, "6th ed. (1823)"),
    ("6S", "EB.12", 1824, "Supplement to the 4th–6th eds. (1824)"), ("7", "EB.15", 1842, "7th ed. (1842)"),
    ("8", "EB.16", 1860, "8th ed. (1853–60)"), ("11", "ED11", 1911, "11th ed. (1910–11)"))]
LABEL = {e["ed"]: e["label"] for e in EDITIONS}
ORDER = {e["ed"]: i for i, e in enumerate(EDITIONS)}
WIKI = "https://jimclifford.ca/britannica-wiki"
DB = os.environ.get("BRITANNICA_DB", "/mnt/data/jic823/britannica_mcp/corpus.sqlite")


STOP = set("a an and are as at be by did do does for from how in is it of on or s that the to was were what when where which who why with not".split())


def norm_headword(s):
    for a, b in (("Æ", "AE"), ("æ", "ae"), ("Œ", "OE"), ("œ", "oe")):
        s = s.replace(a, b)
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return re.sub("[^A-Z]", "", s.upper())


def ed_code(x):
    x = re.sub(r"(st|nd|rd|th)?\s*(ed\.?|edition)?$", "", str(x).strip(), flags=re.I).upper().replace("SUPPLEMENT", "S").replace(" ", "")
    if x in ("9", "10"):
        raise ValueError(f"The {x}th edition is not in the corpus yet. Available: {', '.join(LABEL)}")
    if x not in LABEL:
        raise ValueError(f"Unknown edition {x!r}. Use one of: {', '.join(LABEL)} (3S and 6S are the supplements)")
    return x


def sentences(t):
    out, a = [], 0
    for m in re.finditer(r"(?<=[.?!;])\s+(?=[A-Z“\"'(])|\n+", t):
        if m.start() - a >= 40:
            out.append((a, t[a:m.start()])); a = m.end()
    if t[a:].strip():
        out.append((a, t[a:]))
    return out


def words(s):
    return re.findall(r"[a-z0-9]+", s.lower().replace("ſ", "s"))


class Store:
    def __init__(self, path=None):
        self.path = path or DB
        if not os.path.exists(self.path):
            raise FileNotFoundError(f"{self.path} not found: build it with python3 -m britannica_mcp.index, or set BRITANNICA_DB")
        self.con = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self._names = None

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args)]

    # ---------------------------------------------------------------- records
    def art(self, ref):
        ref = str(ref).strip()
        m = re.search(r"((?:EB\.\d+|ED11)/[^/\s]+/\d+)", ref)
        r = self.q("SELECT * FROM articles WHERE id=?", (m.group(1) if m else ref,))
        if not r:
            raise ValueError(f"No article {ref!r}. Use an id from topic_history or search, such as EB.15/193819045/400, or an article page address.")
        return r[0]

    def cite(self, a):
        p = f'p. {a["page_from"]}' if a["page_to"] in (None, a["page_from"]) else f'pp. {a["page_from"]}–{a["page_to"]}'
        return f'“{a["headword"]},” Encyclopædia Britannica, {LABEL[a["ed"]]}, vol. {a["vol"]}, {p}'

    def brief(self, a):
        d = {"id": a["id"], "headword": a["headword"], "edition": LABEL[a["ed"]], "vol": a["vol"], "page": a["page_from"],
             "type": "cross-reference" if a["xref"] else a["type"], "chars": a["chars"], "url": a["url"]}
        return d

    # ------------------------------------------------------------------ tools
    def info(self):
        rows = self.q("SELECT * FROM editions")
        return {"editions": rows, "articles": sum(r["articles"] for r in rows), "words": sum(r["words"] for r in rows),
                "topics": self.q("SELECT count(*) n FROM topics")[0]["n"], "missing": "9th (1875–89) and 10th (1902–3) editions; the 11th's index volume",
                "text_sources": {"1–8 and supplements": "National Library of Scotland scans, read by an OCR model (Chandra 2); not proofread",
                                 "11": "Wikisource volunteers via britannica11.org, CC BY-SA 4.0; about 96% proofread"},
                "site": WIKI + "/"}

    def find_topic(self, name, limit=10):
        k = norm_headword(name)
        if not k:
            raise ValueError("Give a headword, such as TANNING or New Brunswick")
        found = {}
        def add(rows, how):
            for r in rows:
                found.setdefault(r["key"], how)
        add(self.q("SELECT key FROM names WHERE name=?", (k,)), "exact")
        # filed under the first word: "NEW BRUNSWICK", "BURNS, ROBERT"
        headed = self._headed(name)
        for key in sorted(headed, key=lambda x: -len(headed[x])):
            found.setdefault(key, f"{len(headed[key])} articles headed “{name}”: pass this full name to topic_history")
        add(self.q("SELECT n.key FROM names n JOIN topics t USING(key) WHERE n.name>=? AND n.name<? ORDER BY t.n_editions DESC, t.peak DESC LIMIT ?", (k, k + "[", limit)), "begins with")
        if len(found) < limit and len(k) > 3:
            if self._names is None:
                self._names = [r["name"] for r in self.q("SELECT DISTINCT name FROM names")]
            near = get_close_matches(k, [n for n in self._names if n[0] == k[0] and abs(len(n) - len(k)) <= 2], 5, .8)
            for n in near:
                add(self.q("SELECT key FROM names WHERE name=?", (n,)), "similar spelling")
        out = []
        for key, how in list(found.items())[:limit]:
            t = self.q("SELECT * FROM topics WHERE key=?", (key,))
            if not t: continue
            t = t[0]
            eds = sorted({r["ed"] for r in self.q("SELECT DISTINCT ed FROM articles WHERE topic=? AND xref=0", (key,))}, key=ORDER.get)
            if key in headed:
                eds = sorted({self.art(i)["ed"] for i in headed[key]}, key=ORDER.get)
            out.append({"topic": key, "name": t["name"], "match": how, "editions_with_article": eds, "longest_chars": t["peak"],
                        "url": f"{WIKI}/l/{key[0]}/{key}.html"})
        return out

    def _headed(self, name):
        """(topic key, article ids) for a name of several words, such as New Brunswick or Robert Burns"""
        toks = {norm_headword(t) for t in re.split(r"[\s,.()-]+", name)} - {""}
        got = defaultdict(list)
        if len(toks) > 1:
            for r in self.q("SELECT id, topic, headword FROM articles WHERE topic IN (%s)" % ",".join("?" * len(toks)), sorted(toks)):
                if toks <= {norm_headword(t) for t in re.split(r"[\s,.()-]+", r["headword"])}:
                    got[r["topic"]].append(r["id"])
        return got

    def topic_history(self, topic, include_articles=60):
        k, only = norm_headword(topic), None
        t = self.q("SELECT * FROM topics WHERE key=?", (k,))
        if not t:
            h = self._headed(topic)
            if h:
                k = max(h, key=lambda x: len(h[x])); only = set(h[k])
                t = self.q("SELECT * FROM topics WHERE key=?", (k,))
        if not t:
            v = self.q("SELECT key FROM names WHERE name=?", (k,))
            if not v:
                raise ValueError(f"No topic {topic!r}. Close matches: {[x['topic'] for x in self.find_topic(topic, 6)]}")
            k = v[0]["key"]; t = self.q("SELECT * FROM topics WHERE key=?", (k,))
        t = t[0]
        arts = sorted(self.q("SELECT * FROM articles WHERE topic=?", (k,)), key=lambda a: (ORDER[a["ed"]], -a["chars"]))
        if only: arts = [a for a in arts if a["id"] in only]
        n_threads = len({a["thread"] for a in arts if not a["xref"]})
        rows = []
        for a in arts[:include_articles]:
            d = self.brief(a); d.pop("url")
            if n_threads > 1 and not a["xref"]: d["text_group"] = a["thread"]
            if a["verdict"]: d["vs_previous_edition"] = f'{a["verdict"]} (overlap {a["overlap"]:.2f})'
            if a["note"] and "uncertain" in a["note"]: d["caution"] = "link to the earlier editions is uncertain"
            rows.append(d)
        code = {e["code"]: e["label"] for e in EDITIONS}
        if only:
            return {"topic": k, "shown": f"only the articles headed “{topic}”; topic {k} also holds other names that begin this way",
                    "url": f"{WIKI}/l/{k[0]}/{k}.html", "articles": rows}
        out = {"topic": k, "name": t["name"], "url": f"{WIKI}/l/{k[0]}/{k}.html", "articles": rows,
               "events": [{"event": e["event"].lower().replace("_", " "), "edition": code.get(e["eb"], e["eb"]), **({"target": e["target"]} if e.get("target") else {})} for e in json.loads(t["events"])]}
        if len(arts) > include_articles: out["not_shown"] = len(arts) - include_articles
        if n_threads > 1: out["note"] = ("text_group joins articles that share wording. Two groups may be different subjects with the same name, "
                                          "or one subject written afresh: read the opening lines to tell which.")
        if json.loads(t["variants"]): out["also_printed_as"] = json.loads(t["variants"])
        if t["pointer"]:
            p = json.loads(t["pointer"])
            out["in_11th_edition"] = {"filed_under" if p["kind"] == "own" else "covered_inside": p["to"]}
        return out

    @staticmethod
    def _clean(query):
        """the query as plain words, for input that is not valid search syntax"""
        ws = [re.sub(r"['’]s$", "", w) for w in re.findall(r"\w+(?:['’]\w+)*", query, re.U)]
        kept = [w for w in ws if w.lower() not in STOP] or ws
        return " ".join('"' + re.sub(r"['’]", " ", w) + '"' for w in kept)

    def _where(self, editions, year_from, year_to, topic=None, volume=None):
        w, args = [], []
        if editions:
            es = [ed_code(e) for e in (editions if isinstance(editions, (list, tuple)) else re.split(r"[,\s]+", str(editions).strip()))]
            w.append("a.ed IN (%s)" % ",".join("?" * len(es))); args += es
        if year_from: w.append("a.year>=?"); args.append(year_from)
        if year_to: w.append("a.year<=?"); args.append(year_to)
        if topic:
            k = norm_headword(topic)
            if not self.q("SELECT 1 FROM topics WHERE key=?", (k,)):
                h = self._headed(topic)
                if not h: raise ValueError(f"No topic {topic!r}: use find_topic first")
                ids = [i for v in h.values() for i in v]
                w.append("a.id IN (%s)" % ",".join("?" * len(ids))); args += ids
            else: w.append("a.topic=?"); args.append(k)
        if volume: w.append("a.vol=?"); args.append(volume)
        return "".join(" AND " + x for x in w), args

    def search(self, query, editions=None, year_from=None, year_to=None, topic=None, limit=10, offset=0):
        limit = max(1, min(int(limit), 50))
        w, args = self._where(editions, year_from, year_to, topic)
        sql = ("SELECT p.start, a.*, bm25(fts,1.0,2.0) score, snippet(fts,0,'**','**',' … ',48) snip FROM fts "
               "JOIN passages p ON p.pid=fts.rowid JOIN articles a ON a.n=p.art WHERE fts MATCH ?" + w + " ORDER BY score LIMIT 1500")
        note = None
        try:
            rows = self.q(sql, [query] + args)
        except sqlite3.OperationalError:
            query = self._clean(query)
            if not query: raise ValueError("Empty search")
            note = f"Read as plain words: {query}"
            rows = self.q(sql, [query] + args)
        if not rows and " " in query and not re.search(r'\b(AND|OR|NOT|NEAR)\b', query) and query.count('"') != 2:
            alt = re.sub(r'" "', '" OR "', self._clean(query))
            rows = self.q(sql, [alt] + args)
            note = "No passage has every word; showing passages with any of them."
        groups = {}
        for r in rows:
            g = groups.setdefault(r["id"], {**self.brief(r), "citation": self.cite(r), "passages": [], "matching_passages": 0})
            g["matching_passages"] += 1
            if len(g["passages"]) < 2: g["passages"].append({"at": r["start"], "text": " ".join(r["snip"].split())})
        res = list(groups.values())
        out = {"articles_found": len(res), "results": res[offset:offset + limit]}
        if len(rows) == 1500: out["articles_found"] = f"{len(res)} or more (best 1,500 passages looked at; use count_over_time for totals)"
        if offset + limit < len(res): out["next_offset"] = offset + limit
        if note: out["note"] = note
        return out

    def count(self, query, editions=None, topic=None):
        w, args = self._where(editions, None, None, topic)
        def run(q):
            return self.q("WITH h AS MATERIALIZED (SELECT rowid pid, length(highlight(fts,0,char(1),''))-length(text) k FROM fts WHERE fts MATCH ?) "
                          "SELECT a.ed, count(DISTINCT a.n) articles, sum(h.k) hits FROM h JOIN passages p USING(pid) "
                          "JOIN articles a ON a.n=p.art WHERE 1" + w + " GROUP BY a.ed", [q] + args)
        try: rows = run("{text} : (" + query + ")")
        except sqlite3.OperationalError:
            query = self._clean(query)
            if not query: raise ValueError("Empty query")
            rows = run("{text} : (" + query + ")")
        got = {r["ed"]: r for r in rows}
        want = [ed_code(e) for e in (editions if isinstance(editions, (list, tuple)) else re.split(r"[,\s]+", str(editions)))] if editions else list(LABEL)
        out = []
        for e in self.q("SELECT * FROM editions"):
            if e["ed"] not in want: continue
            r = got.get(e["ed"], {"articles": 0, "hits": 0})
            out.append({"edition": e["label"], "occurrences": r["hits"], "per_million_words": round(r["hits"] / e["words"] * 1e6, 2),
                        "articles": r["articles"], "share_of_articles_pct": round(100 * r["articles"] / e["articles"], 3)})
        return {"query": query, "counts": out, "caution": "The 4th, 5th and 6th editions largely reprint one another, so their counts are not independent evidence. "
                "Rates use the whole edition's words" + (", not the topic's." if topic else ".")}

    def text(self, a):
        return "".join(r["text"] for r in self.q("SELECT text FROM passages WHERE art=? ORDER BY start", (a["n"],)))

    def read(self, article, start=0, max_chars=8000, find=None):
        a = self.art(article)
        t = self.text(a)
        max_chars = max(500, min(int(max_chars), 40000))
        out = {**self.brief(a), "citation": self.cite(a), "scan": a["scan"], "topic": a["topic"]}
        if a["contributors"]: out["written_by"] = a["contributors"]
        if find:
            pat = r"\W+".join(map(re.escape, re.findall(r"\w+", find)))
            hits = [m.start() for m in re.finditer(pat, t, re.I)] if pat else []
            out["found"] = {"phrase": find, "times": len(hits), "at": hits[:40]}
            if not hits: return out
            nxt = [h for h in hits if h >= start] or hits
            start = max(0, nxt[0] - min(600, max_chars // 3))
        start = max(0, min(int(start), max(0, len(t) - 1)))
        end = min(len(t), start + max_chars)
        if end < len(t):
            c = max(t.rfind("\n", start, end), t.rfind(". ", start, end))
            if c > start + max_chars // 2: end = c + 1
        out.update(start=start, end=end, text=t[start:end])
        if end < len(t): out["next_start"] = end
        return out

    def compare(self, older, newer, examples=8):
        a, b = self.art(older), self.art(newer)
        A, B = sentences(self.text(a)), sentences(self.text(b))
        wa, wb = [words(s) for _, s in A], [words(s) for _, s in B]
        exact = defaultdict(list)
        for i, w in enumerate(wa): exact[" ".join(w)].append(i)
        gram = defaultdict(set)
        for i, w in enumerate(wa):
            for j in range(len(w) - 2): gram[tuple(w[j:j + 3])].add(i)
        usedA, same, changed, new = set(), 0, [], []
        size = lambda S: sum(len(s) for _, s in S) or 1
        for j, w in enumerate(wb):
            k = " ".join(w)
            if exact.get(k):
                usedA.add(exact[k][0]); same += len(B[j][1]); continue
            c = Counter()
            gs = {tuple(w[x:x + 3]) for x in range(len(w) - 2)}
            for g in gs:
                if len(gram.get(g, ())) < 200: c.update(gram.get(g, ()))
            best = c.most_common(1)
            if best and best[0][1] >= max(2, .35 * len(gs)):
                i = best[0][0]; usedA.add(i); changed.append((best[0][1] / len(gs), i, j))
            else: new.append(j)
        gone = [i for i in range(len(A)) if i not in usedA]
        cut = lambda s: s if len(s) <= 500 else s[:500] + " …"
        big = lambda idx, S: [{"at": S[i][0], "text": cut(S[i][1])} for i in sorted(sorted(idx, key=lambda i: -len(S[i][1]))[:examples])]
        pct = lambda n, S: round(100 * n / size(S), 1)
        return {"older": {**self.brief(a), "citation": self.cite(a)}, "newer": {**self.brief(b), "citation": self.cite(b)},
                "newer_text_pct": {"word_for_word_from_older": pct(same, B), "altered_from_older": pct(sum(len(B[j][1]) for *_, j in changed), B),
                                   "not_in_older": pct(sum(len(B[j][1]) for j in new), B)},
                "older_text_dropped_pct": pct(sum(len(A[i][1]) for i in gone), A),
                "added": big(new, B), "dropped": big(gone, A),
                "altered": [{"older_at": A[i][0], "older": cut(A[i][1]), "newer_at": B[j][0], "newer": cut(B[j][1])} for _, i, j in sorted(changed)[:examples]],
                "note": "Compared sentence by sentence, ignoring punctuation and capitals. OCR slips can make an unchanged sentence look altered. Examples are the longest (added, dropped) and most changed (altered)."}

    def browse(self, edition, volume, start_at=None, limit=40, min_chars=0):
        e = ed_code(edition); limit = max(1, min(int(limit), 200))
        rows = self.q("SELECT * FROM articles WHERE ed=? AND vol=? AND chars>=? ORDER BY seq", (e, volume, min_chars))
        if not rows:
            raise ValueError(f"No volume {volume} in {LABEL[e]}. Volumes: {[r['vol'] for r in self.q('SELECT DISTINCT vol FROM articles WHERE ed=? ORDER BY vol', (e,))]}")
        i = 0
        if start_at:
            k = norm_headword(start_at)
            i = next((j for j, r in enumerate(rows) if norm_headword(r["headword"]) == k), None)
            if i is None: i = next((j for j, r in enumerate(rows) if norm_headword(r["headword"]) >= k), len(rows) - 1)
            i = max(0, i - 3)
        return {"edition": LABEL[e], "volume": volume, "articles_in_volume": len(rows),
                "articles": [{k: v for k, v in self.brief(r).items() if k not in ("edition", "vol", "url")} for r in rows[i:i + limit]]}
