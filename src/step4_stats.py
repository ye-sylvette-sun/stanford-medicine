"""Step 4 — what changed, clause by clause, and the three counts per template clause.

No model. Two comparisons are kept apart throughout:

  against the template   each draft's wording of a clause vs the template's wording
                         (what the drafter did before or while negotiating)
  between drafts         each unique draft vs the unique draft before it in the same
                         negotiation (what moved during the negotiation we can see)

A difference counts only if it is a change of words (`text`). Not counted: redaction
tokens and known anonymiser substitutions, filled-in template blanks, punctuation, and
a renamed term — the same short substitution made five or more times across one
document (Vendor→Contractor, SOW→Task Order).

When a draft exists in several anonymised copies, the pair of copies with the fewest
differences is compared, so that two anonymisation styles are not read as edits.

For each template clause, between drafts:
  edits                 changed spans of text, summed over all drafts
  documents             unique drafts that changed the clause relative to the draft before
  negotiations          negotiations in which at least one draft did
  toward / away         of those drafts, how many left the clause with fewer / more words
                        different from the template than the draft before. The template is
                        Stanford's own paper, so this is a mechanical hint at direction; it
                        is not a judgement of whom a change favours.

Writes output/tables/clause_versions.csv, clause_stats.csv, added_clauses.csv and
version_changes.csv, and output/intermediate/report_data.json and change_events.json
(every change in full, the input to step 5).
"""
import csv
import difflib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CONTRACTS, DATA, TABLES, diff, doc_hunks, is_word, masked, norm, ratio, tokens
from docx_text import read_paragraphs

TERM_SUB_MIN = 5          # the same short substitution this many times in one comparison is a rename
TERM_SUB_MAX_TOKENS = 3
OPTIONAL_ABSENT = 0.3     # an optional template paragraph with no draft paragraph this similar was not used
BIG = 2000                # tokens; larger blocks are diffed with difflib's speed heuristic
PB = "\u00b6"             # paragraph break marker inside a clause


def unit_ops(a_paras, b_paras):
    """Token-level edit script between two versions of a clause: [[tag, a, b, kind], …]."""
    am, bm = [masked(p) for p in a_paras], [masked(p) for p in b_paras]
    if am == bm:
        return []
    ops = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, am, bm, autojunk=False).get_opcodes():
        a, b = f" {PB} ".join(a_paras[i1:i2]), f" {PB} ".join(b_paras[j1:j2])
        if ops:
            ops.append(["equal", [PB], [PB], ""])
        if tag == "equal":
            ops.append(["equal", tokens(a), tokens(b), ""])
        elif len(a) + len(b) > BIG * 6:
            ta, tb = tokens(a), tokens(b)
            for t2, x1, x2, y1, y2 in difflib.SequenceMatcher(None, ta, tb, autojunk=True).get_opcodes():
                from common import classify
                ops.append([t2, ta[x1:x2], tb[y1:y2], "" if t2 == "equal" else classify(ta[x1:x2], tb[y1:y2])])
        else:
            ops += [list(o) for o in diff(a, b).ops]
    return ops


def relabel_renames(all_ops):
    """Across one comparison of two documents, mark repeated short substitutions as renames."""
    c = Counter()
    for ops in all_ops:
        for tag, a, b, kind in ops:
            if kind == "text" and a and b and len(a) <= TERM_SUB_MAX_TOKENS and len(b) <= TERM_SUB_MAX_TOKENS:
                c[(" ".join(a).lower(), " ".join(b).lower())] += 1
    subs = {k for k, n in c.items() if n >= TERM_SUB_MIN}
    for ops in all_ops:
        for op in ops:
            if op[3] == "text" and (" ".join(op[1]).lower(), " ".join(op[2]).lower()) in subs:
                op[3] = "term_sub"
    return sorted(f"{a}→{b}" for a, b in subs)


def measure(ops):
    t = [o for o in ops if o[3] == "text"]
    return dict(hunks=len(t), added=sum(sum(map(is_word, o[2])) for o in t),
                deleted=sum(sum(map(is_word, o[1])) for o in t))


def drop_unused_optional(t_unit, paras):
    """Template paragraphs that a drafting note makes optional, and that this draft does not have."""
    if not t_unit["optional_paras"]:
        return t_unit["paras"], 0
    vt = [tokens(masked(p)) for p in paras]
    keep, dropped = [], 0
    for k, p in enumerate(t_unit["paras"]):
        if k in t_unit["optional_paras"] and max((ratio(tokens(masked(p)), v) for v in vt), default=0) < OPTIONAL_ABSENT:
            dropped += 1
        else:
            keep.append(p)
    return keep, dropped


