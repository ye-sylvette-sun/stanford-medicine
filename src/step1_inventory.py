"""Step 1 — what the files are, which belong together, which are copies, in what order.

No model. Reads every file in `Redacted V2/`, then:

  type      amendment (with its ordinal) / sow / agreement, from the title lines
  group     files of one type that share >= 50% of their deal-specific paragraphs
            (paragraphs that also appear in a template are left out first, or every
            contract built on the same template would land in one group)
  copies    two files of a group whose names differ only by a copy suffix (or the
            token DRAFT, or a token listed in filename_tokens.local.txt) and whose
            text differs by < 5% of its words are one draft anonymised twice;
            their small differences become the
            anonymisation lexicon (output/intermediate/anonymisation_lexicon.json)
  version   copies, and files whose only differences are anonymisation noise, are
            one version; the copy with the most text represents it
  period    a group whose dated files are more than a year apart is split there
  order     by the last date in the file name; a version with no date is put
            where it adds the least text change to the sequence

Writes output/tables/inventory.csv and output/intermediate/groups.json.
"""
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
from common import CONTRACTS, DATA, TABLES, TEMPLATES, BRACKET, doc_diff, doc_hunks, is_redaction, masked, norm
from docx_text import read_paragraphs

GROUP_OVERLAP = 0.5
COPY_MAX_CHANGE = 0.05     # same-named files are copies if under this share of words differ
MAX_GAP_DAYS = 365         # a longer gap between dated drafts starts a new negotiation
LEX_MAX_TOKENS = 8         # a lexicon entry is at most this many tokens a side
ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth".split()


def doc_type(paras):
    head = " ".join(paras[:4]).lower()
    m = re.search(r"\b(" + "|".join(ORDINALS) + r")\s+amendment\b", head)
    if m:
        return "amendment", m.group(1)
    if "statement of work" in head:
        return "sow", ""
    return "agreement", ""


def title(paras):
    out = []
    for p in paras[:5]:
        if len(p) > 90 or p.lower().startswith(("this ", "whereas")):
            break
        if len(p) > 2:
            out.append(p)
    return " ".join(out)[:120]


# ---- dates in file names --------------------------------------------------
_FULL = re.compile(r"(?<!\d)(\d{1,2})([ ._-])(\d{1,2})\2(\d{2}|\d{4})(?!\d)")
_YMD = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})\d?(?!\d)")
_MD = re.compile(r"(?<![\dVv.])(\d{1,2})\.(\d{1,2})(?![\d.])")


def stem(name):
    s = re.sub(r"\.docx$", "", name, flags=re.I)
    m = re.search(r"\s*anonymized(.*)$", s, flags=re.I)
    copy = ""
    if m:
        copy = m.group(1).strip()
        s = s[:m.start()]
    return s.strip(), copy


def name_dates(s):
    """Dates in a file-name stem: full dates, and month.day pairs that carry no year."""
    full, partial, spans = [], [], []
    for m in _YMD.finditer(s):
        try:
            full.append(dt.date(int(m[1]), int(m[2]), int(m[3]))); spans.append(m.span())
        except ValueError:
            pass
    for m in _FULL.finditer(s):
        y = int(m[4]); y += 2000 if y < 100 else 0
        try:
            full.append(dt.date(y, int(m[1]), int(m[3]))); spans.append(m.span())
        except ValueError:
            pass
    for m in _MD.finditer(s):
        if any(a <= m.start() < b for a, b in spans):
            continue
        if 1 <= int(m[1]) <= 12 and 1 <= int(m[2]) <= 31:
            partial.append((int(m[1]), int(m[2])))
    return full, partial


_COPY_TOKENS = "|".join(map(re.escape, [*common.NAME_TOKENS, "DRAFT", "no comments"]))
_LABEL_TOKENS = "".join("|" + re.escape(t) for t in common.NAME_TOKENS)


