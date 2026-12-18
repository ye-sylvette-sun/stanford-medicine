"""Step 3 — cut the template and every draft into clauses, and line them up.

No model. For each negotiation built on a template:

  clause    In the main body a clause is one numbered section (heading level 2) with its
            sub-paragraphs; an article heading (level 1) is a clause of its own. Before the
            first article each paragraph (preamble, recitals) is a clause. After the
            signature block a clause starts at each exhibit title and each level-1/2 heading.
  track     One clause followed through the drafts. Tracks start from the template's
            clauses. Drafts are read in order; a clause in a draft joins the track it is
            most similar to — measured against the template wording and against the
            wording that track had in the draft before — if the similarity reaches
            MIN_SIM, one clause per track. A clause that joins none starts a new track:
            a clause the template does not have.
  optional  A template clause that follows a drafting note ("[USE THE FOLLOWING PARAGRAPH
            IF …]") is optional. A note that says "SECTIONS" covers the clauses up to the
            next note or article. Inside a clause, the paragraphs after a note are
            optional too, and all its sub-paragraphs are if the note says "REPLACE".

Writes output/intermediate/clauses.json.
"""
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CONTRACTS, DATA, TEMPLATES, is_instruction, masked, norm, ratio, tokens
from docx_text import read_paragraphs

MIN_SIM = 0.5
ARTICLE_SIM = 0.6                # for matching an article heading by its words alone
MAX_FOLD = 12                    # most neighbouring paragraphs folded into one clause
LONG = 400                       # tokens; above this, similarity is bag-of-words (speed)
LEVEL = {"LL1": 1, "Legal1": 1, "LL2": 2, "Legal2": 2}
BLANK_PAGE = re.compile(r"^\[?\s*remainder of (this )?page", re.I)
EXHIBIT = re.compile(r"^(EXHIBIT|ATTACHMENT|SCHEDULE|APPENDIX|ADDENDUM)\s+[A-Z0-9]{1,3}\b", re.I)


@dataclass
class Unit:
    part: str                    # front | body | exhibit
    kind: str                    # title | para | article | section | exhibit
    paras: list = field(default_factory=list)
    notes: list = field(default_factory=list)      # template drafting notes attached here
    optional: bool = False
    optional_paras: list = field(default_factory=list)   # indexes into paras
    number: str = ""
    article: int = -1            # index of the unit that is this unit's article heading
    after_note: bool = False     # template: paragraphs now being read follow a note inside the clause

    @property
    def caption(self):
        t = self.paras[0] if self.paras else ""
        m = re.match(r"^([A-Z][^\[\]]{2,69}?)[.:](\s|$)", t)
        if self.kind in ("article", "exhibit", "title"):
            return " ".join(self.paras[:2])[:80] if self.kind != "article" else t.rstrip(".")
        if m and len(m.group(1).split()) <= 9:
            return m.group(1)
        return " ".join(t.split()[:7]) + " …"

    def toks(self):
        return tokens(masked("\n".join(self.paras)))


def segment(path, template=False) -> list[Unit]:
    ps = [(p, norm(p.text)) for p in read_paragraphs(path)]
    ps = [(p, t) for p, t in ps if t and not BLANK_PAGE.match(t)]
    units, part, cur = [], "front", None
    title, pending, span = None, [], False        # span: note covers several clauses
    art = sec = 0
    exh, exh_art, exh_sec, cur_article = "", 0, 0, -1
    for k, (p, t) in enumerate(ps):
        lvl = 0 if p.in_table else LEVEL.get(p.style, 0)
        if part == "front" and lvl == 1:
            part = "body"
        if part == "body" and t.upper().startswith("IN WITNESS WHEREOF"):
            part, cur = "signature", None
            continue
        if part in ("signature", "exhibit") and not p.in_table and EXHIBIT.match(t) and len(t.split()) <= 12:
            part = "exhibit"
            exh = EXHIBIT.match(t).group(0).split()[-1].upper()
            exh_art = exh_sec = 0
            cur = Unit("exhibit", "exhibit", [t], number=f"Exh. {exh}")
            units.append(cur); cur_article = len(units) - 1; pending, span = [], False
            continue
        if part == "signature":
            continue
        if template and is_instruction(t):
            nxt = next(((q, s) for q, s in ps[k + 1:] if not is_instruction(s)), None)
            starts_unit = nxt is not None and not nxt[0].in_table and LEVEL.get(nxt[0].style, 0) == 2
            if starts_unit or cur is None:
                pending, span = [t], bool(re.search(r"\bSECTIONS\b", t))
            else:
                cur.notes.append(t)
                first = 1 if re.search(r"\bREPLACE\b|\bIN PLACE OF\b", t) else len(cur.paras)
                cur.optional_paras = sorted(set(cur.optional_paras) | set(range(first, len(cur.paras))))
                cur.after_note = True
            continue
        if part == "front":
            if p.in_table:
                continue
            if len(t.split()) < 6 and not any(u.kind == "para" for u in units):
                if title is None:
                    title = Unit("front", "title"); units.append(title)
                title.paras.append(t)
            else:
                units.append(Unit("front", "para", [t]))
            continue
        if lvl == 1:
            if part == "body":
                art += 1; sec = 0; number = str(art)
            else:
                exh_art += 1; exh_sec = 0; number = f"{exh}-{exh_art}"
            cur = Unit(part, "article", [t], number=number)
            units.append(cur); cur_article = len(units) - 1; pending, span = [], False
        elif lvl == 2:
            if part == "body":
                sec += 1; number = f"{art}.{sec}"
            else:
                exh_sec += 1; number = f"{exh}-{exh_art}.{exh_sec}"
            cur = Unit(part, "section", [t], number=number, article=cur_article)
            if pending:
                cur.optional, cur.notes = True, list(pending)
                if not span:
                    pending = []
            units.append(cur)
        elif cur is not None:
            cur.paras.append(t)
            if cur.after_note:
                cur.optional_paras.append(len(cur.paras) - 1)
    return units


