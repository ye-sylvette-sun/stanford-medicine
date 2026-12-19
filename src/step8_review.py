"""Step 8 — what a person reviews: one simple page and one spreadsheet.

No model here. The page shows, for each negotiation built on a template, its drafts and
every change from one to the next (the first draft is compared with the template), with
the differences highlighted and the model's reading of each change beside it: real or
not, which side is better off, what kind of change. The readings are those of steps 5
and 6, taken from output/tables/judged_changes.csv as they are.

The highlighting is a word-level comparison of the two wordings, made here for display.

Writes:
  output/review.html                 the page; loads nothing from the network
  output/files_and_templates.xlsx    every negotiation with its template, every file with its negotiation
"""
import csv
import difflib
import html
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, LLM_LOGS, OUT, TABLES
from container import run_meta

FAVOURS = ["counterparty", "stanford", "neutral", "mixed"]
FAV_LABEL = {"counterparty": "Counterparty better off", "stanford": "Stanford better off",
             "neutral": "Neither side", "mixed": "Both ways"}
FAV_SHORT = {"counterparty": "Counterparty", "stanford": "Stanford", "neutral": "Neither", "mixed": "Both ways"}
EVENT = {"first_draft_differs_from_template": "differs from the template",
         "clause_in_first_draft_not_in_template": "not in the template",
         "clause_changed": "changed", "clause_inserted": "new in this draft", "clause_removed": "removed in this draft"}
KEEP, FOLD_FROM, LONG = 30, 90, 220      # words kept each side of a folded run; fold runs longer than; fold whole texts longer than

esc = html.escape


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# --------------------------------------------------------------------------
# Highlighting
# --------------------------------------------------------------------------
_TOK = re.compile(r"\s+|\w+|[^\w\s]")


def toks(s):
    """[(whitespace before, token)]"""
    out, ws = [], ""
    for t in _TOK.findall(s or ""):
        if t.isspace():
            ws += t
        else:
            out.append((ws, t)); ws = ""
    return out


def text(run):
    """A run of tokens as HTML text. The first token's leading whitespace is returned apart."""
    if not run:
        return "", ""
    lead = run[0][0]
    return lead, esc(run[0][1] + "".join(ws + t for ws, t in run[1:]))


def fold(run):
    """Unchanged text; a long run keeps its two ends and hides the middle behind a click."""
    if len(run) <= FOLD_FROM:
        lead, body = text(run)
        return esc(lead) + body
    a, mid, b = run[:KEEP], run[KEEP:-KEEP], run[-KEEP:]
    la, ta = text(a); lm, tm = text(mid); lb, tb = text(b)
    return (f'{esc(la)}{ta}<span class="skip" onclick="this.classList.add(\'open\')">'
            f'<span class="skl"> … {len(mid)} unchanged words … </span><span class="skt">{esc(lm)}{tm}</span></span>{esc(lb)}{tb}')


def whole(s, cls):
    """A clause with nothing to compare it with: all of it added, or all of it removed."""
    run = toks(s)
    if len(run) <= LONG:
        lead, body = text(run)
        return f'<{cls}>{body}</{cls}>'
    la, ta = text(run[:LONG]); lb, tb = text(run[LONG:])
    return (f'<{cls}>{ta}</{cls}><span class="skip" onclick="this.classList.add(\'open\')">'
            f'<span class="skl"> … {len(run) - LONG} more words … </span><span class="skt">{esc(lb)}<{cls}>{tb}</{cls}></span></span>')


def highlight(before, after):
    if before is None:
        return whole(after, "ins")
    if after is None:
        return whole(before, "del")
    A, B = toks(before), toks(after)
    ops = difflib.SequenceMatcher(None, [t for _, t in A], [t for _, t in B], autojunk=False).get_opcodes()
    # An unchanged word or two between two changes reads better as part of one change.
    merged = []
    for k, (op, i1, i2, j1, j2) in enumerate(ops):
        small = op == "equal" and i2 - i1 <= 2 and 0 < k < len(ops) - 1
        if merged and (op != "equal" or small) and merged[-1][0] != "equal":
            merged[-1] = ("replace", merged[-1][1], i2, merged[-1][3], j2)
        elif small:
            merged.append(("replace", i1, i2, j1, j2))
        else:
            merged.append((op, i1, i2, j1, j2))
    out = []
    for op, i1, i2, j1, j2 in merged:
        if op == "equal":
            out.append(fold(B[j1:j2]))
            continue
        if i2 > i1:
            lead, body = text(A[i1:i2])
            out.append(f"{esc(lead)}<del>{body}</del>")
        if j2 > j1:
            lead, body = text(B[j1:j2])
            out.append(f"{esc(lead) or (' ' if i2 > i1 else '')}<ins>{body}</ins>")
    return "".join(out)


