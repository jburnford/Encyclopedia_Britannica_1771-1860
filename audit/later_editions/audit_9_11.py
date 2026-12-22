"""READ-ONLY: (1) audit 9th & 11th segmentation; (2) classify 9th heads absent from editions 1-8."""
import json,re,glob,zipfile,collections,unicodedata,random,sys,bisect,difflib
D=sys.argv[1]; random.seed(7)
def fold(s): return unicodedata.normalize("NFKD",(s or "").replace("Æ","AE").replace("Œ","OE").replace("æ","ae").replace("œ","oe"))
def norm(s): return re.sub(r"[^A-Z]","",fold(s).upper().replace("J","I").replace("V","U"))
def alpha(s): return re.sub(r"[^A-Z]","",fold(s).upper())
def first(s):
    m=re.match(r"\W*([^\W\d_][^\W\d_'’\-]*(?:['’\-][^\W\d_]+)*)",s); return m[1] if m else ""
E9=[];z=zipfile.ZipFile(D+"/eb9/t.zip")
for n in z.namelist():
    if n.endswith(".txt"):
        t=z.read(n).decode("utf8","replace"); m=re.search(r"\[9:(\d+):(\w+)\]",t); b=t.split("=+")[-1].strip()
        E9.append(dict(id=n.split("/")[-1],vol=int(m[1]) if m else 0,page=m[2] if m else "",title=first(b),text=b))
E9.sort(key=lambda r:r["id"].split("kp-")[-1])
E11=[]
for l in open(D+"/b11/articles.jsonl"):
    r=json.loads(l)
    if r["type"]=="article" and r["volume"]<29: E11.append(dict(id=r["id"],vol=r["volume"],page=str(r["page_start"]),title=first(r["title"]),full=r["title"],text=r["markdown"]))
E11.sort(key=lambda r:(r["vol"],int(r["page"]),alpha(r["full"])))  # order within a page is not recorded
CAPS=re.compile(r"(?:(?<=[.;:)\]])\s+|\n\s*|\*\*)([A-ZÀ-ÞŒ][A-ZÀ-ÞŒ'’\-]{3,})(?=\**\s*(?:,|\(|\.\s))")
def lis(K):
    tails=[];idx=[];par=[-1]*len(K)
    for i,k in enumerate(K):
        p=bisect.bisect_right(tails,k)
        if p==len(tails): tails.append(k);idx.append(i)
        else: tails[p]=k;idx[p]=i
        par[i]=idx[p-1] if p else -1
    s=set();i=idx[-1]
    while i>=0: s.add(i);i=par[i]
    return s
S9={norm(r["title"]) for r in E9};S11={norm(r["title"]) for r in E11}
def audit(name,E,other):
    print(f"\n===== {name}: {len(E)} articles; no caps head: {sum(not r['title'].isupper() for r in E)}; <40 chars: {sum(len(r['text'])<40 for r in E)}")
    bad=[]
    for v in sorted({r['vol'] for r in E}):
        R=[r for r in E if r["vol"]==v]; ok=lis([alpha(r["title"]) for r in R]); bad+=[(R[i-1]["title"] if i else "",R[i],R[i+1]["title"] if i+1<len(R) else "") for i in range(len(R)) if i not in ok]
    print("out of alphabetical order:",len(bad),"| of these not all-caps:",sum(not r["title"].isupper() for _,r,_ in bad))
    for a,r,c in random.sample(bad,min(22,len(bad))): print("  order",r["vol"],r["page"],f"{a} | {r['title']} | {c} ::",r["text"][:90].replace("\n"," "))
    own={norm(r["title"]) for r in E}; w=[]
    for i,r in enumerate(E):
        h=norm(r["title"]);nx=next((norm(x["title"]) for x in E[i+1:i+8] if norm(x["title"])>h),None)
        if not h or not nx or nx[0]>chr(ord(h[0])+1): continue
        for m in CAPS.finditer(r["text"],60):
            k=norm(m[1])
            if h<k<nx: w.append((r,m[1],nx,k in own,k in other,r["text"][max(0,m.start(1)-50):m.start(1)+100].replace("\n"," ")))
    print("caps head inside body, in alphabetical slot:",len(w),"| confirmed by other edition & absent here:",sum(o and not s for _,_,_,s,o,_ in w))
    for r,k,nx,s,o,t in random.sample(w,min(18,len(w))): print("  weld",r["vol"],r["page"],r["title"],">>",k,"next",nx,"own" if s else "","other" if o else "","::",t)
    return bad,w
audit("Temple 9th",E9,S11);audit("britannica11",E11,S9)
c=collections.Counter()
for v in range(1,25):
    P=sorted({int(r["page"]) for r in E9 if r["vol"]==v and r["page"].isdigit()})
    c[v]=(P[0],P[-1],sum(r["vol"]==v for r in E9)) if P else None
print("\n9th vols (first page,last page,n):",dict(c))
# reverse search
R16=[];have=set();byed=collections.defaultdict(list)
for f in sorted(glob.glob("article_data/EB.*.jsonl")):
    e=f.split("/")[-1].split("_")[0]
    for i,l in enumerate(open(f)):
        r=json.loads(l)
        for w in [r.get("base_headword") or ""]+re.findall(r"[A-ZÀ-Þa-z'\-]{3,}",r.get("headword") or ""): have.add(norm(w))
        if e in("EB.15","EB.16"): byed[e].append((norm(r.get("base_headword")),r.get("headword"),r["body_text"],f.split("/")[-1],i))
miss={}
for r in E9:
    k=norm(r["title"])
    if len(k)>3 and r["title"].isupper() and k not in have: miss.setdefault(k,r)
print("\n===== 9th heads:",len(S9),"absent as a headword from ALL editions 1-8:",len(miss))
heads=sorted(have); res=collections.defaultdict(list)
for k,r in miss.items():
    near=difflib.get_close_matches(k,heads[max(0,bisect.bisect(heads,k)-12):bisect.bisect(heads,k)+12],1,.86)
    pat=re.compile(r"(?:^|[.;:)\]]\s*|\n\s*)("+re.escape(r["title"])+r")(?=\s*(?:,|\())",re.I); hit=None
    for e in("EB.16","EB.15"):
        L=byed[e]
        for j,(h,hw,b,f,i) in enumerate(L):
            if h[:2]!=k[:2] or h>k: continue
            nx=next((x[0] for x in L[j+1:j+12] if x[0]>h),None)
            if nx and h<k<nx:
                m=pat.search(b,30)
                if m: hit=(e,hw,nx,b[max(0,m.start(1)-60):m.start(1)+110].replace("\n"," "));break
        if hit:break
    res["missed by parser" if hit else "spelling variant?" if near else "not found (likely new topic)"].append((r["title"],hit or near or r["text"][:90]))
for k,v in res.items():
    print("\n--",k,len(v)); [print("  ",x) for x in random.sample(v,min(18,len(v)))]
json.dump(res,open(D+"/ninth_absent.json","w"),indent=1,ensure_ascii=False)
