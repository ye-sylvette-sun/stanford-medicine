"""Step 4b — the amendments: their provisions, what each changes in the agreement, and what moved between drafts.

No model. An amendment has no template; its own layout is the structure:

  front        title, the parties paragraph, each WHEREAS recital, the THEREFORE paragraph
  provision    each numbered paragraph between THEREFORE and the signature block, with the
               text that follows it (a restated section, a table) up to the next number
  attachment   each exhibit attached after the signature block

A unit is followed from draft to draft by the section or exhibit it names
("Section 8.14 of the Agreement …") and by its wording; one that matches none before
it is new. Each provision's target and action are read from its lead sentence by
pattern; what the provision is about is left to step 5b.

Differences between drafts are counted with the same rules as for the agreements
(common.classify: anonymisation, filled-in blanks, renamed terms, case and punctuation
are not counted), on the same pair of copies step 4 chose for the two drafts (the pair
with the fewest differences). One unit that differs between two consecutive drafts is
one change, however many edits it holds: a recital, a provision, or a whole attachment.
An attachment is followed by its exhibit letter, so that one the anonymiser blanked in
a later draft is still the same attachment (and the blanking is not counted).

Writes output/intermediate/amendment_events.json: every provision of the last draft and
every change between drafts, in full. It is the input to step 5b and to the report.
"""
import csv
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CONTRACTS, DATA, TABLES, classify, diff, is_word, masked, norm, tokens
from docx_text import read_paragraphs
from step3_clauses import BLANK_PAGE, EXHIBIT, LEVEL, sim
from step4_stats import PB, compact, marked, measure, relabel_renames, unit_ops

MIN_SIM = 0.5            # same unit in the next draft: wording at least this similar …
MIN_SIM_SAME_TARGET = 0.2   # … or this similar when both name the same section or exhibit
BIG_BLOCK = 30_000       # characters; a longer run of changed paragraphs is one replacement
LONG_TEXT = 600          # words; a longer unit is shown cut
SHOWN = 1500             # words of marked changes shown for one attachment; the rest is counted, not shown
TARGET = re.compile(r"\b(Sections?|Exhibits?|Articles?|Attachments?|Schedules?)\s+((?:[A-Z]{1,2}\d*|\d+)(?:[.\-]\d+)*)")
IN_EXHIBIT = re.compile(r"\bof\s+(Exhibit\s+[A-Z0-9]{1,3}(?:-\d+)?)\b")
ACTIONS = [("extended", r"\bis (extended|renewed)\b"),
           ("replaced", r"replac|amended and restated|restated in its entirety"),
           ("added", r"\badd(?:ed|ing|s)?\b"),
           ("deleted", r"\bdeleted\b|\bremoved\b|\bterminated\b|\bno longer\b"),
           ("amended", r"\bamended\b|\bmodified\b|\bchanged?\b")]
STANDARD = re.compile(r"^(All capitalized terms|Except as (expressly )?amended)", re.I)


def numbered(p):
    return p.num_id not in (None, 0, "0") and str(p.ilvl or 0) == "0" and p.style not in LEVEL and not p.in_table


def target_of(text):
    """(what the lead sentence names in the agreement, what it does to it), by pattern; '' when none.

    Only the lead sentence is read: the text that follows is the new wording, which names other sections.
    """
    lead = re.split(r"(?<=[a-z\)\"”])[.:](\s|$)", text.split("\n")[0], maxsplit=1)[0]
    if STANDARD.match(lead):
        return "", ""
    m = TARGET.search(lead)
    target = f"{m.group(1).rstrip('s').title()} {m.group(2).rstrip('.')}" if m else \
        ("Term" if re.search(r"\bterm of (this|the) agreement\b", lead, re.I) else "")
    x = IN_EXHIBIT.search(lead)
    if m and x and m.group(1).lower().startswith("section"):
        target = f"{x.group(1)}, {target}"
    action = next((a for a, pat in ACTIONS if re.search(pat, lead, re.I)), "")
    return target, action


