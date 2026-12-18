"""Step 7 — the report: one self-contained HTML page, and the tables of what the model judged.

No model here. Reads output/intermediate/report_data.json (step 4) and, when steps 5
and 6 have run, their collected judgments. It counts those; it does not alter, fill in
or second-guess any of them. A change the model called not real (anonymisation,
layout) is counted as such and left out of the direction counts.

Writes:
  output/report.html                      the page; loads nothing from the network
  output/tables/judged_changes.csv        one row per change: the model's judgment and category
  output/tables/taxonomy.csv              the categories, with counts
  output/tables/direction_by_clause.csv   per template clause: first draft vs template, and between drafts
  output/tables/amendment_provisions.csv  one row per provision of an amendment's last draft (steps 4b, 5b)
  output/tables/amendment_changes.csv     one row per change between two drafts of an amendment
"""
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, OUT, TABLES
from container import run_meta

FAVOURS = ["stanford", "counterparty", "neutral", "mixed"]
START = {"first_draft_differs_from_template", "clause_in_first_draft_not_in_template"}

PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Template vs. negotiated drafts</title>
<style>
:root{color-scheme:light;--ink:#1c1c1c;--ink2:#5a5a5a;--ink3:#8a8a8a;--line:#e3e3e3;--surface:#fff;--page:#f6f6f4;
--ins:#d8f0de;--insl:#1d7a3a;--del:#fbdfdc;--dell:#b3261e;--noise:#9a9a9a;--zero:#efefef}
*{box-sizing:border-box}
body{margin:0;font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--page)}
header,main{max-width:1500px;margin:0 auto;padding:0 24px}
header{padding-top:28px}
h1{font-size:24px;margin:0 0 6px;text-wrap:balance}
h2{font-size:18px;margin:36px 0 8px}
h3{font-size:14px;margin:0 0 6px}
p{margin:6px 0;max-width:95ch}
.sub{color:var(--ink2)}
.tiles{display:flex;flex-wrap:wrap;gap:12px;margin:18px 0 6px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:12px 16px;min-width:170px;flex:1}
.tile b{display:block;font-size:26px;font-weight:650;font-variant-numeric:tabular-nums}
.tile span{color:var(--ink2);font-size:12.5px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:8px}
.controls{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;padding:10px 14px;border-bottom:1px solid var(--line)}
.controls label{cursor:pointer;white-space:nowrap}
.legend{display:flex;align-items:center;gap:6px;margin-left:auto;color:var(--ink2);font-size:12px}
.legend i{display:inline-block;width:22px;height:12px;border-radius:2px}
.split{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,1fr);gap:0}
#tmpl{padding:6px 0;max-height:82vh;overflow:auto;border-right:1px solid var(--line)}
#detail{padding:14px 16px;max-height:82vh;overflow:auto}
.part{font-size:11.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--ink3);padding:14px 14px 4px 64px}
.cl{display:grid;grid-template-columns:50px minmax(0,1fr);gap:8px;padding:5px 14px 5px 6px;cursor:pointer;border-left:4px solid transparent}
.cl:hover{background:#f3f6fb}
.cl.sel{border-left-color:var(--ink);background:#f3f6fb}
.cl .g{text-align:right}
.chip{display:inline-block;min-width:30px;padding:1px 6px;border-radius:4px;text-align:center;font-variant-numeric:tabular-nums;font-size:12.5px;font-weight:600}
.cl .num{display:block;color:var(--ink3);font-size:11px;margin-top:1px}
.cl .t{font-family:Georgia,"Times New Roman",serif;font-size:13.5px;line-height:1.45}
.cl .t p{margin:0 0 4px;max-width:none}
.cl.article .t{font-family:inherit;font-weight:650;font-size:13px;letter-spacing:.02em}
.cl .t p.opt{color:var(--ink2)}
.note{font-family:system-ui,sans-serif;font-size:11.5px;color:#7a5a00;background:#fdf6dc;border-radius:3px;padding:1px 6px;display:inline-block;margin:0 0 3px}
.tag{font-family:system-ui,sans-serif;font-size:11px;color:var(--ink2);border:1px solid var(--line);border-radius:3px;padding:0 5px;margin-left:6px;white-space:nowrap}
#tip{position:fixed;z-index:9;pointer-events:none;background:#1c1c1c;color:#fff;border-radius:6px;padding:8px 10px;font-size:12.5px;line-height:1.45;max-width:340px;display:none;box-shadow:0 4px 14px rgba(0,0,0,.25)}
#tip b{font-weight:600}
#tip table{border-collapse:collapse;margin-top:4px}
#tip td{padding:0 8px 0 0;vertical-align:top}
#tip td:first-child{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
.neg{border-top:1px solid var(--line);padding:10px 0}
.neg:first-of-type{border-top:0}
.neg h4{margin:0 0 4px;font-size:13.5px}
.neg h4 small{font-weight:400;color:var(--ink2)}
.dots{display:inline-flex;gap:3px;vertical-align:middle;margin-left:6px}
.dots i{width:11px;height:11px;border-radius:2px;display:inline-block;border:1px solid #b9b9b9;background:#fff}
.dots i.same{background:#d9d9d9;border-color:#d9d9d9}
.dots i.chg{background:#1b64be;border-color:#1b64be}
.dots i.rem{background:#fff;border:2px solid #b3261e}
.dots i.ins{background:#84b9f3;border-color:#1b64be}
.ev{margin:6px 0 6px 0}
.ev summary{cursor:pointer;color:var(--ink)}
.ev summary span{color:var(--ink2)}
.diff{font-family:Georgia,serif;font-size:13px;line-height:1.5;background:#fafafa;border:1px solid var(--line);border-radius:6px;padding:8px 10px;margin:6px 0 2px;overflow-wrap:anywhere}
ins{background:var(--ins);color:#0f4f25;text-decoration:underline;text-decoration-color:var(--insl);text-underline-offset:2px}
del{background:var(--del);color:#7d1a14;text-decoration:line-through}
.nz{color:var(--noise);border-bottom:1px dotted var(--noise)}
.gap{color:var(--ink3)}
.key{display:flex;flex-wrap:wrap;gap:4px 14px;color:var(--ink2);font-size:12px;margin:2px 0 10px}
table.data{border-collapse:collapse;width:100%;font-size:13px}
table.data th,table.data td{padding:5px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
table.data th{font-weight:600;color:var(--ink2);font-size:12px;position:sticky;top:0;background:var(--surface);cursor:pointer;white-space:nowrap}
table.data td.n,table.data th.n{text-align:right;font-variant-numeric:tabular-nums}
.scroll{max-height:70vh;overflow:auto}
#stats td:nth-child(2){min-width:260px}
#added td:nth-child(2){min-width:210px}#added td:nth-child(3){min-width:150px}#added td:last-child{min-width:440px}
#groups td:nth-child(2){min-width:600px}#groups td:nth-child(4){min-width:170px}#groups td:nth-child(n+8){white-space:nowrap}
.bar{display:inline-block;height:9px;border-radius:0 3px 3px 0;background:#2370cd;vertical-align:middle;margin-right:6px}
details.g>summary{cursor:pointer}
.muted{color:var(--ink2)}
.small{font-size:12.5px}
ul.tight{margin:4px 0;padding-left:20px}
ul.tight li{margin:3px 0;max-width:95ch}
code{font-size:12.5px;background:#eee;border-radius:3px;padding:0 4px}
.ai{font:500 11px system-ui,sans-serif;border:1px solid #7a5cc0;color:#5a3ea6;border-radius:3px;padding:0 5px;margin-left:8px;vertical-align:middle;white-space:nowrap}
.jhead,.jbar{display:grid;grid-template-columns:minmax(150px,330px) minmax(60px,1fr) 1px minmax(60px,1fr) minmax(120px,190px);align-items:center;gap:0 8px;padding:3px 14px;font-size:12.5px}
.jhead{color:var(--ink2);font-size:12px;padding-top:10px;position:sticky;top:0;background:var(--surface);z-index:1}
.jhead .l{text-align:right}
.jbar.click{cursor:pointer}.jbar:hover{background:#f3f6fb}
.jbar .lab{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.jbar .l{display:flex;justify-content:flex-end;align-items:center;gap:6px}
.jbar .r{display:flex;align-items:center;gap:6px}
.jbar .ax{background:#b9b9b9;height:24px}
.jbar i{display:inline-block;height:14px;min-width:2px}
.jbar .l i{background:#ec4647;border-radius:4px 0 0 4px}.jbar .r i{background:#257de0;border-radius:0 4px 4px 0}
.jbar .n{font-variant-numeric:tabular-nums;color:var(--ink)}
.jbar .rest{color:var(--ink2);font-size:12px;white-space:nowrap}
.jsec{padding:12px 14px 2px;margin:0;font-size:13.5px}
#jtiles .tile{min-width:118px}
.fav{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}.fav i{width:10px;height:10px;border-radius:2px;display:inline-block}
.jl{font-family:system-ui,sans-serif;font-size:12.5px;line-height:1.45;background:#f6f3fb;border-left:3px solid #7a5cc0;border-radius:0 4px 4px 0;padding:5px 9px;margin:4px 0 8px}
.jl .ai{margin:0 6px 0 0}
#jtax td:first-child{min-width:240px}#jtax td:last-child{min-width:200px}
#jall td:nth-child(2){min-width:170px}#jall td:nth-child(8),#jall td:nth-child(9){min-width:260px}#jall td:nth-child(7){min-width:130px}
.abar{display:grid;grid-template-columns:minmax(150px,250px) minmax(120px,1fr) minmax(200px,430px);align-items:center;gap:0 10px;padding:4px 14px;font-size:12.5px}
.abar:hover{background:#f3f6fb}
.abar .r{display:flex;align-items:center;gap:6px}
.abar i{display:inline-block;height:14px;min-width:2px;background:#2370cd;border-radius:0 4px 4px 0}
.abar .n{font-variant-numeric:tabular-nums}
.abar .rest{color:var(--ink2);font-size:12px}
.amsum{padding:4px 14px 12px;color:var(--ink2);font-size:13px;max-width:none}
table.data details summary{cursor:pointer}
table.data details .diff{max-height:340px;overflow:auto;min-width:340px}
#amprov td:nth-child(2){min-width:150px}#amprov td:nth-child(6),#amchg td:nth-child(8){min-width:330px}#amprov td:nth-child(7),#amchg td:nth-child(9){min-width:220px}
#amchg td:nth-child(2){min-width:150px}
@media (max-width:1000px){.split{grid-template-columns:1fr}#tmpl{border-right:0;max-height:60vh}}
</style></head><body>
<header>
<h1>Which template clauses get changed, and how often</h1>
<p class="sub" id="lead">Stanford Medicine contract drafts compared with the 18 contract templates. Everything on this page is computed by rule-based code; no language model read or judged any contract.</p>
<div class="tiles" id="tiles"></div>
</header>
<main>
<h2 id="h-heat">The Services Agreement template, clause by clause</h2>
<p class="sub" id="heat-sub"></p>
<div class="card">
 <div class="controls" id="controls"></div>
 <div class="split"><div id="tmpl"></div><div id="detail"></div></div>
</div>

<div id="judged-sec" hidden>
<h2 id="h-judged">What the changes did<span class="ai">judged by a model</span></h2>
<p class="sub" id="judged-sub"></p>
<div class="tiles" id="jtiles"></div>
<div class="card">
 <div class="controls" id="jcontrols"></div>
 <h3 class="jsec">By template clause</h3>
 <div class="scroll" style="max-height:62vh" id="jclauses"></div>
 <h3 class="jsec" style="border-top:1px solid var(--line)">Clauses the template does not have, taken together</h3>
 <div id="jadded" style="padding-bottom:6px"></div>
 <h3 class="jsec" style="border-top:1px solid var(--line)">By negotiation</h3>
 <div id="jnegs" style="padding-bottom:10px"></div>
</div>
<div id="jtax-sec" hidden>
<h2>Kinds of change<span class="ai">judged by a model</span></h2>
<p class="sub" id="jtax-sub"></p>
<div class="card scroll"><table class="data" id="jtax"></table></div>
</div>
<h2>Every change, with the model’s reading<span class="ai">judged by a model</span></h2>
<p class="sub">One row per change. Click a column heading to sort; click a row to open the clause in the template above. Follows the selection made under “What the changes did”.</p>
<div class="card scroll"><table class="data" id="jall"></table></div>
</div>

<div id="am-sec" hidden>
<h2 id="h-am">The amendments<span class="ai" id="am-ai">judged by a model</span></h2>
<p class="sub" id="am-sub"></p>
<div class="tiles" id="amtiles"></div>
<div class="card">
 <h3 class="jsec">What the amendments change in their agreements: provisions of each amendment’s last draft, by area</h3>
 <div id="amarea" style="padding-top:4px"></div>
 <p class="amsum" id="amsum"></p>
 <h3 class="jsec" style="border-top:1px solid var(--line)">What moved between drafts of an amendment</h3>
 <div class="controls" id="amcontrols" style="border-bottom:0;padding-bottom:0"></div>
 <h3 class="jsec small muted">By area</h3><div id="amc-area"></div>
 <h3 class="jsec small muted">By part of the amendment</h3><div id="amc-part"></div>
 <h3 class="jsec small muted">By amendment</h3><div id="amc-neg" style="padding-bottom:10px"></div>
</div>
<h2>Every amendment provision<span class="ai">judged by a model</span></h2>
<p class="sub">One row per numbered provision of an amendment’s last draft. “Names” is the section or exhibit of the agreement that the provision’s first sentence names, found by pattern. Open a row’s text under “What it does”.</p>
<div class="card scroll"><table class="data" id="amprov"></table></div>
<h2>Every change between two drafts of an amendment<span class="ai">judged by a model</span></h2>
<p class="sub">One row per part of an amendment that differs between two consecutive drafts: a recital, a numbered provision, or a whole attached exhibit, however many edits it holds. Open a row’s text under “What changed”. Follows the selection above.</p>
<div class="card scroll"><table class="data" id="amchg"></table></div>
</div>

<h2>The counts as a table</h2>
<p class="sub">One row per template clause. Click a column heading to sort; click a row to open the clause above.</p>
<div class="card scroll"><table class="data" id="stats"></table></div>

<h2>Clauses the template does not have</h2>
<p class="sub">Main-body clauses found in a draft that match no template clause. Clauses that recur across negotiations come first: they are candidates for adding to the template.</p>
<div class="card scroll"><table class="data" id="added"></table></div>

<h2>All 21 negotiations</h2>
<p class="sub">Files were grouped by document type and shared deal-specific text; copies that differ only in anonymisation were merged into one unique draft. Open a row for its drafts and how much each one changed.</p>
<div class="card scroll"><table class="data" id="groups"></table></div>

<h2>How to read this, and what it cannot tell you</h2>
<ul class="tight" id="notes"></ul>
</main>
<div id="tip"></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent);
const TN=Object.keys(D.templates)[0], T=D.templates[TN], U=T.units, GIDS=T.groups;
const RAMP=['#cce3fd','#9dc8f7','#6aabf1','#338ced','#2370cd','#1757ac','#0e3d7e'];
const $=s=>document.querySelector(s), esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const gname=g=>{const G=D.groups[g]||{},I=D.inventory[g],y=(I.versions.map(v=>v.date).filter(d=>d>'0001')[0]||'').slice(0,4);return I.label+(y?' ('+y+')':'')};
const METRICS={
 negs:{label:'Negotiations that changed it between drafts',f:u=>u.negotiations_changing_clause,unit:'negotiations'},
 docs:{label:'Unique drafts that changed it',f:u=>u.documents_changing_clause,unit:'drafts'},
 edits:{label:'Edits between drafts',f:u=>u.edits_between_drafts,unit:'edits'},
 first:{label:'First drafts that already differ from the template',f:u=>u.first_draft_differs_from_template,unit:'first drafts'}};
let metric='negs', sel=null;

function color(v,max){if(!v)return ['var(--zero)','var(--ink3)'];const i=Math.min(RAMP.length-1,Math.floor((v-1)/Math.max(1,max)*RAMP.length));return [RAMP[i],i>=3?'#fff':'#12305a']}
function detok(t){let o='';for(const x of t){if(x==='\u00b6'){o+='<br>';continue}
 const e=esc(x);if(o&&!o.endsWith('<br>')&&!(/^[,.;:)\]%?!]$/.test(x)||/[(\[$]$/.test(o)))o+=' ';o+=e}return o}
function renderOps(ops){let h='';for(const [tag,a,b,kind] of ops){
 if(tag==='equal'){h+=' '+detok(a).replace('[…]','<span class="gap">[…]</span>');continue}
 if(kind==='text'){if(a&&a.length)h+=' <del>'+detok(a)+'</del>';if(b&&b.length)h+=' <ins>'+detok(b)+'</ins>'}
 else{const s=(b&&b.length)?b:a;h+=' <span class="nz" title="not counted: '+kind+'">'+detok(s)+'</span>'}}
 return h}

function tiles(){const inv=D.inventory,gs=Object.keys(inv),files=gs.reduce((s,g)=>s+inv[g].n_files,0),vers=gs.reduce((s,g)=>s+inv[g].n_versions,0);
 const used=new Set(gs.map(g=>D.assigned[g].template).filter(Boolean));
 const x=[[files,'files received'],[vers,'unique drafts after merging anonymised copies'],[gs.length,'negotiations (one agreement, amendment or SOW each)'],
  [GIDS.length,'negotiations drafted on a template'],[used.size+' of 18','templates used by any file']];
 $('#tiles').innerHTML=x.map(([b,s])=>`<div class="tile"><b>${b}</b><span>${s}</span></div>`).join('')}

function controls(){$('#controls').innerHTML='<b>Colour by</b>'+Object.entries(METRICS).map(([k,m])=>`<label><input type="radio" name="m" value="${k}" ${k===metric?'checked':''}> ${m.label}</label>`).join('')+'<span class="legend" id="legend"></span>';
 document.querySelectorAll('input[name=m]').forEach(r=>r.onchange=()=>{metric=r.value;heat()})}

function heat(){const m=METRICS[metric],max=Math.max(...U.map(m.f));
 $('#legend').innerHTML=`0 <i style="background:var(--zero)"></i> 1 `+RAMP.map(c=>`<i style="background:${c}"></i>`).join('')+` ${max} ${m.unit}`;
 let h='',part='';const names={front:'Title and recitals',body:'Main body',exhibit:'Exhibits (template forms)'};
 for(const u of U){if(u.part!==part){part=u.part;h+=`<div class="part">${names[part]}</div>`}
  const v=m.f(u),[bg,fg]=color(v,max);
  const notes=u.notes.map(n=>`<span class="note">Drafting note: ${esc(n.length>150?n.slice(0,150)+'…':n)}</span>`).join('');
  const ps=u.paras.map((p,i)=>`<p class="${u.optional_paras.includes(i)?'opt':''}">${esc(p)}</p>`).join('');
  h+=`<div class="cl ${u.kind==='article'?'article':''} ${sel===u.clause?'sel':''}" data-id="${u.clause}" tabindex="0"><div class="g"><span class="chip" style="background:${bg};color:${fg}">${v}</span><span class="num">${esc(u.number)}</span></div><div class="t">${notes}${u.optional?'<span class="tag">optional</span>':''}${ps}</div></div>`}
 $('#tmpl').innerHTML=h;
 document.querySelectorAll('.cl').forEach(e=>{e.onclick=()=>pick(e.dataset.id);e.onkeydown=k=>{if(k.key==='Enter')pick(e.dataset.id)};e.onmousemove=ev=>tip(ev,e.dataset.id);e.onmouseleave=()=>$('#tip').style.display='none'})}

function tip(ev,id){const u=U.find(x=>x.clause===id),t=$('#tip');
 t.innerHTML=`<b>${esc((u.number?u.number+' ':'')+u.caption)}</b><br>Used in ${u.negotiations_using_clause} of ${u.negotiations} negotiations`+
 `<table><tr><td>${u.edits_between_drafts}</td><td>edits between drafts</td></tr><tr><td>${u.documents_changing_clause}</td><td>unique drafts that changed it</td></tr><tr><td>${u.negotiations_changing_clause}</td><td>negotiations in which it changed</td></tr>`+
 `<tr><td>${u.first_draft_differs_from_template}</td><td>first drafts already differing from the template</td></tr></table>`;
 t.style.display='block';const w=t.offsetWidth,hh=t.offsetHeight;let x=ev.clientX+16,y=ev.clientY+16;if(x+w>innerWidth-8)x=ev.clientX-w-12;if(y+hh>innerHeight-8)y=ev.clientY-hh-12;t.style.left=x+'px';t.style.top=y+'px'}

function evt(label,meta,ops,open,extra){return `<details class="ev" ${open?'open':''}><summary>${label} <span>${meta}</span></summary>${ops?'<div class="diff">'+renderOps(ops)+'</div>':''}</details>${extra||''}`}
function pick(id,scroll){sel=id;const u=U.find(x=>x.clause===id);
 document.querySelectorAll('.cl').forEach(e=>e.classList.toggle('sel',e.dataset.id===id));
 if(scroll){const e=document.querySelector(`.cl[data-id="${id}"]`);e&&e.scrollIntoView({block:'center'});$('#h-heat').scrollIntoView()}
 let h=`<h3>${esc((u.number?u.number+' · ':'')+u.caption)}${u.optional?'<span class="tag">optional in the template</span>':''}</h3>
 <p class="small muted">Used in ${u.negotiations_using_clause} of ${u.negotiations} negotiations. Between drafts: <b>${u.edits_between_drafts}</b> edits, in <b>${u.documents_changing_clause}</b> unique drafts, across <b>${u.negotiations_changing_clause}</b> negotiations. Of those drafts, ${u.drafts_moving_toward_template} moved it toward the template wording and ${u.drafts_moving_away_from_template} away. First draft already differs from the template in ${u.first_draft_differs_from_template}; the last draft we have differs in ${u.last_draft_differs_from_template}.</p>
 <div class="key"><span><ins>added</ins></span><span><del>removed</del></span><span><span class="nz">grey</span> = not counted (anonymisation, filled-in blank, renamed term, punctuation)</span><span class="dots"><i class="same"></i> unchanged <i class="chg"></i> changed <i class="ins"></i> inserted <i class="rem"></i> removed <i></i> not in draft</span></div>`;
 for(const g of GIDS){const G=D.groups[g],tr=G.tracks[id];
  h+=`<div class="neg"><h4>${esc(gname(g))} <small>${g} · ${G.versions.length} unique draft${G.versions.length>1?'s':''}${G.strength==='partial'?' · only partly built on this template':''}</small>`;
  if(!tr||!tr.states.some(s=>s.present)){h+=`</h4><div class="small muted">Not in any draft${u.optional?' (optional clause, not used)':''}.</div></div>`;continue}
  h+='<span class="dots">'+tr.states.map((s,i)=>{const c=!s.present?(s.vs_prev==='removed'?'rem':''):i===0?'same':({changed:'chg',inserted:'ins',same:'same'}[s.vs_prev]||'same');return `<i class="${c}" title="${s.version}"></i>`}).join('')+'</span></h4>';
  const f=tr.states[0],l=tr.states[tr.states.length-1];
  if(!f.present)h+=`<div class="small muted">Not in the first draft.</div>`;
  else if(f.vs_template==='same')h+=`<div class="small muted">First draft: same as the template${f.optional_dropped?' (optional text not used)':''}.</div>`;
  else h+=evt('First draft vs template:',`${f.t_hunks} change${f.t_hunks>1?'s':''}, +${f.t_added} / −${f.t_deleted} words`,f.t_ops,false,jline(g,id+'-d1'));
  tr.states.forEach((s,i)=>{if(!i||!['changed','inserted','removed'].includes(s.vs_prev))return;const V=G.versions[i];
   h+=evt(`Draft ${i+1} of ${G.versions.length}${V.date>'0001'?' ('+V.date+')':''}: ${s.vs_prev}`,s.vs_prev==='changed'?`${s.hunks} edit${s.hunks>1?'s':''}, +${s.added} / −${s.deleted} words`+(s.direction==='toward'?' · moves toward the template wording':s.direction==='away'?' · moves away from the template wording':''):`${s.added+s.deleted} words`,s.ops,true,jline(g,id+'-d'+(i+1)))});
  if(tr.states.length>1&&l.present&&l.vs_template==='changed'&&l.t_ops)h+=evt('Last draft vs template:',`${l.t_hunks} change${l.t_hunks>1?'s':''}, +${l.t_added} / −${l.t_deleted} words`,l.t_ops,false);
  h+='</div>'}
 $('#detail').innerHTML=h;$('#detail').scrollTop=0}

// ---- the model's judgments (steps 5 and 6); absent until those steps have run ----
const J=D.judged||null, JI={};
const FAV={stanford:['Stanford','#257de0'],counterparty:['Counterparty','#ec4647'],neutral:['Neither side','#c4c4c4'],mixed:['Both ways','#7d7d7d']};
let jstage='all', jsub=false;
if(J)for(const r of J.items)JI[r.group+':'+r.id]=r;
const fav=f=>`<span class="fav"><i style="background:${FAV[f][1]}"></i>${FAV[f][0]}</span>`;
const jreal=rows=>rows.filter(r=>r.status==='real'&&(!jsub||r.substantive===true));
const jin=()=>J.items.filter(r=>jstage==='all'||r.stage===jstage);
const jcount=rows=>{const c={stanford:0,counterparty:0,neutral:0,mixed:0};for(const r of rows)c[r.favours]++;return c};
const jwhen=r=>r.stage==='first_draft_vs_template'?(r.event==='clause_in_first_draft_not_in_template'?'first draft: clause not in template':'first draft vs template'):`draft ${r.draft} of ${r.n_drafts}: ${r.event.replace('clause_','')}`;
function jline(g,id){const r=JI[g+':'+id];if(!r||r.status==='unjudged'||r.status==='invalid')return '';
 const head=r.status==='not_real'?'<b>Not a real change</b> (anonymisation, layout or restated text)':`Favours: ${fav(r.favours)} · ${r.confidence} confidence · ${r.substantive?'substantive':'not substantive'}${r.category?' · '+esc(r.category):''}`;
 return `<div class="jl"><span class="ai">model</span>${head}<br>${esc(r.what_changed)} <span class="muted">${esc(r.reason)}</span></div>`}
function tipAt(ev,html){const t=$('#tip');t.innerHTML=html;t.style.display='block';const w=t.offsetWidth,hh=t.offsetHeight;let x=ev.clientX+16,y=ev.clientY+16;if(x+w>innerWidth-8)x=ev.clientX-w-12;if(y+hh>innerHeight-8)y=ev.clientY-hh-12;t.style.left=x+'px';t.style.top=y+'px'}
function jbars(el,rows){const mx=Math.max(1,...rows.map(x=>Math.max(x.c.stanford,x.c.counterparty)));
 let h=`<div class="jhead"><span></span><span class="l">${fav('counterparty')} better off ←</span><span></span><span>→ ${fav('stanford')} better off</span><span>${fav('neutral')} · ${fav('mixed')}</span></div>`;
 rows.forEach((x,i)=>{const c=x.c;h+=`<div class="jbar ${x.click?'click':''}" data-i="${i}"><span class="lab">${esc(x.label)}</span>`+
  `<span class="l">${c.counterparty?`<span class="n">${c.counterparty}</span><i style="width:${c.counterparty/mx*82}%"></i>`:''}</span><span class="ax"></span>`+
  `<span class="r">${c.stanford?`<i style="width:${c.stanford/mx*82}%"></i><span class="n">${c.stanford}</span>`:''}</span>`+
  `<span class="rest">${c.neutral} neither${c.mixed?' · '+c.mixed+' both ways':''}</span></div>`});
 if(!rows.length)h+='<div class="small muted" style="padding:8px 14px">No real change in this selection.</div>';
 const e=$(el);e.innerHTML=h;
 e.querySelectorAll('.jbar').forEach(b=>{const x=rows[+b.dataset.i];
  b.onmousemove=ev=>tipAt(ev,`<b>${esc(x.label)}</b>${x.sub?'<br>'+esc(x.sub):''}<table><tr><td>${x.c.counterparty}</td><td>leave the counterparty better off</td></tr><tr><td>${x.c.stanford}</td><td>leave Stanford better off</td></tr><tr><td>${x.c.neutral}</td><td>move neither side</td></tr><tr><td>${x.c.mixed}</td><td>cut both ways</td></tr>${x.notreal?`<tr><td>${x.notreal}</td><td>not a real change (left out)</td></tr>`:''}</table>`);
  b.onmouseleave=()=>$('#tip').style.display='none';if(x.click)b.onclick=x.click})}
function jdraw(){const sel=jin(),real=jreal(sel),c=jcount(real),nr=sel.filter(r=>r.status==='not_real').length;
 $('#jtiles').innerHTML=[[sel.length,'differences compared'],[nr,'not a real change (anonymisation, layout)'],[real.length,jsub?'real, substantive changes':'real changes'],
  [c.counterparty,'leave the counterparty better off'],[c.stanford,'leave Stanford better off'],[c.neutral,'move neither side'],[c.mixed,'cut both ways']]
  .map(([b,t])=>`<div class="tile"><b>${b}</b><span>${t}</span></div>`).join('');
 const by={};for(const r of sel){const k=r.in_template?r.track:'~';(by[k]=by[k]||[]).push(r)}
 const rows=Object.entries(by).map(([k,rs])=>{const u=U.find(x=>x.clause===k),rr=jreal(rs);
  return {label:k==='~'?'Added, removed or changed':(u&&u.number?u.number+' ':'')+(u?u.caption:rs[0].clause),c:jcount(rr),n:rr.length,notreal:rs.filter(r=>r.status==='not_real').length,
   sub:new Set(rr.map(r=>r.group)).size+' negotiation(s)',click:k==='~'?null:()=>pick(k,true),last:k==='~'}})
  .filter(x=>x.n).sort((a,b)=>(b.c.stanford+b.c.counterparty+b.c.mixed)-(a.c.stanford+a.c.counterparty+a.c.mixed)||b.n-a.n);
 jbars('#jclauses',rows.filter(x=>!x.last));jbars('#jadded',rows.filter(x=>x.last));
 jbars('#jnegs',GIDS.map(g=>{const rs=sel.filter(r=>r.group===g),rr=jreal(rs),G=D.groups[g];return {label:gname(g),c:jcount(rr),n:rr.length,notreal:rs.filter(r=>r.status==='not_real').length,sub:G.versions.length+' unique draft(s)'}}));
 if(J.taxonomy.length){const tr=J.taxonomy.map(t=>{const rs=real.filter(r=>r.category===t.category),cl={};for(const r of rs){const u=U.find(x=>x.clause===r.track);const n=r.in_template&&u?(u.number?u.number+' ':'')+u.caption:'(not in template)';cl[n]=(cl[n]||0)+1}
   return {t,n:rs.length,c:jcount(rs),top:Object.entries(cl).sort((a,b)=>b[1]-a[1]).slice(0,3).map(([n,v])=>n+' ('+v+')').join('; ')}});
  table('#jtax',[{h:'Kind of change',v:x=>x.t.category,r:x=>`<b>${esc(x.t.category)}</b><br><span class="small muted">${esc(x.t.definition||'')}</span>`},
   {h:'Changes',n:1,v:x=>x.n},{h:'Counterparty better off',n:1,v:x=>x.c.counterparty},{h:'Stanford better off',n:1,v:x=>x.c.stanford},{h:'Neither',n:1,v:x=>x.c.neutral},{h:'Both ways',n:1,v:x=>x.c.mixed},
   {h:'Most often in',v:x=>x.top}],tr,null,1)}
 table('#jall',[{h:'Negotiation',v:r=>gname(r.group)},{h:'Clause',v:r=>r.clause,r:r=>esc(r.clause.length>70?r.clause.slice(0,70)+'…':r.clause)+(r.in_template?'':'<span class="tag">not in template</span>')},
  {h:'Where',v:r=>r.stage+String(r.draft).padStart(2,'0'),r:r=>esc(jwhen(r))},
  {h:'Better off',v:r=>r.status==='real'?r.favours:'~'+r.status,r:r=>r.status==='real'?fav(r.favours):`<span class="muted">${r.status.replace('_',' ')}</span>`},
  {h:'Confidence',v:r=>r.confidence},{h:'Substantive',v:r=>r.status==='real'?(r.substantive?'yes':'no'):''},
  {h:'Kind of change',v:r=>r.category||r.change_type},{h:'What changed',v:r=>r.what_changed},{h:'Why',v:r=>r.reason}],
  sel.filter(r=>!jsub||r.status!=='real'||r.substantive===true),r=>{if(r.in_template)pick(r.track,true)})}
function judged(){if(!J)return;$('#judged-sec').hidden=false;const m=J.meta.direction,n=J.items.length;
 $('#lead').innerHTML='Stanford Medicine contract drafts compared with the 18 contract templates. The counts are computed by rule-based code. The parts marked <span class="ai" style="margin:0">judged by a model</span> are readings by a language model, each made in a clean, logged, containerised session; nothing else on the page comes from a model.';
 $('#judged-sub').innerHTML=`The ${n} differences found in the title, opening paragraphs and main body of the ${GIDS.length} negotiations were each read by <b>${esc(m.models.join(', '))}</b> (Claude Code ${esc(m.cli.join(', ').replace(' (Claude Code)',''))}, one session per negotiation, which saw only that negotiation’s template and drafts). For every difference it said whether the contract really changed, whose position is better after the change than before, and what kind of change it is. These are one model’s readings and no lawyer has checked them; open a clause in the template above to see each reading next to the text. “Better off” describes what the change does, not who asked for it: nobody recorded which side wrote a draft.`;
 $('#jcontrols').innerHTML='<b>Show</b>'+[['all','all changes'],['first_draft_vs_template','first draft against the template'],['between_drafts','from one draft to the next']].map(([k,l])=>`<label><input type="radio" name="js" value="${k}" ${k===jstage?'checked':''}> ${l}</label>`).join('')+'<label><input type="checkbox" id="jsub"> only changes the model called substantive</label>';
 document.querySelectorAll('input[name=js]').forEach(r=>r.onchange=()=>{jstage=r.value;jdraw()});$('#jsub').onchange=e=>{jsub=e.target.checked;jdraw()};
 if(J.taxonomy.length){$('#jtax-sec').hidden=false;const t=J.meta.taxonomy;
  $('#jtax-sub').innerHTML=`The first pass gave each change a free-text label. A further session (${esc(t.models.join(', '))}) read all the real changes’ descriptions and labels, without the contract text and without knowing which side each favours, wrote these ${J.taxonomy.length} categories and assigned every change to one. Counts follow the selection above.`}
 jdraw()}

// ---- the amendments (steps 4b and 5b) ----
const A=D.amendments||null;
const AREA={term:'Term and renewal',price_payment:'Price and payment',scope_service:'Scope and service levels',legal_terms:'Legal terms',parties_notices:'Parties and notices',amendment_mechanics:'The amendment’s own mechanics'};
const PARTK={title:'Title, parties and recitals',parties:'Title, parties and recitals',recital:'Title, parties and recitals',provision:'Numbered provisions',attachment:'Attached exhibits'};
FAV.unclear=['Cannot tell','#e9e9e9'];
let amsub=false;
const mk=s=>esc(s).replace(/\[-([\s\S]*?)-\]/g,'<del>$1</del>').replace(/\{\+([\s\S]*?)\+\}/g,'<ins>$1</ins>').replace(/\n/g,'<br>');
const amtext=r=>r.marked?mk(r.marked):(r.before?'<del>'+esc(r.before).replace(/\n/g,'<br>')+'</del>':'')+(r.after?'<ins>'+esc(r.after).replace(/\n/g,'<br>')+'</ins>':'');
const amstat=r=>r.status==='real'?fav(r.favours):`<span class="muted">${r.status==='not_real'?'not a real change':r.status}</span>`;
function amdraw(){const ch=A.changes,real=ch.filter(r=>r.status==='real'&&(!amsub||r.substantive===true));
 const rows=(key,label,order)=>{const by={};for(const r of ch){const k=key(r);if(k)(by[k]=by[k]||[]).push(r)}
  return (order||Object.keys(by)).filter(k=>by[k]).map(k=>{const rs=by[k],rr=rs.filter(r=>real.includes(r));
   return {label:label(k),c:jcount(rr),n:rr.length,notreal:rs.filter(r=>r.status==='not_real').length,sub:rr.length+' real change(s) in '+new Set(rr.map(r=>r.group)).size+' amendment(s)'}})};
 jbars('#amc-area',rows(r=>r.status==='real'?r.area:null,k=>AREA[k],Object.keys(AREA)).filter(x=>x.n));
 jbars('#amc-part',rows(r=>PARTK[r.part_kind],k=>k,['Title, parties and recitals','Numbered provisions','Attached exhibits']));
 jbars('#amc-neg',rows(r=>r.group,k=>gname(k)+' · '+A.groups.find(g=>g.group===k).n_drafts+' drafts'));
 table('#amchg',[{h:'Amendment',v:r=>gname(r.group)},{h:'Part',v:r=>r.part,r:r=>esc(r.part)+(r.names?'<span class="tag">'+esc(r.names)+'</span>':'')},
  {h:'Draft',v:r=>r.group+String(r.draft).padStart(2,'0'),r:r=>`${r.draft} of ${r.n_drafts}: ${esc(r.event.split('_').pop())}`},{h:'Edits',n:1,v:r=>r.edits},
  {h:'Area',v:r=>AREA[r.area]||''},{h:'Better off',v:r=>r.status==='real'?r.favours:'~'+r.status,r:amstat},{h:'Confidence',v:r=>r.confidence},
  {h:'What changed',v:r=>r.what_changed,r:r=>`<details><summary>${esc(r.what_changed||'(not judged)')}</summary><div class="diff">${amtext(r)}</div></details>`},{h:'Why',v:r=>r.reason}],
  ch.filter(r=>!amsub||r.status!=='real'||r.substantive===true))}
function amend(){if(!A)return;$('#am-sec').hidden=false;const m=A.meta,P=A.provisions,C=A.changes,G=A.groups,multi=G.filter(g=>g.n_drafts>1);
 const pr=P.filter(r=>r.status==='real'),cr=C.filter(r=>r.status==='real'),cc=jcount(cr),nj=[...P,...C].filter(r=>r.status==='unjudged'||r.status==='invalid').length,big=[...G].sort((a,b)=>C.filter(r=>r.group===b.group).length-C.filter(r=>r.group===a.group).length)[0],nbig=C.filter(r=>r.group===big.group).length;
 if(!m)$('#am-ai').hidden=true;
 $('#am-sub').innerHTML=`An amendment changes an agreement that already exists. There is no template for one, and the agreements being amended are not among the files, so an amendment is read on its own: its numbered provisions, each of which says what it does to the agreement, and the exhibits attached to it. The ${G.length} amendments have ${G.reduce((s,g)=>s+g.n_drafts,0)} unique drafts; ${G.length-multi.length} have a single draft, so nothing can be said about how those were negotiated. `+
  (m?`Each amendment was read by <b>${esc(m.models.join(', '))}</b> (Claude Code ${esc(m.cli.join(', ').replace(' (Claude Code)',''))}, one clean session per amendment, which saw only that amendment’s drafts). For every provision it said what the provision does, which area it concerns and whose position is better with it than without it; for every part that differs between two drafts, whether the amendment really changed and whose position is better after the change. The six areas were fixed beforehand. One model’s readings; no lawyer has checked them. `:'The model’s readings (step 5b) have not been run yet; only the counts are shown. ')+
  `<b>${esc(gname(big.group))} holds ${nbig} of the ${C.length} changes between drafts</b> (${big.n_drafts} drafts), so the between-draft picture is mostly that one negotiation.`+
  (nj&&m?` <b>${nj} of the ${P.length+C.length} items have no valid reading yet and are left out of the counts.</b>`:'');
 $('#amtiles').innerHTML=[[G.length,'amendments'],[multi.length,'with more than one draft'],[P.length,'numbered provisions in the last drafts'],[pr.length,'of them change the deal'],[C.length,'parts that differ between two drafts'],[C.filter(r=>r.status==='not_real').length,'not a real change (anonymisation, layout)'],[cc.counterparty,'leave the counterparty better off'],[cc.stanford,'leave Stanford better off'],[cc.neutral+cc.mixed,'move neither side, or cut both ways']]
  .map(([b,t])=>`<div class="tile"><b>${b}</b><span>${t}</span></div>`).join('');
 const ar=Object.keys(AREA).map(k=>{const rs=pr.filter(r=>r.area===k),f={};for(const r of rs)f[r.favours]=(f[r.favours]||0)+1;return {k,n:rs.length,g:new Set(rs.map(r=>r.group)).size,f}}).filter(x=>x.n||x.k!=='amendment_mechanics'),mx=Math.max(1,...ar.map(x=>x.n));
 $('#amarea').innerHTML=ar.map((x,i)=>`<div class="abar" data-i="${i}"><span>${AREA[x.k]}</span><span class="r"><i style="width:${x.n/mx*86}%"></i><span class="n">${x.n}</span></span><span class="rest">in ${x.g} of ${G.length} amendments${x.n?' · '+['stanford','counterparty','neutral','mixed','unclear'].filter(f=>x.f[f]).map(f=>x.f[f]+' '+FAV[f][0].toLowerCase()).join(', '):''}</span></div>`).join('');
 document.querySelectorAll('#amarea .abar').forEach(b=>{const x=ar[+b.dataset.i];b.onmousemove=ev=>tipAt(ev,`<b>${AREA[x.k]}</b><br>${x.n} provision(s) that change the deal, in ${x.g} amendment(s)<table>${['stanford','counterparty','neutral','mixed','unclear'].map(f=>`<tr><td>${x.f[f]||0}</td><td>${FAV[f][0]} better off</td></tr>`).join('').replace('Neither side better off','move neither side').replace('Both ways better off','cut both ways').replace('Cannot tell better off','cannot tell without the agreement')}</table>`);b.onmouseleave=()=>$('#tip').style.display='none'});
 const com=pr.filter(r=>['term','price_payment','scope_service'].includes(r.area)).length,leg=pr.filter(r=>r.area==='legal_terms').length,adm=pr.filter(r=>r.area==='parties_notices').length;
 $('#amsum').innerHTML=m?`Of the ${pr.length} provisions that change the deal, <b>${com}</b> concern the commercial side (term, price, scope and service levels), <b>${leg}</b> the legal terms and <b>${adm}</b> the parties and notices. The other ${P.length-pr.length} provisions are the standard closing clauses that change nothing.`:'';
 $('#amcontrols').innerHTML='<label><input type="checkbox" id="amsub"> only changes the model called substantive</label><span class="small muted">A change is one part of the amendment that differs between two consecutive drafts.</span>';
 $('#amsub').onchange=e=>{amsub=e.target.checked;amdraw()};
 table('#amprov',[{h:'Amendment',v:r=>gname(r.group)},{h:'Provision',v:r=>r.group+r.provision.replace(/\d+/,x=>x.padStart(2,'0')),r:r=>esc(r.provision)+(r.names?'<span class="tag">'+esc(r.names)+'</span>':'')},
  {h:'Area',v:r=>AREA[r.area]||''},{h:'Better off',v:r=>r.status==='real'?r.favours:'~'+r.status,r:r=>r.status==='real'?fav(r.favours):`<span class="muted">${r.status==='not_real'?'changes nothing':r.status}</span>`},{h:'Confidence',v:r=>r.confidence},
  {h:'What it does',v:r=>r.what_changed,r:r=>`<details><summary>${esc(r.what_changed||'(not judged)')}</summary><div class="diff">${esc(r.text).replace(/\n/g,'<br>')}</div></details>`},{h:'Why',v:r=>r.reason},
  {h:'Drafts that changed it',n:1,v:r=>r.drafts_changing_it,title:'Later drafts in which this provision was changed or first appeared'},{h:'Edits between drafts',n:1,v:r=>r.edits_between_drafts}],P);
 amdraw()}

function table(el,cols,rows,onrow,init){let sortk=init===undefined?null:init,dir=-1;const t=$(el);
 function draw(){const r=sortk===null?rows:[...rows].sort((a,b)=>{const x=cols[sortk].v(a),y=cols[sortk].v(b);return (x>y?1:x<y?-1:0)*dir});
  t.innerHTML='<thead><tr>'+cols.map((c,i)=>`<th class="${c.n?'n':''}" data-i="${i}" title="${esc(c.title||'')}">${c.h}${sortk===i?(dir>0?' ▲':' ▼'):''}</th>`).join('')+'</tr></thead><tbody>'+
   r.map((x,j)=>`<tr data-j="${rows.indexOf(x)}">`+cols.map(c=>`<td class="${c.n?'n':''}">${c.r?c.r(x):esc(c.v(x))}</td>`).join('')+'</tr>').join('')+'</tbody>';
  t.querySelectorAll('th').forEach(th=>th.onclick=()=>{const i=+th.dataset.i;if(sortk===i)dir=-dir;else{sortk=i;dir=cols[i].n?-1:1}draw()});
  if(onrow)t.querySelectorAll('tbody tr').forEach(tr=>{tr.style.cursor='pointer';tr.onclick=()=>onrow(rows[+tr.dataset.j])})}
 draw()}

function statsTable(){const mx=Math.max(...U.map(u=>u.edits_between_drafts));
 table('#stats',[
 {h:'§',v:u=>u.number},{h:'Clause',v:u=>u.caption,r:u=>esc(u.caption)+(u.optional?'<span class="tag">optional</span>':'')},
 {h:'Used in',n:1,v:u=>u.negotiations_using_clause,r:u=>u.negotiations_using_clause+' / '+u.negotiations,title:'negotiations whose drafts contain this clause'},
 {h:'Edits between drafts',n:1,v:u=>u.edits_between_drafts,r:u=>`<span class="bar" style="width:${u.edits_between_drafts/mx*70}px"></span>${u.edits_between_drafts}`},
 {h:'Unique drafts changing it',n:1,v:u=>u.documents_changing_clause},
 {h:'Negotiations changing it',n:1,v:u=>u.negotiations_changing_clause},
 {h:'Toward template',n:1,v:u=>u.drafts_moving_toward_template,title:'drafts that left the clause closer to the template wording than the draft before'},
 {h:'Away from template',n:1,v:u=>u.drafts_moving_away_from_template,title:'drafts that left the clause further from the template wording than the draft before'},
 {h:'First draft ≠ template',n:1,v:u=>u.first_draft_differs_from_template,title:'negotiations whose first draft already differs from the template wording'},
 {h:'Last draft ≠ template',n:1,v:u=>u.last_draft_differs_from_template},
 {h:'Drafts ≠ template',n:1,v:u=>u.documents_differing_from_template,r:u=>u.documents_differing_from_template+' / '+u.documents_with_clause,title:'unique drafts whose wording differs from the template, of those containing the clause'},
 {h:'Changed in',v:u=>u.negotiations_where_changed}],U.filter(u=>u.negotiations_using_clause>0||u.part!=='exhibit'),u=>pick(u.clause,true),3)}

function addedTable(){table('#added',[
 {h:'Negotiations with it',n:1,v:a=>a.negotiations_with_this_clause},
 {h:'Clause',v:a=>a.caption},{h:'Negotiation',v:a=>gname(a.group)},{h:'Under article',v:a=>a.under_article},
 {h:'Appears',v:a=>a.in_first_draft?'first draft':'added in '+a.first_seen},
 {h:'In last draft',v:a=>a.in_last_draft?'yes':'no'},
 {h:'Later drafts changing it',n:1,v:a=>a.drafts_changed},{h:'Words',n:1,v:a=>a.words},
 {h:'Text (start)',v:a=>a.text,r:a=>'<span class="small muted">'+esc(a.text.slice(0,260))+(a.text.length>260?'…':'')+'</span>'}],
 D.added.filter(a=>a.kind==='section'||a.kind==='article'))}

function groupsTable(){const vc={};for(const r of D.version_changes)(vc[r.group]=vc[r.group]||{})[r.to_version]=r;
 const rows=Object.keys(D.inventory).map(g=>({g,I:D.inventory[g],A:D.assigned[g]}));
 table('#groups',[
 {h:'',v:x=>x.g},{h:'Negotiation',v:x=>x.I.label,r:x=>{const I=x.I;
   return `<details class="g"><summary><b>${esc(gname(x.g))}</b> <span class="muted small">${esc(I.title||'')}</span></summary><table class="data small"><tr><th>Draft</th><th>Date</th><th>Files (copies merged)</th><th class="n">Changed spans vs previous</th><th class="n">Words + / −</th></tr>`+
   I.versions.map(v=>{const c=(vc[x.g]||{})[v.version];return `<tr><td>${v.version.split('-')[1]}</td><td>${v.date>'0001'?v.date:(v.date?v.date.slice(5)+' (year unknown)':'undated')}</td><td>${v.files.map(esc).join('<br>')}</td><td class="n">${c?c.changed_spans:'–'}</td><td class="n">${c?'+'+c.words_added+' / −'+c.words_deleted:'–'}</td></tr>`}).join('')+'</table></details>'}},
 {h:'Type',v:x=>x.I.type+(x.I.ordinal?' ('+x.I.ordinal+')':'')},
 {h:'Template',v:x=>x.A.template||'',r:x=>x.A.template?esc(x.A.template.replace(/\.do[ct]x$/,''))+(x.A.strength==='partial'?' <span class="tag">partial</span>':''):'<span class="muted">none</span>'},
 {h:'Match score',n:1,v:x=>x.A.score,title:'harmonic mean of template coverage and body coverage; best candidate shown even when below the threshold'},
 {h:'Files',n:1,v:x=>x.I.n_files},{h:'Unique drafts',n:1,v:x=>x.I.n_versions},
 {h:'First date',v:x=>(x.I.versions.map(v=>v.date).filter(d=>d>'0001')[0]||'')},
 {h:'Last date',v:x=>(x.I.versions.map(v=>v.date).filter(d=>d>'0001').slice(-1)[0]||'')}],rows)}

function notes(){const n=[
 '<b>Three counts per clause.</b> <i>Edits between drafts</i>: changed spans of text, summed over every unique draft compared with the draft before it. <i>Unique drafts</i>: how many drafts changed the clause relative to the one before. <i>Negotiations</i>: in how many negotiations that happened at least once.',
 '<b>Two baselines, kept apart.</b> “First draft ≠ template” is what the drafter changed before the first draft we have (customisation, or a template that has since been revised). “Between drafts” is what moved during the negotiation that the files show.',
 '<b>Only six negotiations sit behind these counts</b> ('+GIDS.map(gname).map(esc).join('; ')+'), two of them with a single unique draft or none after the first. Read the counts as a description of these files, not as rates.',
 '<b>Not counted as a change:</b> anonymisation tokens such as [ENTITY 1] and substitutions the anonymiser is known to make, a real name in the template against its anonymised form, filled-in template blanks, a term renamed throughout one document (Vendor→Contractor, SOW→Task Order), capitalisation and punctuation. These show in grey.',
 '<b>Anonymisation is inconsistent between drafts.</b> The same value is a token in one draft and plain text or blank in the next. The rules above remove most of it but not all, mostly in tables of exhibits and in the amendments; a draft with many small changes and few changed words is the sign.',
 '<b>Toward / away from the template.</b> For each draft that changed a clause, the page says whether the clause ended up with fewer or more words different from the template than before. The template is Stanford’s own paper, so this hints at direction, but it is word counting, not a reading of whom the change favours.',
 J?'<b>Who made a change is not known.</b> Almost all files have changes already accepted. The model’s readings say which side is better off after a change; that is not the same as who asked for it, since a party sometimes concedes a point, and a first draft that departs from the template may be Stanford’s own tailoring. The readings come from one model, one pass, with no human check; the full transcripts and run manifests are in <code>output/llm_logs/</code>.':'<b>Who made a change is not known.</b> Almost all files have changes already accepted, so the page shows what changed, not which side asked for it or which side it favours. That needs a reader’s judgement and is not attempted here.',
 '<b>Draft order</b> comes from the date in each file name; a file with no date is placed where it adds the least change. A clause is matched to a template clause when the wording is at least half the same; a clause rewritten beyond that shows as a clause the template does not have.',
 '<b>The 15 negotiations with no template</b> (11 amendments, 3 statements of work, one agreement on the counterparty’s paper) are in the last table with how much each draft changed, but not in the clause counts. The amendments have their own section above; the statements of work and the counterparty-paper agreement are not analysed further.',
 A?'<b>Amendments are counted differently.</b> With no template, the unit is a part of the amendment itself: a recital, a numbered provision, or a whole attached exhibit. One part that differs between two drafts is one change, whether it holds one edit or two hundred, so a rewritten price table and a corrected date each count once; the Edits column gives the size. The agreement an amendment changes is not among the files, so whether a provision helps Stanford or the counterparty is judged from the amendment’s own words and is often “cannot tell”.':''].filter(Boolean);
 $('#notes').innerHTML=n.map(x=>'<li>'+x+'</li>').join('')}

$('#heat-sub').innerHTML=`Template <b>${esc(TN.replace(/\.do[ct]x$/,''))}</b> is the only one any file was built on. Hover a clause for its counts; click it to see, for each of the ${GIDS.length} negotiations, how the first draft differs from the template and what each later draft changed.`;
tiles();controls();heat();statsTable();addedTable();groupsTable();notes();judged();amend();
const first=[...U].sort((a,b)=>b.edits_between_drafts-a.edits_between_drafts)[0];pick(first.clause);
</script></body></html>
"""


def write_csv(name, rows):
    with open(TABLES / name, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def judged():
    """Steps 5 and 6 tabulated: writes the three tables, returns the same for the page (None if step 5 has not run)."""
    src = DATA / "direction_judgments.csv"
    if not src.is_file():
        return None
    events = json.loads((DATA / "change_events.json").read_text(encoding="utf-8"))
    judgment = {(r["group"], r["id"]): r for r in csv.DictReader(open(src, encoding="utf-8-sig"))}
    tax = json.loads((DATA / "taxonomy.json").read_text(encoding="utf-8")) if (DATA / "taxonomy.json").is_file() else None
    category = {i: c for i, c in tax["assignments"].items() if i not in tax["category_not_in_taxonomy"]} if tax else {}

    items = []
    for gid, g in events.items():
        for e in g["events"]:
            j = judgment.get((gid, e["id"]), {})
            ok = j.get("judged") == "True" and not j.get("invalid_fields")
            real = ok and j["real_change"] == "True"
            items.append(dict(
                group=gid, negotiation=g["label"], id=e["id"], track=e["track"], in_template=e["in_template"],
                clause=e["clause"], draft=e["draft"], n_drafts=len(g["drafts"]), event=e["event"],
                stage="first_draft_vs_template" if e["event"] in START else "between_drafts",
                status="real" if real else "not_real" if ok else "invalid" if j.get("judged") == "True" else "unjudged",
                favours=j.get("favours", "") if ok else "", confidence=j.get("confidence", "") if ok else "",
                substantive=(j.get("substantive") == "True") if ok else "",
                change_type=j.get("change_type", ""), category=category.get(f"{gid}:{e['id']}", ""),
                what_changed=j.get("what_changed", ""), reason=j.get("reason", "")))
    write_csv("judged_changes.csv", items)

    real = [r for r in items if r["status"] == "real"]
    by = defaultdict(list)
    for r in items:
        if r["in_template"]:
            by[r["track"]].append(r)
    rows = []
    for tid, rs in sorted(by.items()):
        row = dict(clause_id=tid, clause=rs[0]["clause"])
        for stage, short in (("first_draft_vs_template", "first"), ("between_drafts", "between")):
            sel = [r for r in rs if r["stage"] == stage]
            c = Counter(r["favours"] for r in sel if r["status"] == "real")
            row.update({f"{short}_differences": len(sel), f"{short}_not_real": sum(r["status"] == "not_real" for r in sel),
                        f"{short}_real": sum(c.values()), **{f"{short}_{f}": c.get(f, 0) for f in FAVOURS},
                        f"{short}_negotiations_real": len({r["group"] for r in sel if r["status"] == "real"})})
        rows.append(row)
    write_csv("direction_by_clause.csv", rows)

    categories = tax["categories"] if tax else []
    if categories:
        trows = []
        for cat in categories:
            rs = [r for r in real if r["category"] == cat["category"]]
            c = Counter(r["favours"] for r in rs)
            trows.append(dict(category=cat["category"], definition=cat.get("definition", ""),
                              includes=cat.get("includes", ""), excludes=cat.get("excludes", ""), changes=len(rs),
                              between_drafts=sum(r["stage"] == "between_drafts" for r in rs),
                              **{f: c.get(f, 0) for f in FAVOURS}))
        write_csv("taxonomy.csv", trows)

    for stage in ("first_draft_vs_template", "between_drafts"):
        sel = [r for r in items if r["stage"] == stage]
        c = Counter(r["favours"] for r in sel if r["status"] == "real")
        print(f"  {stage}: {len(sel)} differences, {sum(r['status'] == 'not_real' for r in sel)} not real, "
              + ", ".join(f"{f} {c.get(f, 0)}" for f in FAVOURS))
    meta = dict(direction=run_meta("direction"), taxonomy=run_meta("taxonomy") if categories else None)
    return dict(meta=meta, taxonomy=categories, items=items)


def amendments():
    """Steps 4b and 5b tabulated: writes the two amendment tables, returns the same for the page."""
    src = DATA / "amendment_events.json"
    if not src.is_file():
        return None
    events = json.loads(src.read_text(encoding="utf-8"))
    jf = DATA / "amendment_judgments.csv"
    judgment = {(r["group"], r["id"]): r for r in csv.DictReader(open(jf, encoding="utf-8-sig"))} if jf.is_file() else {}

    def read(gid, i):
        j = judgment.get((gid, i), {})
        ok = j.get("judged") == "True" and not j.get("invalid_fields")
        real = ok and j["real_change"] == "True"
        return dict(status="real" if real else "not_real" if ok else "invalid" if j.get("judged") == "True" else "unjudged",
                    area=j.get("area", "") if ok else "", favours=j.get("favours", "") if ok else "",
                    confidence=j.get("confidence", "") if ok else "",
                    substantive=(j.get("substantive") == "True") if ok else "",
                    what_changed=j.get("what_changed", ""), reason=j.get("reason", ""))

    groups, provisions, changes = [], [], []
    for gid, g in events.items():
        n = len(g["drafts"])
        groups.append(dict(group=gid, negotiation=g["label"], title=g["title"], n_drafts=n,
                           dates=[d["date"] for d in g["drafts"] if d["date"] > "0001"],
                           attachments=g["attachments"]))
        for p in g["provisions"]:
            provisions.append(dict(
                group=gid, negotiation=g["label"], n_drafts=n, id=p["id"], provision=p["label"], names=p["target"],
                action_by_pattern=p["action"], words=p["words"], in_first_draft=p["in_first_draft"],
                drafts_changing_it=p["drafts_changing_it"], edits_between_drafts=p["edits_between_drafts"],
                **read(gid, p["id"]), text=p["text"]))
        for e in g["events"]:
            changes.append(dict(
                group=gid, negotiation=g["label"], n_drafts=n, id=e["id"], part_kind=e["kind"], part=e["part"],
                names=e["target"] if e["kind"] == "provision" else "", draft=e["draft"], event=e["event"],
                edits=e["edits"], places=e["places"], words=e["words"], **read(gid, e["id"]),
                before=e["before"] if e["marked"] is None else None,
                after=e["after"] if e["marked"] is None else None, marked=e["marked"]))
    write_csv("amendment_provisions.csv", [{**r, "text": r["text"][:300]} for r in provisions])
    if changes:
        write_csv("amendment_changes.csv", [{k: v for k, v in r.items() if k not in ("before", "after", "marked")}
                                            for r in changes])
    for name, rows, fav in (("provisions", provisions, FAVOURS + ["unclear"]), ("changes between drafts", changes, FAVOURS)):
        c = Counter(r["favours"] for r in rows if r["status"] == "real")
        print(f"  amendments, {name}: {len(rows)}, {sum(r['status'] == 'not_real' for r in rows)} not real, "
              + ", ".join(f"{f} {c.get(f, 0)}" for f in fav)
              + (f", NOT JUDGED {sum(r['status'] in ('unjudged', 'invalid') for r in rows)}"
                 if any(r["status"] in ("unjudged", "invalid") for r in rows) else ""))
    return dict(meta=run_meta("amendments") if judgment else None, groups=groups, provisions=provisions, changes=changes)


def main():
    data = json.loads((DATA / "report_data.json").read_text(encoding="utf-8"))
    for g in data["groups"].values():            # text of added clauses is shown from data["added"] only
        for t in g["tracks"].values():
            for s in t["states"]:
                s.pop("text", None)
        g["tracks"] = {k: v for k, v in g["tracks"].items() if v["template"]}
    j = judged()
    if j:
        data["judged"] = j
    a = amendments()
    if a:
        data["amendments"] = a
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    (OUT / "report.html").write_text(PAGE.replace("__DATA__", blob), encoding="utf-8")
    print(f"report.html {len(blob) / 1e6:.1f} MB of data" + ("" if j else " (no model judgments yet)"))


if __name__ == "__main__":
    main()
