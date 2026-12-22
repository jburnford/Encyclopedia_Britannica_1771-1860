"""Front page of the Britannica site: the editions drawn as a tube map.

Every dot is a real volume (tube_map.json, written by tube_data.py). Each coloured line
is one topic, stopping at the volume that printed it in each edition.
build_wiki.py calls render(); run this file to restyle an index.html already built:
  front_page.py OLD_INDEX.html NEW_INDEX.html [tube_map.json]
"""
import json, re, sys
from html import escape as esc

WIKI = "https://jimclifford.ca/britannica-wiki"
SITE = {**{e: 1 for e in ("EB.1", "EB.4", "EB.5", "EB.7")}, "EB.10": 2, "EB.11": 2, "EB.9": 3,
        "EB.12": 3, "EB.15": 4, "EB.16": 4, "ED11": 5}
# code, name, years, year used for spacing, volumes drawn beyond those on the site
EDS = [("EB.1", "1st", "1771", 1771), ("EB.4", "2nd", "1778–83", 1783), ("EB.5", "3rd", "1797", 1797),
       ("EB.9", "4th", "1810", 1810), ("EB.10", "5th", "1815", 1815), ("EB.11", "6th", "1823", 1823),
       ("EB.15", "7th", "1842", 1842), ("EB.16", "8th", "1853–60", 1860), ("ED9", "9th", "1875–89", 1889),
       ("ED11", "11th", "1910–11", 1911)]
SUPPS = [("EB.7", "Supplement", "1801", "EB.5"), ("EB.12", "Supplement", "1824", "EB.11")]
LINES = [("AGRICULTURE", "ghost"), ("CHEMISTRY", "covid"), ("ELECTRICITY", "settler"),
         ("MEDICINE", "london"), ("SCOTLAND", "dh")]
# 9th ed.: not on the site yet. Volumes from the headwords of Temple University's transcription.
NINTH = {"AGRICULTURE": 1, "CHEMISTRY": 5, "ELECTRICITY": 8, "MEDICINE": 15, "SCOTLAND": 21}
NINTH_VOLS = 24
P, BASE, W, H = 16, 812, 1440, 928   # dot pitch, foot of the stacks, picture size