def segment(path):
    """[dict(kind, label, paras)] for one amendment; None if it has no THEREFORE … IN WITNESS frame."""
    ps = [(p, norm(p.text)) for p in read_paragraphs(path)]
    ps = [(p, t) for p, t in ps if t and not BLANK_PAGE.match(t)]
    th = next((i for i, (_, t) in enumerate(ps) if re.match(r"^(NOW,?\s*)?THEREFORE", t)), None)
    sg = next((i for i, (_, t) in enumerate(ps) if t.upper().startswith("IN WITNESS WHEREOF")), None)
    if th is None or sg is None or sg < th:
        return None
    units = []
    title = [t for _, t in ps[:th] if len(t.split()) < 8]
    first_long = next(i for i, (_, t) in enumerate(ps) if len(t.split()) >= 8)
    units.append(dict(kind="title", label="Title", paras=[t for _, t in ps[:first_long]] or title[:1]))
    for i, (p, t) in enumerate(ps[first_long:th + 1]):
        kind = "parties" if i == 0 else "recital"
        units.append(dict(kind=kind, label="Parties" if i == 0 else "Recital", paras=[t]))

    body = ps[th + 1:sg]
    starts = [i for i, (p, _) in enumerate(body) if numbered(p)]
    if not starts:                       # numbers typed by hand: accept 1., 2., 3. … in sequence
        want = 1
        for i, (p, t) in enumerate(body):
            m = re.match(r"^(\d{1,2})\.\s+\S", t)
            if m and int(m.group(1)) == want and not p.in_table:
                starts.append(i)
                want += 1
    if starts and starts[0] > 0:
        units.append(dict(kind="provision", label="(before the first numbered provision)",
                          paras=[t for _, t in body[:starts[0]]]))
    for n, i in enumerate(starts):
        j = starts[n + 1] if n + 1 < len(starts) else len(body)
        units.append(dict(kind="provision", label=f"Provision {n + 1}", paras=[t for _, t in body[i:j]]))
    if not starts and body:
        units.append(dict(kind="provision", label="Provisions (not numbered)", paras=[t for _, t in body]))

    cur = None
    for p, t in ps[sg:]:
        if not p.in_table and EXHIBIT.match(t) and len(t.split()) <= 12:
            cur = dict(kind="attachment", label=t[:60], paras=[t],
                       exhibit="Exhibit " + EXHIBIT.match(t).group(0).split()[-1].upper())
            units.append(cur)
        elif cur is not None:            # before the first exhibit: the signature block
            cur["paras"].append(t)
    for u in units:
        u["target"], u["action"] = target_of(u["paras"][0]) if u["kind"] == "provision" else (u.get("exhibit", ""), "")
        u["toks"] = tokens(masked("\n".join(u["paras"])))
    return units


def align(versions):
    """Follow units through the drafts. Returns tracks: [dict(id, kind, states=[unit or None per draft])]."""
    tracks = []
    for k, units in enumerate(versions):
        cands = []
        for ui, u in enumerate(units):
            for ti, tr in enumerate(tracks):
                sc = same_unit(u, next(s for s in reversed(tr["states"]) if s is not None))
                if sc is not None:
                    cands.append((sc, -abs(ui - tr["pos"]), ui, ti))
        used_u, used_t = set(), set()
        for _, _, ui, ti in sorted(cands, reverse=True):
            if ui in used_u or ti in used_t:
                continue
            used_u.add(ui); used_t.add(ti)
            tracks[ti]["states"].append(units[ui]); tracks[ti]["pos"] = ui
        for tr in tracks:
            if len(tr["states"]) <= k:
                tr["states"].append(None)
        for ui, u in enumerate(units):
            if ui not in used_u:
                tracks.append(dict(kind=u["kind"], states=[None] * k + [u], pos=ui))
    for n, tr in enumerate(tracks):
        tr["id"] = f"A{n:03d}"
    return tracks


def same_unit(u, v):
    s = sim(u["toks"], v["toks"])
    same = bool(u["target"]) and u["target"] == v["target"]
    ok = s >= MIN_SIM or (same and (s >= MIN_SIM_SAME_TARGET or u["kind"] == "attachment")) or \
        (u["kind"] in ("title", "parties") and s >= 0.2)
    return s + (0.5 if same else 0) if ok and u["kind"] == v["kind"] else None