def compare_docs(a_units, b_units, ids, t_by_id=None):
    """Clause-by-clause ops between two documents, renames relabelled. a_units may be the template."""
    res = {}
    for tid in ids:
        a, b = a_units.get(tid), b_units.get(tid)
        if a is None or b is None:
            continue
        dropped = 0
        if t_by_id is not None:
            a, dropped = drop_unused_optional(t_by_id[tid], b)
        res[tid] = dict(ops=unit_ops(a, b), optional_dropped=dropped)
    renames = relabel_renames([r["ops"] for r in res.values()])
    for r in res.values():
        r.update(measure(r["ops"]))
    return res, renames, sum(r["hunks"] for r in res.values())


def marked(ops):
    """A clause as one string with the counted changes marked: [-removed-] {+added+}.

    Differences that are not counted (anonymisation, filled-in blanks, renames,
    punctuation) are not marked; the newer side is shown.
    """
    from common import detok
    parts = []
    for tag, a, b, kind in ops:
        if tag == "equal":
            parts.append(detok(a))
        elif kind == "text":
            if a:
                parts.append("[-" + detok(a) + "-]")
            if b:
                parts.append("{+" + detok(b) + "+}")
        else:
            parts.append(detok(b or a))
    return " ".join(x for x in parts if x).replace(f" {PB} ", "\n").replace(PB, "\n")


def compact(ops, ctx=40):
    """Ops for display: long unchanged runs shortened."""
    out = []
    for k, (tag, a, b, kind) in enumerate(ops):
        if tag == "equal" and len(a) > 2 * ctx + 10:
            head = a[:ctx] if k else []
            tail = a[-ctx:] if k < len(ops) - 1 else []
            out.append(["equal", head + ["[…]"] + tail, None, ""])
        else:
            out.append([tag, a, None if tag == "equal" else b, kind])
    return out