# --------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------
CSS = """
:root{color-scheme:light;--ink:#1c1c1c;--ink2:#5a5a5a;--ink3:#8a8a8a;--line:#e3e3e3;--surface:#fff;--page:#f6f6f4;
--ins:#d8f0de;--insl:#1d7a3a;--del:#fbdfdc;--c-counterparty:#ec4647;--c-stanford:#257de0;--c-neutral:#c4c4c4;--c-mixed:#7d7d7d}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1060px;margin:0 auto;padding:24px 20px 80px}
h1{font-size:22px;margin:0 0 6px}
h2{font-size:17px;margin:34px 0 8px}
h3{font-size:14.5px;margin:0}
p{margin:6px 0}
.sub{color:var(--ink2);max-width:860px}
.small{font-size:12.5px}.muted{color:var(--ink2)}
.card{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin:10px 0}
.tiles{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:9px 14px;min-width:120px}
.tile b{display:block;font-size:22px;line-height:1.2}
.tile span{font-size:12.5px;color:var(--ink2)}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600;color:var(--ink2);font-size:12px}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
tr:last-child td{border-bottom:0}
tr.total td{font-weight:600;border-top:1px solid var(--ink3)}
.bar{display:flex;gap:2px;height:12px;min-width:150px;width:100%}
.bar i{display:block;height:12px;border-radius:2px}
.dot{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px;vertical-align:baseline}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12.5px;color:var(--ink2);margin:6px 0}
.counterparty{background:var(--c-counterparty)}.stanford{background:var(--c-stanford)}.neutral{background:var(--c-neutral)}.mixed{background:var(--c-mixed)}
.tabs{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0 0}
.tabs button{font:inherit;font-size:13px;padding:6px 11px;border:1px solid var(--line);background:var(--surface);border-radius:6px;cursor:pointer;color:var(--ink)}
.tabs button[aria-selected=true]{background:var(--ink);color:#fff;border-color:var(--ink)}
.tabs button small{opacity:.7;margin-left:4px}
.filters{position:sticky;top:0;z-index:3;background:var(--page);padding:8px 0;margin:8px 0 0;display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center;font-size:13px;border-bottom:1px solid var(--line)}
.filters select{font:inherit;font-size:13px;padding:3px 6px}
.filters label{cursor:pointer}
.neg{display:none}.neg.on{display:block}
.step{margin:22px 0 0}
.step>h3{padding:7px 0;border-bottom:2px solid var(--ink)}
.step>h3 small{font-weight:400;color:var(--ink2);margin-left:8px}
.chg{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:10px 14px;margin:10px 0}
.chg.notreal{background:#fbfbfa}
.chg header{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline}
.chg header b{font-size:14.5px}
.cid{font:12px ui-monospace,Consolas,monospace;color:var(--ink3)}
.ev{font-size:12.5px;color:var(--ink2)}
.read{display:flex;flex-wrap:wrap;gap:6px;margin:7px 0 4px;align-items:center}
.pill{font-size:12.5px;border:1px solid var(--line);border-radius:999px;padding:1px 9px;background:#fff;white-space:nowrap}
.pill.fav{font-weight:600;border-color:var(--ink3)}
.pill.no{color:var(--ink2);border-style:dashed}
.what{margin:4px 0}
.why{color:var(--ink2)}
.diff{font-family:Georgia,"Times New Roman",serif;font-size:13.5px;line-height:1.55;background:#fafafa;border:1px solid var(--line);border-radius:6px;padding:8px 11px;margin:7px 0 2px;white-space:pre-wrap;overflow-wrap:anywhere}
ins{background:var(--ins);color:#0f4f25;text-decoration:underline;text-decoration-color:var(--insl);text-underline-offset:2px}
del{background:var(--del);color:#7d1a14;text-decoration:line-through}
.skip .skt{display:none}.skip.open .skt{display:inline}.skip.open .skl{display:none}
.skl{font-family:system-ui,sans-serif;font-size:12px;color:#2a5db0;background:#eef3fb;border-radius:3px;padding:0 4px;cursor:pointer;white-space:nowrap}
.empty{color:var(--ink2);font-size:13px;padding:8px 0}
.ai{font:500 11px system-ui,sans-serif;border:1px solid #7a5cc0;color:#5a3ea6;border-radius:3px;padding:0 5px;margin-left:8px;vertical-align:middle;white-space:nowrap}
[hidden]{display:none!important}
@media print{.filters,.tabs{display:none}.neg{display:block}.skip .skt{display:inline}.skip .skl{display:none}}
"""