def onto(units, rep):
    """Which unit of the draft's representative file each unit of a copy is: {rep index: unit}."""
    cands = sorted(((sc, -abs(i - j), i, j) for i, u in enumerate(units) for j, v in enumerate(rep)
                    for sc in [same_unit(u, v)] if sc is not None), reverse=True)
    got, used = {}, set()
    for _, _, i, j in cands:
        if i not in used and j not in got:
            got[j] = units[i]
            used.add(i)
    return got


def heading_like(t):
    w = t.split()
    return len(w) <= 12 and (t.isupper() or t.endswith(":") or bool(re.match(r"^\d+(\.\d+)*\.?\s+[A-Z]", t)))


def blocks(a_paras, b_paras):
    """Runs of changed paragraphs between two versions of an attachment, each with its token diff."""
    am, bm = [masked(x) for x in a_paras], [masked(x) for x in b_paras]
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, am, bm, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        a, b = f" {PB} ".join(a_paras[i1:i2]), f" {PB} ".join(b_paras[j1:j2])
        if len(a) + len(b) > BIG_BLOCK:      # a rewritten table: too long to diff word by word
            ops = [["replace", tokens(a), tokens(b), classify(tokens(a), tokens(b))]]
        else:
            ops = [list(o) for o in diff(a, b).ops]
        side, at = (b_paras, j1) if j2 > j1 else (a_paras, i1)
        head = next((side[k] for k in range(at - 1, 0, -1) if heading_like(side[k])), "")
        out.append(dict(a=a_paras[i1:i2], b=b_paras[j1:j2], ops=ops, under=head[:120],
                        preceded_by=side[at - 1][:200] if at > 0 else ""))
    return out


def clip(paras):
    """Text of a unit for the reader; a very long one is cut, and says so."""
    text = "\n".join(paras)
    words = text.split()
    if len(words) <= LONG_TEXT:
        return text
    kept, n = [], 0
    for para in paras:
        n += len(para.split())
        kept.append(para)
        if n >= LONG_TEXT:
            break
    return "\n".join(kept) + f"\n[… {len(words) - n} more words not shown …]"