def bag_sim(a, b):
    ca, cb = Counter(a), Counter(b)
    return 2 * sum((ca & cb).values()) / (len(a) + len(b))


def sim(a, b):
    if not a or not b:
        return 0.0
    if len(a) > LONG and len(b) > LONG:
        return bag_sim(a, b)
    return ratio(a, b)


def align(group, files, t_units):
    """files: [(version, file name)] in order, a version's representative first."""
    tracks = [dict(id=f"T{k:03d}", template=k, kind=u.kind, part=u.part, number=u.number, caption=u.caption,
                   ref=u.toks(), last=None, first_seen=None, after=None,
                   article_track=u.article if u.article >= 0 else None) for k, u in enumerate(t_units)]
    out_files = {}
    for version, fname in files:
        units = segment(CONTRACTS / fname)
        utoks = [u.toks() for u in units]
        cands = []
        for i, u in enumerate(units):
            if u.kind == "article":
                continue
            for j, t in enumerate(tracks):
                if t["part"] != u.part or (t["kind"] == "article") or (t["kind"] == "exhibit") != (u.kind == "exhibit"):
                    continue
                s = utoks[i] == t["last"] and 1.0 or max(sim(utoks[i], t["ref"]) if t["template"] is not None else 0.0,
                                                         sim(utoks[i], t["last"]) if t["last"] else 0.0)
                if s >= MIN_SIM:
                    cands.append((s, -abs(i / max(1, len(units)) - j / max(1, len(tracks))), i, j))
        u2t, used = {}, set()
        for s, _, i, j in sorted(cands, reverse=True):
            if i not in u2t and j not in used:
                u2t[i] = j; used.add(j)
        for i, u in enumerate(units):               # a document has one title
            if u.kind == "title" and i not in u2t:
                j = next((j for j, t in enumerate(tracks) if t["kind"] == "title" and j not in used), None)
                if j is not None:
                    u2t[i] = j; used.add(j)

        # A draft often breaks one template section into several numbered paragraphs.
        # Fold neighbours that joined no track and have no heading of their own into a
        # clause that did, as far as doing so brings the clause closer to its track's wording.
        gone = set()

        def best_ref(toks, t):
            return max(sim(toks, t["ref"]) if t["ref"] else 0.0, sim(toks, t["last"]) if t["last"] else 0.0)

        for step in (1, -1):
            for i in sorted(u2t, reverse=(step == -1)):
                if units[i].kind != "section" or i in gone:
                    continue
                t = tracks[u2t[i]]
                run, j = [], i + step
                while 0 <= j < len(units) and j not in u2t and j not in gone and units[j].kind == "section" \
                        and units[j].part == units[i].part and len(run) < MAX_FOLD:
                    cap = units[j].caption          # a paragraph with a heading of its own is its own clause
                    if not cap.endswith("…") and cap.lower() != t["caption"].lower():
                        break
                    run.append(j); j += step
                if not run:
                    continue
                best, best_n = best_ref(utoks[i], t), 0
                for n in range(1, len(run) + 1):
                    ks = run[:n] if step == 1 else run[:n][::-1]          # in document order
                    extra = [x for k in ks for x in utoks[k]]
                    sc = best_ref(utoks[i] + extra if step == 1 else extra + utoks[i], t)
                    if sc > best + 0.005:
                        best, best_n = sc, n
                for k in run[:best_n]:                # nearest first, so order is kept either way
                    gone.add(k)
                    if step == 1:
                        units[i].paras = units[i].paras + units[k].paras
                    else:
                        units[i].paras = units[k].paras + units[i].paras
                if best_n:
                    utoks[i] = units[i].toks()

        # same heading as a template clause that nothing joined (the text was rewritten outright)
        for i, u in enumerate(units):
            if i in u2t or i in gone or u.kind != "section" or u.caption.endswith("…"):
                continue
            j = next((j for j, t in enumerate(tracks) if j not in used and t["kind"] == "section"
                      and t["part"] == u.part and t["caption"].lower() == u.caption.lower()), None)
            if j is not None:
                u2t[i] = j; used.add(j)
                continue
            # the clause with this heading is the next or previous one: this is its first half
            for nb in (i + 1, i - 1):
                while nb in gone:
                    nb += 1 if nb > i else -1
                if nb in u2t and tracks[u2t[nb]]["kind"] == "section" \
                        and tracks[u2t[nb]]["caption"].lower() == u.caption.lower():
                    units[nb].paras = u.paras + units[nb].paras if nb > i else units[nb].paras + u.paras
                    utoks[nb] = units[nb].toks(); gone.add(i)
                    break

        # article headings: first by where their sections went, then by the heading itself
        arts = [i for i, u in enumerate(units) if u.kind == "article"]
        for i in arts:
            votes = Counter()
            for i2, u2 in enumerate(units):
                if u2.article == i and i2 in u2t:
                    parent = tracks[u2t[i2]]["article_track"]
                    if parent is not None:
                        votes[parent] += 1
            j = next((j for j, _ in votes.most_common() if j not in used), None)
            if j is not None:
                u2t[i] = j; used.add(j)
        for i in arts:
            if i in u2t:
                continue
            opts = [(sim(utoks[i], t["last"] or t["ref"]), j) for j, t in enumerate(tracks)
                    if t["kind"] == "article" and t["part"] == units[i].part and j not in used]
            opts = [o for o in opts if o[0] >= ARTICLE_SIM]
            if opts:
                u2t[i] = max(opts)[1]; used.add(u2t[i])

        # clauses that joined no track start one
        prev = None
        keep = [i for i in range(len(units)) if i not in gone]
        for i in keep:
            u = units[i]
            if i not in u2t:
                tracks.append(dict(id=f"X{len(tracks):03d}", template=None, kind=u.kind, part=u.part, number="",
                                   caption=u.caption, ref=None, last=None, first_seen=version, after=prev,
                                   article_track=None))
                u2t[i] = len(tracks) - 1
            prev = tracks[u2t[i]]["id"]
        for i in keep:
            u, tr = units[i], tracks[u2t[i]]
            if tr["template"] is None and tr["article_track"] is None and u.kind != "article" and u.article >= 0:
                tr["article_track"] = u2t[u.article]      # the article this added clause sits under
            tr["last"] = utoks[i]
            if tr["first_seen"] is None:
                tr["first_seen"] = version
        out_files[fname] = dict(version=version, order=[tracks[u2t[i]]["id"] for i in keep],
                                units={tracks[u2t[i]]["id"]: units[i].paras for i in keep})
    for t in tracks:
        t["article_track"] = tracks[t["article_track"]]["id"] if t["article_track"] is not None else None
        del t["ref"], t["last"]
    return dict(tracks=tracks, files=out_files)