CSS = """
:root{--london:#A8462A;--ghost:#2F8F4A;--settler:#C99700;--dh:#1F5F96;--covid:#7B4FC4;--london-t:#A8462A;--ghost-t:#22753A;--settler-t:#7D6000;--dh-t:#1F5F96;--covid-t:#7B4FC4;--neutral:#8C8880;--on:#fff}
html.dark{--london:#DC7559;--ghost:#6DBF7B;--settler:#E0B93A;--dh:#6699D3;--covid:#B195F0;--london-t:#DC7559;--ghost-t:#6DBF7B;--settler-t:#E0B93A;--dh-t:#6699D3;--covid-t:#B195F0;--neutral:#77746D;--on:#1C1B19}
body.front{overflow-x:clip}
.front header.bar{border:0;background:none;position:relative;z-index:3;max-width:1440px;margin:0 auto;padding:1.2rem clamp(1rem,5vw,4.4rem) .6rem}
.front header.bar .brand{visibility:hidden}
.opening{position:relative;max-width:1600px;margin:-4.4rem auto 0}
.scene{position:relative}
.scene svg{display:block;width:100%;height:auto;font-family:var(--sans)}
.say{position:absolute;z-index:2;left:clamp(1rem,5vw,4.4rem);top:4.9rem;width:min(56%,50rem);pointer-events:none}
.say>*{pointer-events:auto}
.say .label{margin:0;font-size:.85rem;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--muted)}
.az a::before,.stopl a::before{box-sizing:border-box}
.say h1{font-size:clamp(2.9rem,5.9vw,5.6rem);line-height:1;letter-spacing:-.02em;margin:.4rem 0 .8rem;color:var(--title);font-weight:700}
.say .sub{font-size:clamp(1.1rem,1.75vw,1.55rem);line-height:1.3;margin:0 0 1rem}
.say #hwq{max-width:27rem;height:2.9rem;border-width:3px;border-color:var(--accent);border-radius:28px;padding:.5rem 1.3rem}
.say #hwr{max-width:27rem;position:absolute;z-index:5;background:var(--paper);border-radius:4px;box-shadow:0 10px 28px rgba(0,0,0,.18);padding:0 1.1rem;margin-top:.4rem;width:100%;font-size:.95rem}
.ln{fill:none;stroke-width:7;stroke-linejoin:round;stroke-linecap:round;transition:opacity .2s}
.case{fill:none;stroke:var(--paper);stroke-width:14;stroke-linejoin:round;stroke-linecap:round}
.ln.soon{stroke-dasharray:1 12}
.spine{fill:none;stroke:var(--rule);stroke-width:5;stroke-linecap:round;stroke-linejoin:round}
.v circle{fill:var(--neutral);stroke:var(--paper);stroke-width:2}
.v.on circle,.v.on rect.s{fill:var(--station);stroke:var(--ring);stroke-width:3}
.v .hit{fill:transparent}
.v:hover circle,.v:hover rect.s,.v:focus-visible circle,.v:focus-visible rect.s,.v.sel circle,.v.sel rect.s{fill:var(--ring)}
.v:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
.soonv circle{fill:var(--paper);stroke:var(--neutral);stroke-width:1.5}
.soonv.on circle{stroke:var(--ring);stroke-width:3;stroke-dasharray:3 3}
.en{font-size:25px;font-weight:700;fill:var(--title)}
.ey{font-size:16px;fill:var(--muted)}
.lab-bg{fill:var(--paper)}
.lname{font-size:18px;font-weight:700;letter-spacing:.06em}
.lnk:hover{text-decoration:none}.lnk:hover text{text-decoration:underline}
.map.focus .ln-g:not(.hot){opacity:.16}.map .ln-g{transition:opacity .2s}
.pop{position:absolute;z-index:6;width:330px;max-width:calc(100vw - 2rem);padding:.9rem 2.4rem .9rem 1.1rem;background:var(--paper);border:1px solid var(--rule);border-left:5px solid var(--accent);border-radius:4px;box-shadow:0 10px 28px rgba(0,0,0,.18);font-size:.9rem}
.pop[hidden]{display:none}.pop b{display:block;font-size:1.1rem;line-height:1.25}.pop p{margin:.35rem 0 0}
.pop .x{position:absolute;top:6px;right:6px;width:32px;height:32px;border:0;background:none;color:var(--muted);font:700 1.2rem/1 var(--sans);cursor:pointer}
.pop i{display:inline-block;width:20px;height:6px;border-radius:3px;margin-right:.5rem;vertical-align:3px}
.mapnote{max-width:66rem;margin:0 auto;padding:.6rem 1.6rem 0;font-size:.9rem;color:var(--muted)}
.mapnote p{margin:0 0 .5rem;max-width:80ch}
.key{display:flex;flex-wrap:wrap;gap:.3rem 1.6rem}.key svg{vertical-align:-5px;margin-right:.35rem}
.front .wrap{padding-top:3.5rem}
.front main h2.sec{font-size:clamp(1.7rem,3.4vw,2.3rem);letter-spacing:-.01em;margin:4rem 0 1.1rem}
.front main h2.sec:first-child{margin-top:0}
.az{display:grid;grid-template-columns:repeat(26,1fr);list-style:none;margin:0;padding:0}
.az li{position:relative;text-align:center}
.az li::before{content:"";position:absolute;left:0;right:0;top:9px;height:6px;background:var(--line)}
.az li:first-child::before{left:50%}.az li:last-child::before{right:50%}
.az a{display:block;font-weight:700;color:var(--title);padding-bottom:.3rem}
.az a::before{content:"";display:block;position:relative;width:24px;height:24px;margin:0 auto 6px;border-radius:50%;background:var(--station);border:3px solid var(--ring)}
.az a:hover,.stopl a:hover{text-decoration:none;color:var(--accent)}
.az a:hover::before,.stopl a:hover::before{background:var(--ring)}
.stopl{list-style:none;margin:0;padding:0;position:relative;display:grid;gap:1.3rem}
.stopl::before{content:"";position:absolute;left:10px;top:14px;bottom:2.6rem;width:6px;border-radius:3px;background:var(--lc,var(--line))}
.stopl a{display:block;position:relative;padding-left:3rem;font-weight:700;font-size:1.15rem;color:var(--title)}
.stopl a::before{content:"";position:absolute;left:0;top:3px;width:26px;height:26px;border-radius:50%;background:var(--station);border:4px solid var(--ring)}
.stopl span{display:block;padding-left:3rem;font-size:.95rem}
.two{display:grid;grid-template-columns:1fr 1fr;gap:2rem 4rem}.two h2.sec{margin-top:4rem!important}
@media(max-width:1180px){.opening{margin-top:0}.say{position:relative;left:auto;top:auto;width:auto;padding:0 clamp(1rem,5vw,4.4rem) 0}.front header.bar{padding-bottom:1rem}
.scroll{overflow-x:auto}.scene svg{width:1180px;margin-top:-13.5rem}.say{z-index:3}}
@media(max-width:40rem){.front header.bar .brand{display:none}.az{grid-template-columns:repeat(9,1fr);row-gap:.9rem}.two{grid-template-columns:minmax(0,1fr);gap:1.6rem}.az li:nth-child(9n+1)::before{left:50%}.az li:nth-child(9n)::before{right:50%}}
"""