JS = """
const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
function show(g){$$('.neg').forEach(n=>n.classList.toggle('on',n.id==='neg-'+g));
 $$('.tabs button').forEach(b=>b.setAttribute('aria-selected',b.dataset.g===g));apply()}
function apply(){const fav=$('#f-fav').value,nr=$('#f-notreal').checked,sub=$('#f-sub').checked;
 $$('.chg').forEach(c=>{const real=c.dataset.real==='1';
  c.hidden=(!real&&!nr)||(fav&&c.dataset.fav!==fav)||(sub&&c.dataset.sub!=='1')});
 $$('.step').forEach(s=>{const all=[...s.querySelectorAll('.chg')],vis=all.filter(c=>!c.hidden).length;
  s.querySelector('.shown').textContent=vis===all.length?'':'showing '+vis+' of '+all.length;
  s.querySelector('.empty').hidden=vis>0})}
$$('.tabs button').forEach(b=>b.onclick=()=>show(b.dataset.g));
$$('a[data-g]').forEach(a=>a.onclick=e=>{e.preventDefault();show(a.dataset.g);$('#changes').scrollIntoView()});
['#f-fav','#f-notreal','#f-sub'].forEach(s=>$(s).onchange=apply);
function go(){const m=location.hash.match(/^#(G\\d+)-/);if(m){show(m[1]);const el=document.getElementById(location.hash.slice(1));
 if(el){if(el.hidden){$('#f-notreal').checked=true;$('#f-fav').value='';$('#f-sub').checked=false;apply()}el.scrollIntoView()}}}
show($('.tabs button').dataset.g);go();window.onhashchange=go;
"""


def counts(rows):
    real = [r for r in rows if r["status"] == "real"]
    c = Counter(r["favours"] for r in real)
    return dict(n=len(rows), notreal=len(rows) - len(real), real=len(real), **{f: c.get(f, 0) for f in FAVOURS})


def bar(c):
    if not c["real"]:
        return ""
    segs = "".join(f'<i class="{f}" style="flex:{c[f]}" title="{esc(FAV_LABEL[f])}: {c[f]}"></i>' for f in FAVOURS if c[f])
    return f'<div class="bar" role="img" aria-label="{", ".join(f"{FAV_SHORT[f]} {c[f]}" for f in FAVOURS)}">{segs}</div>'


def count_cells(c):
    return (f'<td class="n">{c["n"]}</td><td class="n">{c["notreal"]}</td><td class="n">{c["real"]}</td>'
            + "".join(f'<td class="n">{c[f]}</td>' for f in FAVOURS) + f'<td style="width:190px">{bar(c)}</td>')


COUNT_HEAD = ('<th class="n">Differences</th><th class="n">Not a real change</th><th class="n">Real changes</th>'
              + "".join(f'<th class="n">{esc(FAV_SHORT[f])}</th>' for f in FAVOURS) + "<th>Real changes by side</th>")


def change_card(gid, e, j):
    real = j["status"] == "real"
    cid = f"{gid}-{e['id']}"
    head = (f'<header><b>{esc(e["clause"])}</b><span class="ev">{esc(EVENT[e["event"]])}'
            + (f' · under {esc(e["under_article"].title())}' if e.get("under_article") else "")
            + f'</span><a class="cid" href="#{cid}">{gid} · {esc(e["id"])}</a></header>')
    if real:
        pills = (f'<span class="pill fav"><span class="dot {j["favours"]}"></span>{esc(FAV_LABEL[j["favours"]])}</span>'
                 f'<span class="pill">Kind: {esc(j["category"] or j["change_type"])}</span>'
                 f'<span class="pill">{"Substantive" if j["substantive"] == "True" else "Not substantive"}</span>'
                 f'<span class="pill">Confidence: {esc(j["confidence"])}</span>')
    else:
        pills = '<span class="pill no">Not a real change (anonymisation or layout only)</span>'
    reading = (f'<div class="read">{pills}</div><p class="what"><b>What changed:</b> {esc(j["what_changed"])}'
               + (f' <span class="why"><b>Why:</b> {esc(j["reason"])}</span>' if j["reason"] else "") + "</p>")
    return (f'<article class="chg{"" if real else " notreal"}" id="{cid}" data-real="{int(real)}" data-fav="{j["favours"] if real else ""}" '
            f'data-sub="{int(real and j["substantive"] == "True")}">{head}{reading}'
            f'<div class="diff">{highlight(e["before"], e["after"])}</div></article>')