def main():
    clauses = json.loads((DATA / "clauses.json").read_text(encoding="utf-8"))
    groups = json.loads((DATA / "groups.json").read_text(encoding="utf-8"))
    assigned = json.loads((DATA / "group_templates.json").read_text(encoding="utf-8"))

    cv_rows, report = [], dict(templates={}, groups={}, inventory=groups, assigned=assigned)
    events = {}
    per_clause = defaultdict(lambda: defaultdict(dict))      # template -> clause id -> group -> record
    added = []

    for gid, g in clauses["groups"].items():
        t_units = clauses["templates"][g["template"]]
        t_by_id = {u["id"]: u for u in t_units}
        t_text = {u["id"]: u["paras"] for u in t_units}
        tracks = {t["id"]: t for t in g["tracks"]}
        vers = groups[gid]["versions"]
        F = g["files"]

        # against the template: for each version, the copy closest to the template
        dev = {}
        for v in vers:
            best = None
            for f in v["files"]:
                res, renames, total = compare_docs(t_text, F[f]["units"], list(t_text), t_by_id)
                if best is None or total < best[0]:
                    best = (total, f, res, renames)
            dev[v["version"]] = best
        # between drafts: the pair of copies with the fewest differences
        trans = {}
        for prev, cur in zip(vers, vers[1:]):
            best = None
            for fa in prev["files"]:
                for fb in cur["files"]:
                    ids = set(F[fa]["units"]) | set(F[fb]["units"])
                    res, renames, total = compare_docs(F[fa]["units"], F[fb]["units"], ids)
                    total += 50 * len(set(F[fa]["units"]) ^ set(F[fb]["units"]))
                    if best is None or total < best[0]:
                        best = (total, fa, fb, res, renames)
            trans[cur["version"]] = best

        # ---- every change in the title, recitals and main body, in full, for step 5 ----
        ev = []

        def event(tid, k, kind, before, after, ops, basis):
            tr = tracks[tid]
            ev.append(dict(
                id=f"{tid}-d{k + 1}", track=tid, draft=k + 1, version=vers[k]["version"], event=kind,
                compared_with=basis, in_template=tr["template"] is not None,
                clause=(tr["number"] + " " if tr["number"] else "") + tr["caption"],
                under_article=tracks[tr["article_track"]]["caption"] if tr["article_track"] else "",
                before="\n".join(before) if before else None, after="\n".join(after) if after else None,
                marked=marked(ops) if ops else None))

        f0, res0 = dev[vers[0]["version"]][1], dev[vers[0]["version"]][2]
        for tid, tr in tracks.items():
            if tr["part"] == "exhibit":
                continue
            if tid in F[f0]["units"]:
                if tr["template"] is not None and res0[tid]["hunks"]:
                    event(tid, 0, "first_draft_differs_from_template",
                          drop_unused_optional(t_by_id[tid], F[f0]["units"][tid])[0], F[f0]["units"][tid],
                          res0[tid]["ops"], "template")
                elif tr["template"] is None and g["strength"] == "match":
                    event(tid, 0, "clause_in_first_draft_not_in_template", None, F[f0]["units"][tid], None,
                          "template")
            for k in range(1, len(vers)):
                _, fa, fb, res, _ = trans[vers[k]["version"]]
                was, now = tid in F[fa]["units"], tid in F[fb]["units"]
                if was and now and res[tid]["hunks"]:
                    event(tid, k, "clause_changed", F[fa]["units"][tid], F[fb]["units"][tid], res[tid]["ops"],
                          f"draft {k}")
                elif now and not was:
                    event(tid, k, "clause_inserted", None, F[fb]["units"][tid], None, f"draft {k}")
                elif was and not now:
                    event(tid, k, "clause_removed", F[fa]["units"][tid], None, None, f"draft {k}")
        events[gid] = dict(label=g["label"], title=groups[gid].get("title", ""), template=g["template"],
                           strength=g["strength"],
                           drafts=[dict(draft=k + 1, version=v["version"], date=v["date"],
                                        file=v["representative"]) for k, v in enumerate(vers)],
                           events=ev)

        gdata = dict(label=g["label"], strength=g["strength"], template=g["template"],
                     versions=[dict(version=v["version"], date=v["date"], file=v["representative"],
                                    n_copies=len(v["files"]), named_final=v["named_final"],
                                    renames_vs_template=dev[v["version"]][3],
                                    renames_vs_prev=trans[v["version"]][4] if v["version"] in trans else [])
                               for v in vers],
                     tracks={})
        for tid, tr in tracks.items():
            states, any_seen = [], False
            for k, v in enumerate(vers):
                vv = v["version"]
                _, f_dev, res_dev, _ = dev[vv]
                present = tid in F[f_dev]["units"]
                st = dict(version=vv, present=present)
                if tr["template"] is not None:
                    if present:
                        r = res_dev[tid]
                        st.update(vs_template="changed" if r["hunks"] else "same", t_hunks=r["hunks"],
                                  t_added=r["added"], t_deleted=r["deleted"], optional_dropped=r["optional_dropped"])
                        if r["hunks"] and (k == 0 or k == len(vers) - 1):
                            st["t_ops"] = compact(r["ops"])
                    else:
                        st.update(vs_template="absent", t_hunks=0, t_added=0, t_deleted=0, optional_dropped=0)
                if k:
                    _, fa, fb, res, _ = trans[vv]
                    was, now = tid in F[fa]["units"], tid in F[fb]["units"]
                    if was and now:
                        r = res[tid]
                        st.update(vs_prev="changed" if r["hunks"] else "same", hunks=r["hunks"],
                                  added=r["added"], deleted=r["deleted"])
                        if r["hunks"]:
                            st["ops"] = compact(r["ops"])
                    elif now:
                        n = sum(len(p.split()) for p in F[fb]["units"][tid])
                        st.update(vs_prev="inserted", hunks=1, added=n, deleted=0,
                                  ops=compact([["insert", [], tokens(f" {PB} ".join(F[fb]["units"][tid])), "text"]]))
                    elif was:
                        n = sum(len(p.split()) for p in F[fa]["units"][tid])
                        st.update(vs_prev="removed", hunks=1, added=0, deleted=n,
                                  ops=compact([["delete", tokens(f" {PB} ".join(F[fa]["units"][tid])), [], "text"]]))
                    else:
                        st.update(vs_prev="absent", hunks=0, added=0, deleted=0)
                else:
                    st.update(vs_prev="first", hunks=0, added=0, deleted=0)
                    if present and tr["template"] is None:
                        st["text"] = F[f_dev]["units"][tid]
                # did this draft bring the clause closer to the template wording, or take it further away?
                if k and tr["template"] is not None and st["vs_prev"] == "changed" and states[-1].get("present"):
                    before = states[-1]["t_added"] + states[-1]["t_deleted"]
                    after = st["t_added"] + st["t_deleted"]
                    st["direction"] = "toward" if after < before else "away" if after > before else "level"
                any_seen |= present
                states.append(st)
                cv_rows.append(dict(
                    group=gid, negotiation=g["label"], version=vv, track=tid, part=tr["part"], kind=tr["kind"],
                    template_clause=tr["number"] if tr["template"] is not None else "",
                    in_template=tr["template"] is not None, caption=tr["caption"], present=present,
                    vs_template=st.get("vs_template", ""), spans_vs_template=st.get("t_hunks", ""),
                    words_added_vs_template=st.get("t_added", ""), words_deleted_vs_template=st.get("t_deleted", ""),
                    vs_previous_draft=st["vs_prev"], direction_vs_template=st.get("direction", ""),
                    spans_vs_previous=st["hunks"],
                    words_added_vs_previous=st["added"], words_deleted_vs_previous=st["deleted"]))
            if not any_seen and tr["template"] is None:
                continue
            gdata["tracks"][tid] = dict(template=tr["template"] is not None, part=tr["part"], kind=tr["kind"],
                                        caption=tr["caption"], first_seen=tr["first_seen"], after=tr["after"],
                                        article=tr["article_track"], states=states)
            moved = [s for s in states if s["vs_prev"] in ("changed", "inserted", "removed")]
            rec = dict(present=any_seen,
                       first=states[0].get("vs_template", ""), last=states[-1].get("vs_template", ""),
                       docs_differ=sum(s.get("vs_template") == "changed" for s in states),
                       docs_total=len(states), drafts_changed=len(moved), edits=sum(s["hunks"] for s in moved),
                       words=sum(s["added"] + s["deleted"] for s in moved),
                       removed=any(s["vs_prev"] == "removed" for s in states),
                       toward=sum(s.get("direction") == "toward" for s in states),
                       away=sum(s.get("direction") == "away" for s in states))
            if tr["template"] is not None:
                per_clause[g["template"]][tid][gid] = rec
            elif tr["part"] != "exhibit":
                first_file = dev[tr["first_seen"]][1]
                added.append(dict(group=gid, negotiation=g["label"], track=tid, kind=tr["kind"], part=tr["part"],
                                  caption=tr["caption"], first_seen=tr["first_seen"],
                                  in_first_draft=tr["first_seen"] == vers[0]["version"],
                                  in_last_draft=states[-1]["present"], drafts_changed=len(moved),
                                  under_article=tracks[tr["article_track"]]["caption"] if tr["article_track"] else "",
                                  words=sum(len(p.split()) for p in F[first_file]["units"].get(tid, [])),
                                  _toks=tokens(masked("\n".join(F[first_file]["units"].get(tid, [])))),
                                  text=" ".join(F[first_file]["units"].get(tid, []))[:600]))
        report["groups"][gid] = gdata

    # ---- clauses the template does not have: the same clause in several negotiations ----
    parent = list(range(len(added)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x

    for i, a in enumerate(added):
        for j in range(i):
            b = added[j]
            if a["group"] != b["group"] and a["kind"] == b["kind"] and (
                    (a["caption"].lower() == b["caption"].lower() and not a["caption"].endswith("…"))
                    or ratio(a["_toks"], b["_toks"]) >= 0.5):
                parent[find(i)] = find(j)
    fam = defaultdict(list)
    for i in range(len(added)):
        fam[find(i)].append(i)
    for k, idxs in enumerate(sorted(fam.values(), key=lambda ix: (-len({added[i]["group"] for i in ix}), ix[0])), 1):
        for i in idxs:
            added[i]["family"] = f"A{k:03d}"
            added[i]["negotiations_with_this_clause"] = len({added[j]["group"] for j in idxs})
    added.sort(key=lambda a: (a["family"], a["group"]))
    cols = ["family", "negotiations_with_this_clause", "group", "negotiation", "kind", "caption", "under_article",
            "first_seen", "in_first_draft", "in_last_draft", "drafts_changed", "words", "text"]
    with open(TABLES / "added_clauses.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore"); w.writeheader(); w.writerows(added)
    report["added"] = [{k: a[k] for k in cols + ["track"]} for a in added]

    # ---- the three counts per template clause ----
    stat_rows = []
    for name, t_units in clauses["templates"].items():
        gids = [gid for gid, g in clauses["groups"].items() if g["template"] == name]
        tdata = []
        for u in t_units:
            recs = per_clause[name].get(u["id"], {})
            used = [gid for gid in gids if recs.get(gid, {}).get("present")]
            row = dict(
                template=name, clause=u["id"], part=u["part"], kind=u["kind"], number=u["number"],
                caption=u["caption"], optional=u["optional"], words=sum(len(p.split()) for p in u["paras"]),
                negotiations=len(gids), negotiations_using_clause=len(used),
                first_draft_same_as_template=sum(recs[g]["first"] == "same" for g in used),
                first_draft_differs_from_template=sum(recs[g]["first"] == "changed" for g in used),
                first_draft_without_clause=sum(recs.get(g, {}).get("first", "absent") == "absent" for g in gids),
                last_draft_differs_from_template=sum(recs[g]["last"] == "changed" for g in used),
                negotiations_differing_from_template=sum(recs[g]["docs_differ"] > 0 for g in used),
                documents_differing_from_template=sum(recs[g]["docs_differ"] for g in used),
                documents_with_clause=sum(recs[g]["docs_total"] for g in used),
                edits_between_drafts=sum(recs[g]["edits"] for g in used),
                documents_changing_clause=sum(recs[g]["drafts_changed"] for g in used),
                negotiations_changing_clause=sum(recs[g]["drafts_changed"] > 0 for g in used),
                words_changed_between_drafts=sum(recs[g]["words"] for g in used),
                drafts_moving_toward_template=sum(recs[g]["toward"] for g in used),
                drafts_moving_away_from_template=sum(recs[g]["away"] for g in used),
                negotiations_where_changed="; ".join(g for g in used if recs[g]["drafts_changed"]))
            stat_rows.append(row)
            tdata.append(dict(row, paras=u["paras"], notes=u["notes"], optional_paras=u["optional_paras"]))
        report["templates"][name] = dict(units=tdata, groups=gids)
    with open(TABLES / "clause_stats.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, list(stat_rows[0])); w.writeheader(); w.writerows(stat_rows)
    with open(TABLES / "clause_versions.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, list(cv_rows[0])); w.writeheader(); w.writerows(cv_rows)

    # ---- every negotiation, template or not: how much each draft changed ----
    vc = []
    cache = {}

    def paras(f):
        if f not in cache:
            cache[f] = [norm(p.text) for p in read_paragraphs(CONTRACTS / f) if len(norm(p.text)) > 2]
        return cache[f]

    for gid, g in groups.items():
        for prev, cur in zip(g["versions"], g["versions"][1:]):
            best = None
            for fa in prev["files"]:
                for fb in cur["files"]:
                    hs = [(n, h) for n, h in doc_hunks(paras(fa), paras(fb))]
                    renames = relabel_renames([[["replace", h.a, h.b, h.kind] for _, h in hs]])
                    subs = {tuple(r.split("→")) for r in renames}
                    t = [(n, h) for n, h in hs if h.kind == "text"
                         and (" ".join(h.a).lower(), " ".join(h.b).lower()) not in subs]
                    if best is None or len(t) < len(best[0]):
                        best = (t, fa, fb, len(hs) - len(t))
            t, fa, fb, noise = best
            vc.append(dict(group=gid, negotiation=g["label"], type=g["type"], template=assigned[gid]["template"] or "",
                           from_version=prev["version"], to_version=cur["version"], from_date=prev["date"],
                           to_date=cur["date"], from_file=fa, to_file=fb, changed_spans=len(t),
                           changed_blocks=len({n for n, _ in t}),
                           words_added=sum(sum(map(is_word, h.b)) for _, h in t),
                           words_deleted=sum(sum(map(is_word, h.a)) for _, h in t), noise_spans_ignored=noise))
    with open(TABLES / "version_changes.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, list(vc[0])); w.writeheader(); w.writerows(vc)
    report["version_changes"] = vc
    (DATA / "change_events.json").write_text(json.dumps(events, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA / "report_data.json").write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    print(f"{len(stat_rows)} template clauses, {len(cv_rows)} clause-version rows, {len(added)} added body clauses, "
          f"{len(vc)} draft-to-draft comparisons")


if __name__ == "__main__":
    main()