def main():
    groups = json.loads((DATA / "groups.json").read_text(encoding="utf-8"))
    assigned = json.loads((DATA / "group_templates.json").read_text(encoding="utf-8"))
    out = dict(templates={}, groups={})
    for gid, a in assigned.items():
        if not a["template"]:
            continue
        name = a["template"]
        if name not in out["templates"]:
            t_units = segment(TEMPLATES / name, template=True)
            out["templates"][name] = [dict(id=f"T{k:03d}", part=u.part, kind=u.kind, number=u.number,
                                           caption=u.caption, paras=u.paras, notes=u.notes, optional=u.optional,
                                           optional_paras=u.optional_paras,
                                           article=f"T{u.article:03d}" if u.article >= 0 else None)
                                      for k, u in enumerate(t_units)]
        t_units = segment(TEMPLATES / name, template=True)
        files = [(v["version"], f) for v in groups[gid]["versions"]
                 for f in [v["representative"]] + [x for x in v["files"] if x != v["representative"]]]
        res = align(gid, files, t_units)
        res.update(template=name, strength=a["strength"], label=a["label"])
        out["groups"][gid] = res
        n_t = sum(1 for t in res["tracks"] if t["template"] is not None)
        seen = {tid for f in res["files"].values() for tid in f["units"]}
        hit = sum(1 for t in res["tracks"] if t["template"] is not None and t["id"] in seen)
        extra = [t for t in res["tracks"] if t["template"] is None]
        print(f"{gid} {a['label'][:36]:36s} files={len(files):2d} template clauses seen {hit}/{n_t}; "
              f"clauses not in template: {len(extra)} "
              f"(body {sum(t['part'] == 'body' for t in extra)}, exhibits {sum(t['part'] == 'exhibit' for t in extra)})")
    (DATA / "clauses.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
