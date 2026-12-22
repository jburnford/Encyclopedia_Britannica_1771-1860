"""The jimclifford.ca design for the Britannica site: stylesheet, script, header.

build_wiki.py uses these for a full build; apply_site_design.py uses them to
restyle pages that are already published, without rebuilding them.
"""

FONTS = ["AtkinsonHyperlegibleNext-Regular.woff", "AtkinsonHyperlegibleNext-Bold.woff", "OFL.txt"]

CSS = """@font-face{font-family:"Atkinson Next";src:url("fonts/AtkinsonHyperlegibleNext-Regular.woff") format("woff");font-weight:400;font-display:swap}
@font-face{font-family:"Atkinson Next";src:url("fonts/AtkinsonHyperlegibleNext-Bold.woff") format("woff");font-weight:700;font-display:swap}
/* the design language of jimclifford.ca: its palette, type, dark mode, and lines with stations */
:root{color-scheme:light;--paper:#FDFCF9;--raised:#F6F4EE;--title:#22272B;--ink:#404040;--muted:#5C6166;--rule:#D9D5CB;--accent:#1F5F96;
--line:#1F5F96;--station:#FDFCF9;--ring:#22272B;--mark:#F3E7C4;--field:#FFFFFF;
/* what an edition did to the text: fills (v-) and the darker shades for words (t-) */
--v-first:#5C6166;--v-reprint:#B5B0A5;--v-revised:#C99700;--v-subst:#C2683F;--v-rewritten:#8E2318;
--t-reprint:#5C6166;--t-revised:#7D6000;--t-subst:#A8462A;--t-rewritten:#8E2318;
--sans:"Atkinson Next","Atkinson Hyperlegible",Arial,sans-serif}
html.dark{color-scheme:dark;--paper:#1C1B19;--raised:#24231F;--title:#E8DFCB;--ink:#C4C3C0;--muted:#9A9790;--rule:#3A3935;--accent:#6699D3;
--line:#6699D3;--station:#1C1B19;--ring:#E8DFCB;--mark:#4A4230;--field:#24231F;
--v-first:#C4C3C0;--v-reprint:#6B6861;--v-revised:#E0B93A;--v-subst:#DC8A59;--v-rewritten:#E0566A;
--t-reprint:#9A9790;--t-revised:#E0B93A;--t-subst:#DC8A59;--t-rewritten:#F08A98}
*{box-sizing:border-box}
html,body{margin:0;background:var(--paper);color:var(--ink)}
body{font:18px/1.55 var(--sans)}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline;text-underline-offset:3px}
:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
b,strong{color:var(--title);font-weight:700}
/* header: a station on the line */
header.bar{padding:.8rem 1.6rem .7rem;display:flex;gap:.6rem 1.6rem;align-items:center;flex-wrap:wrap;font-size:.9rem;background:var(--paper);border-bottom:5px solid var(--line)}
.bar .brand{display:flex;align-items:center;gap:.7rem;font-size:1.15rem;line-height:1.3;font-weight:700;color:var(--title);margin-right:auto}
.bar .brand:hover{text-decoration:none}
.bar .brand i{width:19px;height:19px;flex:none;border-radius:50%;background:var(--station);border:3px solid var(--ring)}
.bar .brand small{display:block;font-size:.72rem;letter-spacing:.12em;color:var(--muted)}
.bar nav{display:flex;flex-wrap:wrap;gap:.2rem 1.2rem;align-items:center}
.bar nav a{color:var(--muted);font-weight:700}
.bar nav a:hover{color:var(--title);text-decoration:none}
.mode{font:700 .72rem var(--sans);letter-spacing:.1em;text-transform:uppercase;color:var(--muted);background:none;border:2px solid var(--rule);border-radius:20px;padding:.3rem .8rem;cursor:pointer}
.mode:hover{color:var(--title);border-color:var(--title)}
.wrap{max-width:66rem;margin:0 auto;padding:2rem 1.6rem 0}
/* front page */
header.site{margin-bottom:2rem}
.site-title{font-size:clamp(2.1rem,6vw,3.4rem);line-height:1.05;letter-spacing:-.015em;margin:0;font-weight:700;color:var(--title)}
.site-sub{font-size:1.1rem;color:var(--muted);margin:.6rem 0 0}
.eyebrow{font-size:.85rem;line-height:1.3;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin:2rem 0 .8rem}
main>.eyebrow:first-child{margin-top:0}
h1.headword{font-weight:700;font-size:clamp(1.7rem,4.5vw,2.4rem);line-height:1.12;letter-spacing:-.01em;color:var(--title);margin:.2rem 0 .6rem;overflow-wrap:anywhere}
h2,main h2{font-size:1.5rem;line-height:1.2;font-weight:700;color:var(--title);margin:2.4rem 0 .8rem}
h3{color:var(--title);font-weight:700}
.mono,.tchip,.num{font-variant-numeric:tabular-nums}
.tchip{color:var(--muted);font-size:.85em}
.meta{color:var(--muted);font-size:.88em}
/* the strip: one bar for each edition */
.strip{display:inline-flex;align-items:flex-end;gap:3px;height:44px}
.strip .c{width:26px;height:100%;position:relative;border:1px solid var(--rule);background:var(--raised)}
.strip .c i{position:absolute;left:0;right:0;bottom:0;display:block}
.strip .c[data-ed]:hover::after{content:attr(data-ed);position:absolute;left:50%;bottom:calc(100% + 5px);transform:translateX(-50%);font:700 .75rem/1.6 var(--sans);background:var(--ring);color:var(--paper);border-radius:3px;padding:0 .5em;white-space:nowrap;z-index:2}
.strip.small{height:20px}.strip.small .c{width:11px}
.v-none i{background:transparent}
.v-first i,.legend .l5 b{background:var(--v-first)}
.v-reprint i,.legend .l1 b{background:var(--v-reprint)}
.v-revised i,.legend .l2 b{background:var(--v-revised)}
.v-subst i,.legend .l3 b{background:var(--v-subst)}
.v-rewritten i,.legend .l4 b{background:var(--v-rewritten)}
.c.redir{border-style:dashed}
.striplabels{display:flex;gap:3px;margin-top:4px}
.striplabels span{width:26px;text-align:center;font-size:.68rem;line-height:1;color:var(--muted)}
.specimen{border-left:5px solid var(--line);border-radius:4px;background:var(--raised);padding:1.5rem 1.7rem 1.3rem;margin:0 0 2.5rem;display:flex;gap:1.5rem 2.5rem;flex-wrap:wrap;align-items:flex-end}
.specimen h2{font-size:1.4rem;margin:0 0 .8rem}
.specimen .note{flex:1 1 18rem;max-width:34rem;font-size:.9rem;color:var(--ink)}
.legend{display:flex;gap:.3rem 1.2rem;flex-wrap:wrap;margin-top:.9rem;font-size:.82rem;color:var(--muted)}
.legend b{display:inline-block;width:.8em;height:.8em;margin-right:.45em;vertical-align:-1px}
.legend .l0 b{background:var(--raised);border:1px solid var(--muted)}
/* search */
#hwq{width:100%;max-width:34rem;font:1rem var(--sans);padding:.55rem 1rem;border:2px solid var(--rule);border-radius:22px;background:var(--field);color:var(--title)}
#hwq::placeholder{color:var(--muted);opacity:1}
#hwq:focus{outline:none;border-color:var(--accent)}
#search{--pagefind-ui-primary:var(--accent);--pagefind-ui-text:var(--ink);--pagefind-ui-background:var(--field);--pagefind-ui-border:var(--rule);--pagefind-ui-tag:var(--raised);--pagefind-ui-font:var(--sans);--pagefind-ui-border-radius:22px;--pagefind-ui-scale:.9}
#search mark{background:var(--mark);color:inherit}
/* topic pages */
table.timeline{border-collapse:collapse;width:100%;margin-top:1rem;font-size:.92rem}
.timeline th{font-size:.76rem;line-height:1.4;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);text-align:left;border-bottom:2px solid var(--ring);padding:.4rem .7rem .4rem 0}
.timeline td{padding:.55rem .7rem .55rem 0;border-bottom:1px solid var(--rule);vertical-align:baseline}
.timeline .num,.num{text-align:right}
.verdict{font-size:.78rem;line-height:1;font-weight:700;padding:.2em .7em;border:2px solid;border-radius:20px;white-space:nowrap;display:inline-block}
.verdict.reprint{color:var(--t-reprint)}
.verdict.revised{color:var(--t-revised)}
.verdict.subst{color:var(--t-subst)}
.verdict.rewritten{color:var(--t-rewritten)}
.lineage-grid{display:grid;grid-template-columns:minmax(0,1fr) 12rem;gap:2.5rem}
.gloss{font-size:.85rem;color:var(--muted);border-left:5px solid var(--rule);border-radius:3px;padding-left:.9rem;margin-bottom:1.1rem}
.gloss .mono{font-size:.76rem;font-weight:700;color:var(--accent);display:block}
.ixrow{display:flex;align-items:center;gap:1.2rem;padding:.45rem 0;border-bottom:1px solid var(--rule)}
.ixrow .t{flex:1;min-width:0;overflow-wrap:anywhere}
.ixrow .n{font-size:.82rem;line-height:1.2;color:var(--muted);min-width:6.5rem;text-align:right;font-variant-numeric:tabular-nums}
/* article pages */
.folio{display:flex;justify-content:space-between;align-items:baseline;gap:1rem;border-bottom:1px solid var(--rule);padding:0 0 .7rem;font-size:.88rem;font-weight:700;margin-bottom:1.6rem}
.folio a{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:30%}
.folio .pg{color:var(--muted);font-weight:400;text-align:center}
.article-body{max-width:42rem;line-height:1.65}
.article-body p{margin:0 0 1rem}
.article-body img{max-width:100%;height:auto}
.article-body table{border-collapse:collapse;margin:1.2rem 0;font-size:.9em;display:block;overflow-x:auto;max-width:100%}
.article-body td,.article-body th{border:1px solid var(--rule);padding:.18rem .55rem;vertical-align:top}
.article-body math{font-size:1.05em}
.provenance{font-size:.85rem;color:var(--muted);margin:0 0 1.6rem}
/* class readings */
.reading{margin:2.8rem 0}
.reading h3{font-size:1.25rem;margin:0 0 .5rem}
.reading h3 .rnum{color:var(--muted);margin-right:.7rem}
.reading .hook,.reading .rq{max-width:44rem}
.reading .rq{font-size:.95rem}
.reading .rq b{color:var(--accent)}
figure.excerpt{margin:1.1rem 0;border-left:5px solid var(--line);border-radius:4px;background:var(--raised);padding:1rem 1.3rem;max-width:44rem}
figure.excerpt blockquote{margin:0;line-height:1.62}
figure.excerpt figcaption{margin-top:.65rem;font-size:.85rem;color:var(--muted)}
figure.excerpt .exnote{display:block;margin-bottom:.3rem}
.rlinks{font-size:.88rem}
.readings-toc{columns:2;column-gap:2.5rem;max-width:44rem;font-size:.95rem}
/* the map keeps its light tiles and white popups in dark mode */
.leaflet-container{font-family:var(--sans)!important;color-scheme:light}
.leaflet-container a{color:#1F5F96}
.leaflet-container b,.leaflet-container .marker-cluster{color:#22272B}
footer.site{margin-top:4rem;padding:1.4rem 0 2.5rem;border-top:1px solid var(--rule);font-size:.85rem;line-height:1.6;color:var(--muted)}
@media(max-width:52rem){.lineage-grid{grid-template-columns:minmax(0,1fr)}}
@media(max-width:40rem){.wrap{padding:1.4rem 1rem 0}header.bar{padding:.7rem 1rem}.readings-toc{columns:1}
.lineage-grid>div{overflow-x:auto}.specimen{padding:1.2rem 1rem}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{transition:none!important;animation:none!important}}
"""