def page(events, judged, meta, stamp):
    J = {(r["group"], r["id"]): r for r in judged}
    gids = list(events)
    year = lambda g: (events[g]["drafts"][0]["date"] or "")[:4]
    name = lambda g: events[g]["label"] + (f" ({year(g)})" if year(g) > "0001" else "")
    total = counts(judged)

    tiles = [(len(gids), "negotiations"), (sum(len(events[g]["drafts"]) for g in gids), "unique drafts"),
             (total["n"], "differences found by code"), (total["notreal"], "not a real change"),
             (total["real"], "real changes")] + [(total[f], FAV_LABEL[f]) for f in FAVOURS]
    templates = sorted({events[g]["template"].rsplit(".", 1)[0] for g in gids})
    h = [f'<h1>{len(gids)} negotiated agreements: every change, with the model’s reading</h1>',
         f'<p class="sub">Each agreement is built on the “{esc(", ".join(templates))}” template. Code compared the first draft with the template '
         'and every later draft with the one before it, clause by clause. A model then read each difference and said whether it is a real '
         'change, which side is better off after it, and what kind of change it is. The page is for checking those readings.</p>',
         f'<p class="sub small">Readings: {esc(", ".join(meta["models"]) or "no model run found")}, effort {esc(", ".join(meta["effort"]))}, '
         f'one clean Claude Code session per negotiation, run {esc(stamp)}. One model, one pass, not checked by a lawyer. '
         'The files do not record which side wrote a draft, so “better off” describes the effect of a change, not who asked for it.</p>',
         '<div class="tiles">' + "".join(f'<div class="tile"><b>{n}</b><span>{esc(t)}</span></div>' for n, t in tiles) + "</div>"]

    legend = '<div class="legend">' + "".join(f'<span><span class="dot {f}"></span>{esc(FAV_LABEL[f])}</span>' for f in FAVOURS) + "</div>"
    h.append('<h2>The numbers<span class="ai">judged by a model</span></h2>' + legend)
    rows = [("First draft against the template", [r for r in judged if r["stage"] == "first_draft_vs_template"]),
            ("From one draft to the next", [r for r in judged if r["stage"] == "between_drafts"])]
    h.append('<div class="card"><table><tr><th>Comparison</th>' + COUNT_HEAD + "</tr>"
             + "".join(f"<tr><td>{esc(a)}</td>{count_cells(counts(b))}</tr>" for a, b in rows)
             + f'<tr class="total"><td>All</td>{count_cells(total)}</tr></table></div>')
    h.append('<div class="card"><table><tr><th>Negotiation</th><th class="n">Drafts</th>' + COUNT_HEAD + "</tr>"
             + "".join(f'<tr><td><a href="#changes" data-g="{g}">{esc(name(g))}</a>'
                       + (' <span class="small muted">partial template match</span>' if events[g]["strength"] == "partial" else "")
                       + f'</td><td class="n">{len(events[g]["drafts"])}</td>{count_cells(counts([r for r in judged if r["group"] == g]))}</tr>'
                       for g in gids) + "</table></div>")
    cats = Counter(r["category"] for r in judged if r["status"] == "real" and r["category"])
    if cats:
        h.append('<div class="card"><table><tr><th>Kind of change (real changes only)</th><th class="n">Changes</th>'
                 + "".join(f'<th class="n">{esc(FAV_SHORT[f])}</th>' for f in FAVOURS) + "<th>By side</th></tr>")
        for cat, n in cats.most_common():
            c = counts([r for r in judged if r["status"] == "real" and r["category"] == cat])
            h.append(f'<tr><td>{esc(cat)}</td><td class="n">{n}</td>' + "".join(f'<td class="n">{c[f]}</td>' for f in FAVOURS)
                     + f'<td style="width:190px">{bar(c)}</td></tr>')
        h.append('</table><p class="small muted">The kinds were made up by the model from these changes in one session; '
                 'another run can cut them differently.</p></div>')

    h.append('<h2 id="changes">The changes, negotiation by negotiation</h2>'
             '<p class="sub small">In the text, <ins>green underlined</ins> is added and <del>red struck through</del> is removed. '
             'Long unchanged stretches are folded; click one to open it. Each change has an id (top right) you can use to refer to it.</p>')
    h.append('<div class="tabs" role="tablist">' + "".join(
        f'<button role="tab" data-g="{g}">{esc(name(g))}<small>{g}</small></button>' for g in gids) + "</div>")
    h.append('<div class="filters"><label>Side: <select id="f-fav"><option value="">all</option>'
             + "".join(f'<option value="{f}">{esc(FAV_LABEL[f])}</option>' for f in FAVOURS) + "</select></label>"
             '<label><input type="checkbox" id="f-sub"> only substantive changes</label>'
             f'<label><input type="checkbox" id="f-notreal"> also show the {total["notreal"]} differences the model called not real</label></div>')

    for g in gids:
        G = events[g]
        drafts = G["drafts"]
        date = lambda d: d["date"] if d["date"] > "0001" else "undated"
        h.append(f'<section class="neg" id="neg-{g}"><div class="card"><h3>{esc(name(g))} <span class="small muted">{g} · {esc(G["title"])}</span></h3>'
                 '<table><tr><th>Draft</th><th>Date</th><th>File</th><th class="n">Differences from the one before</th></tr>'
                 + "".join(f'<tr><td>Draft {d["draft"]}</td><td>{esc(date(d))}</td><td>{esc(d["file"])}</td>'
                           f'<td class="n">{sum(1 for e in G["events"] if e["draft"] == d["draft"])}'
                           f'{" (from the template)" if d["draft"] == 1 else ""}</td></tr>' for d in drafts)
                 + "</table></div>")
        for d in drafts:
            evs = [e for e in G["events"] if e["draft"] == d["draft"]]
            title = (f'Template → Draft 1 <small>{esc(date(d))}</small>' if d["draft"] == 1 else
                     f'Draft {d["draft"] - 1} → Draft {d["draft"]} <small>{esc(date(drafts[d["draft"] - 2]))} → {esc(date(d))}</small>')
            c = counts([J[(g, e["id"])] for e in evs])
            h.append(f'<div class="step"><h3>{title}<small>{c["n"]} differences, {c["real"]} real'
                     + (": " + ", ".join(f"{FAV_SHORT[f]} {c[f]}" for f in FAVOURS if c[f]) if c["real"] else "")
                     + '</small><small class="shown"></small></h3>'
                     + ('<p class="empty">No difference between these two drafts in the title, opening paragraphs or main body.</p>' if not evs
                        else '<p class="empty" hidden>No change here matches the selection above.</p>')
                     + "".join(change_card(g, e, J[(g, e["id"])]) for e in evs) + "</div>")
        h.append("</section>")

    return ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>Review: changes and the model’s reading</title><style>{CSS}</style></head><body><main>"
            + "\n".join(h) + f"</main><script>{JS}</script></body></html>\n")