JS = r"""
(function(){const map=document.querySelector('.map'),pop=document.getElementById('pop'),scene=document.querySelector('.scene');let cur=null;
const el=(t,x,p)=>{const e=document.createElement(t);if(x)e.textContent=x;p.append(e);return e};
function close(f){if(!cur)return;const c=cur;c.classList.remove('sel');cur=null;pop.hidden=true;if(f)c.focus()}
function open(v){close();cur=v;v.classList.add('sel');pop.textContent='';const d=v.dataset;
 el('b',d.t,pop);el('p',d.r,pop);
 for(const s of (d.l||'').split(';').filter(Boolean)){const [n,c,u]=s.split('|');const p=el('p','',pop);el('i','',p).style.background='var(--'+c+')';if(u){const a=el('a',n,p);a.href=u}else p.append(n)}
 if(!v.classList.contains('soonv')){const p=el('p','',pop);const a=el('a',d.f?'Start reading at '+d.f:'Open this volume',p);a.href=v.getAttribute('href')}
 const x=el('button','×',pop);x.className='x';x.type='button';x.setAttribute('aria-label','Close');x.onclick=()=>close(true);
 pop.hidden=false;const s=scene.getBoundingClientRect(),r=v.getBoundingClientRect(),w=pop.offsetWidth,h=pop.offsetHeight;
 let L=r.right-s.left+12;const sc=scene.parentNode.getBoundingClientRect(),lo=sc.left-s.left+8,hi=sc.right-s.left-w-8;let T=r.top-s.top-h/2;
 if(L>hi)L=r.left-s.left-w-12;if(L<lo){L=Math.max(lo,Math.min(hi,r.left-s.left-w/2));T=r.bottom-s.top+10}
 pop.style.left=L+'px';pop.style.top=Math.max(8,Math.min(T,s.height-h-8))+'px';
 const a=pop.querySelector('a');(a||x).focus({preventScroll:true})}
map.addEventListener('click',e=>{const v=e.target.closest('.v');if(!v||e.metaKey||e.ctrlKey)return;e.preventDefault();v===cur?close():open(v)});
document.addEventListener('click',e=>{if(cur&&!e.target.closest('.v')&&!pop.contains(e.target))close()});
document.addEventListener('keydown',e=>{if(e.key==='Escape')close(true)});
for(const g of map.querySelectorAll('.ln-g')){const k=g.dataset.k,on=()=>{map.classList.add('focus');g.classList.add('hot')},off=()=>{map.classList.remove('focus');g.classList.remove('hot')};
 g.addEventListener('mouseenter',on);g.addEventListener('mouseleave',off)}
})();
"""