# loaded in <head>, so a dark page never flashes light; same storage key as jimclifford.ca
JS = """(function(){
  const root=document.documentElement; let saved=null;
  try{saved=localStorage.getItem('tube-mode')}catch(e){}
  if(saved==='dark'||(!saved&&matchMedia('(prefers-color-scheme: dark)').matches)) root.classList.add('dark');
  addEventListener('DOMContentLoaded',()=>{
    const btn=document.getElementById('mode'); if(!btn) return;
    const sync=()=>{const d=root.classList.contains('dark'); btn.textContent=d?'Light mode':'Dark mode'; btn.setAttribute('aria-pressed',d)};
    btn.onclick=()=>{const d=root.classList.toggle('dark'); try{localStorage.setItem('tube-mode',d?'dark':'light')}catch(e){} sync()};
    sync();
  });
})();
"""


def head_links(rel):
    return f'<link rel="stylesheet" href="{rel}style.css"><script src="{rel}site.js"></script>'


def header(home, about):
    return (f'<header class="bar"><a class="brand" href="{home}"><i></i><span>Encyclopædia Britannica'
            f'<small>1771–1860</small></span></a><nav><a href="{about}">About</a>'
            f'<a href="https://jimclifford.ca/">jimclifford.ca</a>'
            f'<button class="mode" id="mode" type="button">Dark mode</button></nav></header>')