def name_key(r):
    """Two files of a group with the same key are copies of one draft, anonymised separately."""
    s = re.sub(rf"\b({_COPY_TOKENS})\b", "", r["stem"])
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def vtag(s):
    m = re.search(r"\bV(\d+)\.(\d+)\b", s)
    return (int(m[1]), int(m[2])) if m else None


def label_of(s):
    s = re.sub(r"^_\d+_\d+_", "", s)
    s = _FULL.sub(" ", _YMD.sub(" ", s)); s = _MD.sub(" ", s)
    s = re.sub(rf"\b(draft|final|edits?|clean|comments?|revisions?|rev|anonymized|initial|v\d+|kd\d{_LABEL_TOKENS})\b", " ", s, flags=re.I)
    return re.sub(r"\s+", " ", re.sub(r"[-_()]+", " ", s)).strip()


def main():
    common.set_lexicon([])                       # learn it afresh
    tmpl = set()
    for f in TEMPLATES.iterdir():
        tmpl.update(m for m in (masked(p.text) for p in read_paragraphs(f)) if len(m) >= 40)

    files = sorted(p for p in CONTRACTS.iterdir() if p.suffix.lower() == ".docx")
    rows = []
    for f in files:
        ps = read_paragraphs(f)
        paras = [norm(p.text) for p in ps if len(norm(p.text)) > 2]
        typ, ordinal = doc_type(paras)
        s, copy = stem(f.name)
        with zipfile.ZipFile(f) as z:
            n_comments = len(re.findall(r"<w:comment ", z.read("word/comments.xml").decode("utf8"))) \
                if "word/comments.xml" in z.namelist() else 0
        rows.append(dict(
            file=f.name, stem=s, copy_suffix=copy, type=typ, ordinal=ordinal, title=title(paras),
            n_paragraphs=len(paras), n_words=sum(len(p.split()) for p in paras),
            n_redaction_tokens=sum(is_redaction(t) for p in paras for t in BRACKET.findall(p)),
            tracked_insertions=sum(p.n_ins for p in ps), tracked_deletions=sum(p.n_del for p in ps),
            n_comments=n_comments,
            named_final=bool(re.search(r"\bfinal\b|exec copy", s, re.I)),
            text_sha=hashlib.sha1("\n".join(paras).encode()).hexdigest()[:10],
            _paras=paras, _deal={m for m in map(masked, paras) if len(m) >= 40 and m not in tmpl},
            _dates=name_dates(s)))

    # ---- groups: single linkage on deal-specific paragraph overlap, same type ----
    n = len(rows)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x

    def overlap(i, j):
        a, b = rows[i]["_deal"], rows[j]["_deal"]
        return len(a & b) / max(1, min(len(a), len(b)))

    for i in range(n):
        for j in range(i):
            if (rows[i]["type"], rows[i]["ordinal"]) == (rows[j]["type"], rows[j]["ordinal"]) \
                    and overlap(i, j) >= GROUP_OVERLAP:
                parent[find(i)] = find(j)
    members = defaultdict(list)
    for i in range(n):
        members[find(i)].append(i)
    group_list = list(members.values())

    # ---- dates ----
    for idxs in group_list:
        years = Counter(d.year for i in idxs for d in rows[i]["_dates"][0])
        gyear = years.most_common(1)[0][0] if years else None
        for i in idxs:
            r = rows[i]
            full, partial = r["_dates"]
            cands = [(d.isoformat(), "file name") for d in full]
            for mo, day in partial:
                if full:
                    base = max(full)
                    y = base.year + ((mo, day) < (base.month, base.day))
                    cands.append((f"{y:04d}-{mo:02d}-{day:02d}", "month.day in name, year from the same name"))
                elif gyear:
                    cands.append((f"{gyear:04d}-{mo:02d}-{day:02d}", "month.day in name, year from the group"))
                else:
                    cands.append((f"0000-{mo:02d}-{day:02d}", "month.day in name, year unknown"))
            r["date"], r["date_basis"] = max(cands) if cands else ("", "")

    # ---- one negotiation is one drafting period: split where dated files are > a year apart ----
    split = []
    for idxs in group_list:
        dated = sorted((i for i in idxs if rows[i]["date"] > "0001"), key=lambda i: rows[i]["date"])
        cuts = [dt.date.fromisoformat(rows[b]["date"]) for a, b in zip(dated, dated[1:])
                if (dt.date.fromisoformat(rows[b]["date"]) - dt.date.fromisoformat(rows[a]["date"])).days > MAX_GAP_DAYS]
        if not cuts:
            split.append(idxs); continue
        parts = [[] for _ in range(len(cuts) + 1)]
        for i in idxs:      # undated files stay with the latest period
            k = sum(dt.date.fromisoformat(rows[i]["date"]) >= c for c in cuts) if rows[i]["date"] > "0001" else len(cuts)
            parts[k].append(i)
        split += [p for p in parts if p]
    group_list = sorted(split, key=lambda ix: (label_of(rows[min(ix, key=lambda i: rows[i]["file"].lower())]["stem"]).lower(),
                                               min(rows[i]["date"] for i in ix)))

    # ---- copies of one draft, and the anonymisation lexicon they reveal ----
    copies, lex = set(), Counter()
    for idxs in group_list:
        by_key = defaultdict(list)
        for i in idxs:
            by_key[name_key(rows[i])].append(i)
        for same in by_key.values():
            for a in same:
                for b in same:
                    if b >= a:
                        continue
                    hunks = [h for _, h in doc_hunks(rows[a]["_paras"], rows[b]["_paras"]) if h.kind == "text"]
                    words = sum(sum(map(common.is_word, h.a + h.b)) for h in hunks)
                    if words / max(1, min(rows[a]["n_words"], rows[b]["n_words"])) >= COPY_MAX_CHANGE:
                        continue
                    copies.add((a, b))
                    for h in hunks:
                        # a word that only one copy has is never learned: dropping "prior" can be a real edit
                        if h.a and h.b and len(h.a) <= LEX_MAX_TOKENS and len(h.b) <= LEX_MAX_TOKENS:
                            lex[tuple(sorted((" ".join(h.a).lower(), " ".join(h.b).lower())))] += 1
    common.set_lexicon(lex)
    common.LEXICON_FILE.write_text(json.dumps(
        {"note": "substitutions seen between two anonymised copies of one draft; treated as noise in every diff",
         "pairs": [list(k) for k in sorted(lex)], "counts": [lex[k] for k in sorted(lex)]},
        indent=1, ensure_ascii=False), encoding="utf-8")

    groups = {}
    for gi, idxs in enumerate(group_list, 1):
        gid = f"G{gi:02d}"
        for i in idxs:
            rows[i]["group"] = gid

        # ---- versions ----
        vparent = {i: i for i in idxs}

        def vfind(x):
            while vparent[x] != x:
                vparent[x] = vparent[vparent[x]]; x = vparent[x]
            return x

        for a in idxs:
            for b in idxs:
                if b >= a or vfind(a) == vfind(b):
                    continue
                if (a, b) in copies or rows[a]["text_sha"] == rows[b]["text_sha"] or \
                        not doc_diff(rows[a]["_paras"], rows[b]["_paras"]).changed:
                    vparent[vfind(a)] = vfind(b)
        vers = defaultdict(list)
        for i in idxs:
            vers[vfind(i)].append(i)
        versions = []
        for vi in vers.values():
            rep = max(vi, key=lambda i: (rows[i]["n_words"], -rows[i]["n_redaction_tokens"], rows[i]["file"]))
            dates = sorted(rows[i]["date"] for i in vi if rows[i]["date"])
            versions.append(dict(rep=rep, files=sorted(vi, key=lambda i: rows[i]["file"]),
                                 date=dates[0] if dates else "",
                                 final=any(rows[i]["named_final"] for i in vi)))

        # ---- order ----
        order = sorted((v for v in versions if v["date"]),
                       key=lambda v: (v["date"], v["final"], rows[v["rep"]]["file"].lower()))
        cache = {}

        def cost(x, y):
            k = (x["rep"], y["rep"])
            if k not in cache:
                d = doc_diff(rows[x["rep"]]["_paras"], rows[y["rep"]]["_paras"])
                cache[k] = cache[k[::-1]] = d.words_added + d.words_deleted
            return cache[k]

        for v in sorted((v for v in versions if not v["date"]), key=lambda v: rows[v["rep"]]["file"].lower()):
            if not order:
                order, v["order_basis"] = [v], "no date in name"
            elif re.search(r"initial draft", rows[v["rep"]]["stem"], re.I):
                order, v["order_basis"] = [v] + order, "named initial draft"
            else:
                tag = vtag(rows[v["rep"]]["stem"])
                lo, hi = 0, len(order)
                for k, o in enumerate(order):          # V1.2 goes before V1.3, whatever the text says
                    t = vtag(rows[o["rep"]]["stem"])
                    if tag and t and t < tag:
                        lo = max(lo, k + 1)
                    if tag and t and t > tag:
                        hi = min(hi, k)
                best, best_pos = None, lo
                for pos in range(lo, max(lo, hi) + 1):
                    left = order[pos - 1] if pos else None
                    right = order[pos] if pos < len(order) else None
                    c = (cost(left, v) if left else 0) + (cost(v, right) if right else 0) \
                        - (cost(left, right) if left and right else 0)
                    if best is None or c < best:
                        best, best_pos = c, pos
                order = order[:best_pos] + [v] + order[best_pos:]
                v["order_basis"] = "no date in name: placed where it adds the least change"
        for k, v in enumerate(order, 1):
            v.setdefault("order_basis", "date in file name")
            for i in v["files"]:
                rows[i].update(version=f"{gid}-v{k:02d}", version_order=k, order_basis=v["order_basis"],
                               is_representative=(i == v["rep"]),
                               duplicate_of="" if i == v["rep"] else rows[v["rep"]]["file"])
        groups[gid] = dict(
            label=label_of(rows[order[0]["rep"]]["stem"]), title=rows[order[-1]["rep"]]["title"],
            type=rows[idxs[0]]["type"], ordinal=rows[idxs[0]]["ordinal"],
            n_files=len(idxs), n_versions=len(order),
            versions=[dict(version=f"{gid}-v{k:02d}", date=v["date"], order_basis=v["order_basis"],
                           named_final=v["final"], representative=rows[v["rep"]]["file"],
                           files=[rows[i]["file"] for i in v["files"]]) for k, v in enumerate(order, 1)])

    cols = ["group", "version", "version_order", "file", "is_representative", "duplicate_of", "type", "ordinal",
            "title", "date", "date_basis", "order_basis", "named_final", "copy_suffix", "n_paragraphs", "n_words",
            "n_redaction_tokens", "tracked_insertions", "tracked_deletions", "n_comments", "text_sha"]
    rows.sort(key=lambda r: (r["group"], r["version_order"], not r["is_representative"], r["file"]))
    with open(TABLES / "inventory.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)
    (DATA / "groups.json").write_text(json.dumps(groups, indent=1, ensure_ascii=False), encoding="utf-8")

    print(f"{n} files -> {len(groups)} groups, {sum(g['n_versions'] for g in groups.values())} unique versions; "
          f"{len(copies)} copy pairs, {len(lex)} lexicon entries")
    for gid, g in groups.items():
        print(f"{gid} {g['type']:9s} {g['ordinal']:7s} files={g['n_files']:2d} versions={g['n_versions']:2d}  {g['label']}")


if __name__ == "__main__":
    main()
