"""Build the SQLite index behind the MCP server.

  python3 -m britannica_mcp.index --out corpus.sqlite --lineages lineages_11b.jsonl \
      --topic-pages review_build_2/l --review review_ed11.json article_data article_data_later_v2

Topic threads, change verdicts and match status are read from the built topic pages,
so the server reports exactly what the website shows.
"""
import argparse, glob, html, json, os, re, sqlite3, sys, time
from pathlib import Path
from .store import EDITIONS, norm_headword

SITE = {"EB.1": 1, "EB.4": 1, "EB.5": 1, "EB.7": 1, "EB.10": 2, "EB.11": 2, "EB.9": 3, "EB.12": 3,
        "EB.15": 4, "EB.16": 4, "ED11": 5}
SIZE = 1800


def passages(t):
    """(start, end) spans of about SIZE characters, cut at a paragraph or sentence end"""
    a, n = 0, len(t)
    while a < n:
        b = min(n, a + SIZE)
        if b < n:
            w = t[a + SIZE // 2:b + 400]
            cut = w.rfind("\n", 0, SIZE // 2 + 1)
            if cut < 0:
                m = None
                for m in re.finditer(r"[.;:?!]\s", w[:SIZE // 2 + 1]):
                    pass
                cut = m.end() - 1 if m else w.rfind(" ")
            b = a + SIZE // 2 + cut + 1 if cut >= 0 else b
        yield a, b
        a = b


def rows_of(page):
    """edition rows of a topic page: article id -> (thread, note, verdict, overlap)"""
    for tr in re.findall(r"<tr><td>.*?</tr>", page, re.S):
        td = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        m = re.search(r'/a/([^/]+/[^/]+/\d+)\.html', td[1])
        if not m or td[1].startswith("see "):
            continue
        c = re.search(r'class="tchip">(.*?)</span>', td[1])
        ch = c.group(1) if c else ""
        thread = (ord(ch) - 0x245F if len(ch) == 1 and 0x2460 <= ord(ch) <= 0x2473 else int(ch) if ch.isdigit() else 1)
        v = re.search(r">([a-z ]+) · J ([\d.]+)<", td[5])
        yield m.group(1), thread, html.unescape(re.sub("<[^>]+>", "", td[2])), v.group(1) if v else None, float(v.group(2)) if v else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    for o in ("out", "lineages", "topic-pages", "review"):
        ap.add_argument("--" + o, required=True)
    a = ap.parse_args()
    if os.path.exists(a.out):
        sys.exit(f"{a.out} exists; choose a new name")
    t0 = time.time()
    db = sqlite3.connect(a.out)
    db.executescript("""
    PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
    CREATE TABLE articles(id TEXT PRIMARY KEY, n INTEGER, ed TEXT, year INTEGER, vol INTEGER, page_from INTEGER, page_to INTEGER,
      headword TEXT, type TEXT, xref INTEGER, chars INTEGER, words INTEGER, topic TEXT, thread INTEGER, note TEXT, verdict TEXT,
      overlap REAL, url TEXT, scan TEXT, contributors TEXT, seq INTEGER);
    CREATE TABLE passages(pid INTEGER PRIMARY KEY, art INTEGER, start INTEGER, text TEXT, headword TEXT);
    CREATE TABLE topics(key TEXT PRIMARY KEY, name TEXT, n_editions INTEGER, peak INTEGER, events TEXT, variants TEXT, pointer TEXT);
    CREATE TABLE names(name TEXT, key TEXT, kind TEXT);
    CREATE TABLE editions(ed TEXT PRIMARY KEY, label TEXT, year INTEGER, volumes INTEGER, articles INTEGER, words INTEGER);
    CREATE VIRTUAL TABLE fts USING fts5(text, headword, content='passages', content_rowid='pid', tokenize="unicode61 remove_diacritics 2");
    """)
    code = {e["code"]: e for e in EDITIONS}
    topic_of, seen_topics = {}, 0
    pointers = json.load(open(a.review))["pointers"]
    for l in open(a.lineages):
        r = json.loads(l)
        k = r["key"]
        f = Path(a.topic_pages) / k[0] / f"{k}.html"
        info = {i: x for i, *x in rows_of(f.read_text())} if f.exists() else {}
        for m in r["members"]:
            fn, ln = m["ref"].rsplit(":", 1)
            i = f'{m["eb"]}/{fn.rsplit("_", 1)[-1].split(".")[0]}/{ln}'
            topic_of[i] = (k, *info.get(i, (1, m["type"], None, None)))
        p = pointers.get(k)
        pt = json.dumps({"kind": p["kind"], "to": [{"headword": t["headword"], "id": "ED11/" + t["ref"].split(":")[0].rsplit("_", 1)[-1].split(".")[0] + "/" + t["ref"].split(":")[1]} for t in p["to"]]}, ensure_ascii=False) if p else None
        db.execute("INSERT INTO topics VALUES(?,?,?,?,?,?,?)", (k, r["display"], len(r["editions_present"]), r["peak_chars"],
                   json.dumps(r["events"]), json.dumps(r.get("name_variants") or [], ensure_ascii=False), pt))
        db.execute("INSERT INTO names VALUES(?,?,?)", (k, k, "topic"))
        for v in r.get("name_variants") or []:
            if norm_headword(v): db.execute("INSERT INTO names VALUES(?,?,?)", (norm_headword(v), k, "variant"))
        seen_topics += 1
    print("topics", seen_topics, round(time.time() - t0), "s", flush=True)
    n = pid = 0
    for d in a.dirs:
        for f in sorted(glob.glob(d + "/*.jsonl")):
            eb = os.path.basename(f).split("_")[0]
            if eb not in code:
                print("skipped", f); continue
            e = code[eb]
            for i, l in enumerate(open(f)):
                r = json.loads(l)
                if r["type"] == "plate":
                    continue
                n += 1
                aid = f'{eb}/{r["identifier"]}/{i}'
                t = r["body_text"] or ""
                top = topic_of.get(aid) or (norm_headword(r.get("base_headword") or r["headword"]), 1, r["type"], None, None)
                scan = None
                if r.get("image_page_start") and r.get("identifier") and eb != "ED11":
                    scan = f'https://digital.nls.uk/encyclopaedia-britannica/archive/{r["identifier"]}#?c=0&m=0&s=0&cv={int(r["image_page_start"]) - 1}'
                elif r.get("source_links"):
                    scan = r["source_links"][0][1]
                db.execute("INSERT INTO articles VALUES(" + ",".join("?" * 21) + ")", (
                    aid, n, e["ed"], e["year"], r["volume_num"], r["printed_page_start"], r["printed_page_end"], r["headword"], r["type"],
                    int(bool(r["is_cross_reference"])), len(t), len(t.split()), *top, 
                    f"https://jimclifford.ca/britannica-articles-{SITE[eb]}/a/{aid}.html", scan,
                    ", ".join(dict.fromkeys(r.get("contributors") or [])) or None, n))
                for s, z in passages(t):
                    pid += 1
                    db.execute("INSERT INTO passages VALUES(?,?,?,?,?)", (pid, n, s, t[s:z], r["headword"]))
        print(d, n, "articles", pid, "passages", round(time.time() - t0), "s", flush=True)
    db.executescript("""
    CREATE INDEX a_n ON articles(n); CREATE INDEX a_topic ON articles(topic); CREATE INDEX a_ed ON articles(ed, vol, seq);
    CREATE INDEX p_art ON passages(art, start); CREATE INDEX nm ON names(name);
    INSERT INTO fts(fts) VALUES('rebuild'); INSERT INTO fts(fts) VALUES('optimize');
    """)
    for e in EDITIONS:
        v, c, w = db.execute("SELECT count(DISTINCT vol), count(*), sum(words) FROM articles WHERE ed=?", (e["ed"],)).fetchone()
        db.execute("INSERT INTO editions VALUES(?,?,?,?,?,?)", (e["ed"], e["label"], e["year"], v, c, w))
        print(e["ed"], e["label"], v, c, w)
    db.commit()
    print("no topic page row:", db.execute("SELECT count(*) FROM articles WHERE topic NOT IN (SELECT key FROM topics)").fetchone()[0],
          "| done", round(time.time() - t0), "s", os.path.getsize(a.out) // 2**20, "MB")


if __name__ == "__main__":
    main()