# --------------------------------------------------------------------------
# The spreadsheet
# --------------------------------------------------------------------------
def workbook():
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    inv = read_csv(TABLES / "inventory.csv")
    gt = json.loads((DATA / "group_templates.json").read_text(encoding="utf-8"))
    groups = json.loads((DATA / "groups.json").read_text(encoding="utf-8"))
    rank = {"match": 0, "partial": 1, "none": 2}
    gids = sorted(gt, key=lambda g: (rank[gt[g]["strength"]], g))

    def template(g):
        t = gt[g]
        if t["strength"] == "none":
            return "no template"
        return t["template"].rsplit(".", 1)[0] + (" (partial match)" if t["strength"] == "partial" else "")

    def dates(g):
        d = sorted({r["date"] for r in inv if r["group"] == g and r["date"] > "0001"})
        return (d[0], d[-1]) if d else ("", "")

    wb = Workbook()
    ws = wb.active
    ws.title = "Negotiations"
    ws.append(["ID", "Negotiation (label made from the file names)", "Document title", "Type", "Files", "Unique drafts",
               "First date", "Last date", "Template"])
    for g in gids:
        t = gt[g]
        typ = t["type"] + (f" ({groups[g]['ordinal']})" if groups[g].get("ordinal") else "")
        ws.append([g, t["label"], groups[g].get("title", ""), typ, int(t["n_files"]), int(t["n_versions"]), *dates(g), template(g)])

    wf = wb.create_sheet("Files")
    wf.append(["ID", "Negotiation", "Template", "Draft no.", "Date in file name", "File", "Same draft as (copy)"])
    for g in gids:
        rows = sorted((r for r in inv if r["group"] == g),
                      key=lambda r: (int(r["version_order"]), r["is_representative"] != "True", r["file"]))
        for r in rows:
            d = r["date"] if r["date"] > "0001" else (r["date"][5:] + " (year unknown)" if r["date"] else "")
            wf.append([g, gt[g]["label"], template(g), int(r["version_order"]), d, r["file"], r["duplicate_of"]])

    wn = wb.create_sheet("How to read")
    for line in [
        "All of this is produced by code. No language model was used for grouping or template matching.",
        "",
        "Negotiation: files of the same type (agreement / n-th amendment / statement of work, read from the title) that share at "
        "least half of their deal-specific paragraphs. A group whose dated files are more than a year apart is split.",
        "Unique draft: files with the same 'Draft no.' in one negotiation are copies of one draft (anonymised more than once). "
        "'Same draft as' names the copy that was used.",
        "Draft order: the last date in the file name; V1.2 before V1.3; a file with no date is placed where it adds the least change.",
        "Template: each draft is compared with every template by the 3-word sequences they share. A negotiation gets a template when "
        "enough of the template is found in the draft and enough of the draft's main body is found in the template; "
        "'partial match' means about half of that; otherwise 'no template'.",
    ]:
        wn.append([line])
    wn.column_dimensions["A"].width = 150
    for c in wn["A"]:
        c.alignment = Alignment(wrap_text=True, vertical="top")

    fill = PatternFill("solid", fgColor="E8EEF7")
    for sh, widths in ((ws, [6, 46, 46, 20, 7, 9, 12, 12, 42]), (wf, [6, 40, 42, 9, 20, 80, 80])):
        for i, w in enumerate(widths, 1):
            sh.column_dimensions[get_column_letter(i)].width = w
        for c in sh[1]:
            c.font = Font(bold=True); c.fill = fill; c.alignment = Alignment(wrap_text=True, vertical="top")
        sh.freeze_panes = "C2"
        sh.auto_filter.ref = sh.dimensions
    return wb, len(gids), wf.max_row - 1