def nice(s):
    s = re.split(r"[,(;]", s)[0].strip()
    return s if len(s) <= 26 else s[:24] + "…"


def art(eb, ref):
    f, i = ref.rsplit(":", 1)
    return f'https://jimclifford.ca/britannica-articles-{SITE[eb]}/a/{eb}/{f.rsplit("_", 1)[-1].split(".")[0]}/{i}.html'


def rng(v):
    """the alphabetical range printed on the volume, from the file name or its headwords"""
    if v.get("name"):
        return v["name"]
    return v.get("range") or ""


def tube(data):
    vols, lines = data["volumes"], data["lines"]
    stop = {n: {e: m["vol"] for e, m in lines[n].items()} for n, _ in LINES}
    for n in NINTH:
        stop[n]["ED9"] = NINTH[n]
    nv = {e: len(vols[e]) if e in vols else NINTH_VOLS for e, *_ in EDS}
    # height of every volume; a volume shared by two topics gets a longer station
    ys, top = {}, {}
    for e, *_ in EDS:
        y = BASE
        for v in range(nv[e], 0, -1):
            n = sum(stop[t].get(e) == v for t, _ in LINES)
            pad = 7 if n > 1 else 0
            y -= pad
            ys[e, v] = y
            y -= P + pad
        top[e] = ys[e, 1]
    # columns: spaced by date, but never closer than the steepest line needs
    xs, x = {}, 78
    for i, (e, _, _, yr) in enumerate(EDS):
        if i:
            pe, py = EDS[i - 1][0], EDS[i - 1][3]
            rise = max(abs(at(ys, stop, n, e) - at(ys, stop, n, pe)) for n, _ in LINES)
            x += max(66 + 3.1 * (yr - py), rise * .92 + 44)
        xs[e] = x
    k = (1226 - 78) / (x - 78)
    xs = {e: round(78 + (v - 78) * k, 1) for e, v in xs.items()}
    o = []
    # stacks and supplements
    for e, *_ in EDS:
        o.append(f'<path class="spine" d="M{xs[e]},{BASE} V{top[e]}"/>')
    sup = []
    for e, name, yr, parent in SUPPS:
        sx, sy = xs[parent] + 44, BASE + 40
        n = len(vols[e])
        o.append(f'<path class="spine" d="M{xs[parent]},{BASE} V{BASE + 8} L{xs[parent] + 32},{sy} H{sx + (n - 1) * P}"/>')
        for i in range(n):
            sup.append((e, i + 1, sx + i * P, sy))
        o.append(f'<text class="ey" x="{sx - 8}" y="{sy + 28}">{name}, {yr}</text>')
    # lines
    for n, col in reversed(LINES):
        runs, soon, prev = [], [], None
        for e, *_ in EDS:
            p = (xs[e], at(ys, stop, n, e))
            if prev:
                (x1, y1), e1 = prev
                (soon if "ED9" in (e, e1) else runs).append(seg(x1, y1, *p))
            prev = (p, e)
        d1, d2 = " ".join(runs), " ".join(soon)
        ex, ey = prev[0]
        o.append(f'<g class="ln-g" data-k="{n}"><path class="case" d="{d1} {d2}"/>'
                 f'<path class="ln" style="stroke:var(--{col})" d="{d1}"/>'
                 f'<path class="ln soon" style="stroke:var(--{col})" d="{d2}"/>'
                 f'<path class="ln" style="stroke:var(--{col})" d="M{ex},{ey} H{ex + 26}"/>'
                 f'<a class="lnk" href="l/{n[0]}/{n}.html"><text class="lname" x="{ex + 40}" y="{ey + 6}" '
                 f'style="fill:var(--{col}-t)">{n}</text></a></g>')
    # stations
    full = {e: f"{a} edition" for e, a, *_ in EDS}
    full.update({"EB.7": "Supplement to the 3rd edition", "EB.12": "Supplement to the 4th–6th editions"})
    def station(e, v, cx, cy):
        here = [(n, c) for n, c in LINES if (stop[n].get(e) == v)]
        t = f"{full[e]}, volume {v}"
        if e == "ED9":
            r = "The 9th edition is being transcribed now and is not on the site yet."
            l = ";".join(f"{n}|{c}|" for n, c in here)
            shape = f'<circle cx="{cx}" cy="{cy}" r="{6 if here else 3.6}"/>'
            return (f'<a class="v soonv{" on" if here else ""}" href="about.html" data-t="{t}" data-r="{r}" data-l="{l}" '
                    f'aria-label="{t}. {r}"><rect class="hit" x="{cx - 14}" y="{cy - P / 2}" width="28" height="{P}"/>{shape}</a>')
        m = vols[e][str(v)]
        r = (rng(m) + " · " if rng(m) else "") + f'{m["n"]:,} entries'
        l = ";".join(f"{n}|{c}|{art(e, lines[n][e]['ref'])}" for n, c in here)
        w = m["first"][2]
        first = nice(w) if rng(m) and (" " in w or len(w) <= 13) else ""
        href = art(e, f'{m["first"][0]}:{m["first"][1]}')
        horiz = e in ("EB.7", "EB.12")
        if len(here) > 1 and not horiz:
            shape = f'<rect class="s" x="{cx - 6.5}" y="{cy - 12.5}" width="13" height="25" rx="6.5"/>'
        else:
            shape = f'<circle cx="{cx}" cy="{cy}" r="{6 if here else 4.2}"/>'
        hw, hh = (P / 2, 14) if horiz else (14, P / 2 + (6 if len(here) > 1 else 0))
        return (f'<a class="v{" on" if here else ""}" href="{href}" data-t="{esc(t)}" data-r="{esc(r)}" '
                f'data-l="{esc(l)}" data-f="{esc(first)}" aria-label="{esc(t + ". " + r)}">'
                f'<rect class="hit" x="{cx - hw}" y="{cy - hh}" width="{2 * hw}" height="{2 * hh}"/>{shape}</a>')
    for e, *_ in EDS:
        for v in range(1, nv[e] + 1):
            o.append(station(e, v, xs[e], ys[e, v]))
    o += [station(*s) for s in sup]
    for e, name, years, _ in EDS:
        y = top[e] - 46
        link = f"ix/new-{e}.html" if e not in ("EB.1", "ED9") else None
        # ground behind the label so a line never runs through it
        t = (f'<rect class="lab-bg" x="{xs[e] - 36}" y="{y - 22}" width="72" height="46" rx="4"/>'
             f'<text class="en" x="{xs[e]}" y="{y}" text-anchor="middle">{name}</text>'
             f'<text class="ey" x="{xs[e]}" y="{y + 19}" text-anchor="middle">{years}</text>')
        o.append(f'<a class="lnk" href="{link}" aria-label="{name} edition, {years}: topics new in this edition">{t}</a>' if link else t)
    return (f'<svg class="map" viewBox="0 0 {W} {H}" role="group" aria-label="The editions of the Encyclopædia Britannica '
            'from 1771 to 1911 drawn as a transit map. Each dot is a volume. Five lines follow Agriculture, Chemistry, '
            'Electricity, Medicine and Scotland through the volumes that printed them.">' + "".join(o) + "</svg>")


