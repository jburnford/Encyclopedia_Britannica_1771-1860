"""READ-ONLY: find welded articles using 9th/11th headwords as authority."""
import json,re,glob,zipfile,collections,unicodedata,random,sys
D=sys.argv[1]
def norm(s):
    s=unicodedata.normalize("NFKD",(s or "").replace("Æ","AE").replace("Œ","OE").replace("æ","ae").replace("œ","oe"))
    return re.sub(r"[^A-Z]","",s.upper().replace("J","I").replace("V","U"))
A9=set();A11=set()
z=zipfile.ZipFile(D+"/eb9/t.zip")
for n in z.namelist():
    if n.endswith(".txt"):
        b=z.read(n).decode("utf8","replace").split("=+")[-1].strip()
        m=re.match(r"([A-ZÆŒÀ-Þ][A-ZÆŒÀ-Þ'’\-]{2,})",b)
        if m: A9.add(norm(m[1]))
for l in open(D+"/b11/articles.jsonl"):
    r=json.loads(l)
    if r["type"]=="article":
        m=re.match(r"([^\W\d_][\w'’\-]{2,})",r["title"]); 
        if m and m[1].isupper(): A11.add(norm(m[1]))
AU=A9|A11; print("authority heads 9th",len(A9),"11th",len(A11),"both",len(A9&A11))
files=sorted(glob.glob("article_data/EB.*.jsonl")); have=collections.defaultdict(set); recs={}
for f in files:
    e=f.split("/")[-1].split("_")[0]; recs[f]=[json.loads(l) for l in open(f)]
    for r in recs[f]:
        have[e].add(norm(r.get("base_headword"))); have[e].add(norm(r.get("headword"))); 
        for w in re.findall(r"[A-Z][A-Za-z'\-]{2,}",r.get("headword") or ""): have[e].add(norm(w))
nin=collections.Counter(h for s in have.values() for h in s)
CAPS=re.compile(r"(?:(?<=[.;:)\]”\"—])\s*|\n\s*)([A-ZÆŒ][A-ZÆŒ'’\-]{2,})(?=\s*(?:,|\(|\.\s|or\b|is\b|was\b|a\b|the\b|in\b))")
TITLE=re.compile(r"(?:(?<=[.)])\s+|\n\s*)([A-ZÆŒ][a-zæœ'’\-]{3,})(?=,\s|\s\()")
out=[]
for f in files:
    e=f.split("/")[-1].split("_")[0]; R=recs[f]; H=[norm(r.get("base_headword")) for r in R]
    for i,r in enumerate(R):
        b=r["body_text"]
        if len(b)<200: continue
        h=H[i]; nx=next((x for x in H[i+1:i+12] if x>h),None)
        if not h or not nx or nx[0]>chr(ord(h[0])+1): continue
        for kind,rx in(("caps",CAPS),("title",TITLE)):
            for m in rx.finditer(b,40):
                w=norm(m[1])
                if w in AU and w not in have[e] and h<w<nx and len(w)>3:
                    out.append(dict(ed=e,file=f.split("/")[-1],line=i,host=r["headword"],next=nx,head=m[1],kind=kind,off=m.start(1),tail=len(b)-m.start(1),others=nin[w],in9=w in A9,in11=w in A11,type=r["type"],split=b[max(0,m.start(1)-60):m.start(1)+130]))
seen=set();u=[]
for o in out:
    k=(o["file"],o["line"],norm(o["head"]))
    if k not in seen: seen.add(k);u.append(o)
json.dump(u,open(D+"/authority_candidates.json","w"),indent=1,ensure_ascii=False)
for k in("caps","title"):
    S=[o for o in u if o["kind"]==k]; print(k,len(S),"by ed",dict(collections.Counter(o["ed"] for o in S)),"| invisible to >=3 gate:",sum(o["others"]<3 for o in S),"| non-treatise",sum(o["type"]!="treatise" for o in S))
random.seed(4)
for k,n in(("caps",28),("title",22)):
    S=[o for o in u if o["kind"]==k]
    for o in random.sample(S,min(n,len(S))): print(f"[{k}] {o['ed']} {o['host']} >> {o['head']} (next {o['next']}, others {o['others']}, tail {o['tail']}, {o['type']}): …{' '.join(o['split'].split())}")