def main():
    wb, n_neg, n_files = workbook()
    try:
        wb.save(OUT / "files_and_templates.xlsx")
        print(f"files_and_templates.xlsx: {n_neg} negotiations, {n_files} files")
    except PermissionError:
        print("files_and_templates.xlsx is open in another program; close it and run this step again")

    judged_path = TABLES / "judged_changes.csv"
    if not judged_path.is_file():
        print("no judged changes yet (steps 5 and 7); review.html not written")
        return
    events = json.loads((DATA / "change_events.json").read_text(encoding="utf-8"))
    judged = read_csv(judged_path)
    have = {(r["group"], r["id"]) for r in judged}
    missing = [(g, e["id"]) for g in events for e in events[g]["events"] if (g, e["id"]) not in have]
    if missing or len(have) != sum(len(G["events"]) for G in events.values()):
        sys.exit(f"judged_changes.csv does not cover change_events.json ({len(missing)} changes without a judgment); run steps 5 and 7 first")
    unjudged = [r for r in judged if r["status"] not in ("real", "not_real")]
    if unjudged:
        sys.exit(f"{len(unjudged)} changes have no valid judgment; run step 5 again")
    stamps = sorted(p.stem.replace("run_manifest_", "") for p in (LLM_LOGS / "direction").glob("run_manifest_*.json"))
    stamp = f"{stamps[-1][:4]}-{stamps[-1][4:6]}-{stamps[-1][6:8]}" if stamps else "date unknown"
    (OUT / "review.html").write_text(page(events, judged, run_meta("direction"), stamp), encoding="utf-8", newline="\n")
    c = counts(judged)
    print(f"review.html: {len(events)} negotiations, {c['n']} differences, {c['notreal']} not real, "
          + ", ".join(f"{f} {c[f]}" for f in FAVOURS))


if __name__ == "__main__":
    main()