def at(ys, stop, n, e):
    """height of topic n in edition e: side by side when two topics share a volume"""
    v = stop[n][e]
    same = [t for t, _ in LINES if stop[t][e] == v]
    return round(ys[e, v] + (same.index(n) - (len(same) - 1) / 2) * 10, 1)


def seg(x1, y1, x2, y2):
    dy, gap = abs(y2 - y1), x2 - x1
    run = min(dy, gap - 40)
    a = x1 + (gap - run) / 2
    return f"M{x1},{y1} H{a:.1f} L{a + run:.1f},{y2} H{x2}"


def render(data, n_topics, n_articles, specimen, find_js, search_js, letters):
    nvol = sum(len(v) for v in data["volumes"].values())
    ab = "".join(f'<li><a href="ix/az-{c}.html">{c}</a></li>' for c in letters)
    k = 'stroke="var(--ring)" stroke-width="3" fill="var(--station)"'
    views = [("map.html", "The encyclopædia’s world", "Places plotted at the coordinates the editions printed."),
             ("readings.html", "Class readings", "The Industrial Revolution, in the Britannica’s own words."),
             ("ix/fullrun.html", "The full run", "Topics present in every edition on the site.")]
    views2 = [("ix/changed.html", "Most rewritten", "Where an edition threw out the old text."),
              ("ix/dropped.html", "Dropped and merged", "Topics that lost their own article."),
              ("ix/treatises.html", "Treatises", "Texts long enough to be books.")]
    li = lambda vs: "".join(f'<li><a href="{u}">{t}</a><span>{d}</span></li>' for u, t, d in vs)
    hero = ('<div class="opening"><div class="say"><p class="label">1771 to 1911</p>'
            '<h1>Encyclopædia Britannica</h1>'
            f'<p class="sub">Follow {n_topics:,} topics through eleven editions and supplements.</p>'
            '<input id="hwq" type="search" aria-label="Find a topic" placeholder="Find a topic: Tanning, Quebec…" autocomplete="off">'
            f'<div id="hwr"></div></div><div class="scroll"><div class="scene">{tube(data)}'
            '<div class="pop" id="pop" role="dialog" aria-label="Volume details" hidden></div></div></div>'
            f'<div class="mapnote"><p><b>Each dot is a volume, {nvol} of them on the site so far.</b> Each line follows one topic to the volume '
            'that printed it, so a line climbs as the encyclopædia grows. Select any dot to open that volume. '
            'Gaps between editions are only roughly to scale.</p><p class="key">'
            f'<span><svg width="20" height="20"><circle cx="10" cy="10" r="6" {k}/></svg>the topic is in this volume</span>'
            f'<span><svg width="18" height="28"><rect x="2.5" y="1.5" width="13" height="25" rx="6.5" {k}/></svg>two topics, one volume</span>'
            '<span><svg width="40" height="20"><path d="M4,10 H36" stroke="var(--neutral)" stroke-width="7" stroke-dasharray="1 12" stroke-linecap="round"/></svg>9th edition, in preparation</span>'
            '</p></div></div>')
    body = (f'<h2 class="sec">Every topic has a history</h2>{specimen}'
            f'<h2 class="sec">Search the full text</h2><p class="meta">{n_articles // 1000 * 1000:,} articles. The first search takes a moment.</p><div id="search"></div>'
            f'<h2 class="sec">Browse the alphabet</h2><ol class="az">{ab}</ol>'
            f'<h2 class="sec">Ways in</h2><div class="two"><ul class="stopl">{li(views)}</ul>'
            f'<ul class="stopl" style="--lc:var(--london)">{li(views2)}</ul></div>'
            f'{find_js}<script>{JS}</script>{search_js}')
    return hero, body