def main():
    groups = json.loads((DATA / "groups.json").read_text(encoding="utf-8"))
    pairs = {(r["from_version"], r["to_version"]): (r["from_file"], r["to_file"])
             for r in csv.DictReader(open(TABLES / "version_changes.csv", encoding="utf-8-sig"))}
    cache = {}

    def seg(name):
        if name not in cache:
            cache[name] = segment(CONTRACTS / name)
        return cache[name]

    events = {}
    for gid, g in groups.items():
        if g["type"] != "amendment":
            continue
        vers = g["versions"]
        reps = [seg(v["representative"]) for v in vers]
        if any(r is None for r in reps):
            print(f"{gid} {g['label']}: no THEREFORE … IN WITNESS frame in some draft; skipped")
            continue
        tracks = align(reps)
        ev = []
        for tr in tracks:
            tr["changes"] = []
        for k in range(1, len(vers)):
            fa, fb = pairs[vers[k - 1]["version"], vers[k]["version"]]
            A, B = onto(seg(fa), reps[k - 1]), onto(seg(fb), reps[k])
            found = []                       # (track, a unit, b unit, ops or blocks)
            for tr in tracks:
                ra, rb = tr["states"][k - 1], tr["states"][k]
                a = A.get(reps[k - 1].index(ra)) if ra is not None else None
                b = B.get(reps[k].index(rb)) if rb is not None else None
                a, b = a or ra, b or rb      # a copy without this unit: use the representative's
                if a is None or b is None:
                    found.append((tr, a, b, None))
                elif tr["kind"] == "attachment":
                    found.append((tr, a, b, blocks(a["paras"], b["paras"])))
                else:
                    found.append((tr, a, b, [dict(a=a["paras"], b=b["paras"], ops=unit_ops(a["paras"], b["paras"]),
                                                  under="", preceded_by="")]))
            relabel_renames([blk["ops"] for *_, bl in found if bl for blk in bl])
            for tr, a, b, bl in found:
                if a is None and b is None:
                    tr["changes"].append(dict(draft=k + 1, state="absent", hunks=0, added=0, deleted=0))
                    continue
                u = b or a
                base = dict(track=tr["id"], kind=tr["kind"], part=u["label"], target=u["target"], draft=k + 1)
                if bl is None:
                    state = "inserted" if a is None else "removed"
                    n = sum(map(is_word, u["toks"]))
                    tr["changes"].append(dict(draft=k + 1, state=state, hunks=1, added=n if b else 0, deleted=n if a else 0))
                    ev.append(dict(id=f"{tr['id']}-d{k + 1}", **base, event=f"{tr['kind']}_{state}",
                                   before=clip(a["paras"]) if a else None, after=clip(b["paras"]) if b else None,
                                   marked=None, edits=1, places=1, words=n))
                else:
                    tot, shown, places, hidden = dict(hunks=0, added=0, deleted=0), [], 0, 0
                    for blk in bl:
                        m = measure(blk["ops"])
                        if not m["hunks"]:
                            continue
                        tot = {x: tot[x] + m[x] for x in tot}
                        places += 1
                        if tr["kind"] != "attachment":
                            continue
                        text = marked(compact(blk["ops"])) if m["added"] + m["deleted"] <= LONG_TEXT else \
                            f"[-{clip(blk['a'])}-]\n{{+{clip(blk['b'])}+}}"
                        if sum(len(x.split()) for x in shown) + len(text.split()) > SHOWN and shown:
                            hidden += 1
                        else:
                            shown.append((f"@ under \"{blk['under']}\": " if blk["under"] else "@ ") + text)
                    tr["changes"].append(dict(draft=k + 1, state="changed" if tot["hunks"] else "same", **tot))
                    if not tot["hunks"]:
                        continue
                    if tr["kind"] == "attachment":
                        if hidden:
                            shown.append(f"[… {hidden} more changed places in this attachment are not shown here …]")
                        ev.append(dict(id=f"{tr['id']}-d{k + 1}", **base, event="attachment_changed", before=None,
                                       after=None, marked="\n".join(shown), edits=tot["hunks"], places=places,
                                       words=tot["added"] + tot["deleted"]))
                    else:
                        ev.append(dict(id=f"{tr['id']}-d{k + 1}", **base, event=f"{tr['kind']}_changed",
                                       before=clip(a["paras"]), after=clip(b["paras"]), marked=marked(bl[0]["ops"]),
                                       edits=tot["hunks"], places=1, words=tot["added"] + tot["deleted"]))

        # ---- the provisions of the last draft: what the amendment does ----
        provisions = []
        for u in reps[-1]:
            if u["kind"] != "provision":
                continue
            tr = next(t for t in tracks if t["states"][-1] is u)
            ch = [c for c in tr["changes"] if c["state"] in ("changed", "inserted")]
            provisions.append(dict(id=f"{tr['id']}-P", track=tr["id"], label=u["label"], target=u["target"],
                                   action=u["action"], text=clip(u["paras"]),
                                   words=len(" ".join(u["paras"]).split()),
                                   in_first_draft=tr["states"][0] is not None,
                                   drafts_changing_it=len(ch), edits_between_drafts=sum(c["hunks"] for c in ch)))
        events[gid] = dict(
            label=g["label"], title=g.get("title", ""),
            drafts=[dict(draft=k + 1, version=v["version"], date=v["date"], file=v["representative"])
                    for k, v in enumerate(vers)],
            attachments=[next(s for s in reversed(tr["states"]) if s)["label"] for tr in tracks if tr["kind"] == "attachment"],
            tracks=[dict(id=tr["id"], kind=tr["kind"], label=next(s for s in reversed(tr["states"]) if s)["label"],
                         target=next(s for s in reversed(tr["states"]) if s)["target"],
                         present=[s is not None for s in tr["states"]], changes=tr["changes"]) for tr in tracks],
            provisions=provisions, events=ev)
        c = Counter("front" if e["kind"] in ("title", "parties", "recital") else e["kind"] for e in ev)
        print(f"{gid} {g['label'][:30]:30s} drafts {len(vers):2d} | provisions in last draft {len(provisions):2d} | "
              f"changes between drafts {len(ev):3d}: front {c['front']}, provisions {c['provision']}, "
              f"attachments {c['attachment']} | edits {sum(e['edits'] for e in ev)}")
    (DATA / "amendment_events.json").write_text(json.dumps(events, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(len(v['provisions']) for v in events.values())} provisions in {len(events)} amendments; "
          f"{sum(len(v['events']) for v in events.values())} changes between drafts")


if __name__ == "__main__":
    main()