def assemble(old, data):
    """swap the new front page into an index.html written by build_wiki.py"""
    spec = re.search(r'<div class="specimen">.*?</div></div></div>', old, re.S).group(0)
    find = re.search(r"<script>\s*let TOPICS=null.*?</script>", old, re.S).group(0).replace(
        "try the full-text search below", "try the full-text search further down")
    pf = old[old.index('<link href="pagefind/pagefind-ui.css"'):old.index("</main>")]
    topics, arts = re.search(r"· ([\d,]+) topics · ([\d,]+) articles", old).groups()
    letters = re.findall(r'href="ix/az-(.)\.html"', old)
    hero, body = render(data, int(topics.replace(",", "")), int(arts.replace(",", "")), spec, find, pf, letters)
    a, b = old.index('<div class="wrap"><main'), old.index("</main>")
    new = old[:a] + hero + '<div class="wrap"><main>' + body + old[b:]
    new = new.replace("<body>", '<body class="front">', 1).replace("</head>", f"<style>{CSS}</style></head>", 1)
    return new.replace("<small>1771–1860</small>", "<small>1771–1911</small>")


if __name__ == "__main__":
    old, new = sys.argv[1:3]
    data = json.load(open(sys.argv[3] if len(sys.argv) > 3 else "tube_map.json"))
    open(new, "w").write(assemble(open(old).read(), data))
