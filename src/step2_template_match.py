"""Step 2 — which template, if any, each document was built on.

No model. A template paragraph counts as present in a document when at least
half of its word 3-grams occur in the document (3-grams, not longer, so that a
renamed party — Vendor→Contractor — does not hide the paragraph).

  template_coverage   share of the template's words that sit in paragraphs present in the document
  body_coverage       share of the document's main body (up to the signature block) that
                      sits in paragraphs present in the template
  score               harmonic mean of the two. Either one alone misleads: a short template
                      made of boilerplate is "covered" by any long agreement, and a short
                      document made of boilerplate is "covered" by any long template.

A group gets the template with the highest mean score over its versions:
"match" from 0.60, "partial" from 0.35, otherwise none.

Writes output/tables/template_match.csv and output/intermediate/group_templates.json.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CONTRACTS, DATA, TABLES, TEMPLATES, is_instruction, is_placeholder, is_redaction, tokens
from docx_text import read_paragraphs

N = 3
PARA_PRESENT = 0.5
MIN_PARA_TOKENS = 12
MATCH, PARTIAL = 0.60, 0.35


def grams(text):
    t = [x.lower() for x in tokens(text) if x[0].isalnum() or x[0] == "["]
    t = [x for x in t if not (is_redaction(x) or is_placeholder(x))]
    return t, {tuple(t[i:i + N]) for i in range(len(t) - N + 1)}


def profile(path, body_only=False):
    """[(n_tokens, gram set)] for each substantive paragraph, and the union of all grams."""
    paras, union = [], set()
    for p in read_paragraphs(path):
        if body_only and p.text.strip().upper().startswith("IN WITNESS WHEREOF"):
            break
        if is_instruction(p.text):
            continue
        t, g = grams(p.text)
        union |= g
        if len(t) >= MIN_PARA_TOKENS:
            paras.append((len(t), g))
    return paras, union


def coverage(paras, other_union):
    total = sum(n for n, _ in paras)
    hit = sum(n for n, g in paras if g and len(g & other_union) / len(g) >= PARA_PRESENT)
    return hit / total if total else 0.0


def main():
    templates = {f.name: profile(f) for f in sorted(TEMPLATES.iterdir())}
    groups = json.loads((DATA / "groups.json").read_text(encoding="utf-8"))
    rows, by_group = [], defaultdict(lambda: defaultdict(list))
    for gid, g in groups.items():
        for v in g["versions"]:
            f = CONTRACTS / v["representative"]
            d_paras, d_union = profile(f)
            b_paras, _ = profile(f, body_only=True)
            scores = []
            for name, (t_paras, t_union) in templates.items():
                tc, bc = coverage(t_paras, d_union), coverage(b_paras, t_union)
                sc = 2 * tc * bc / (tc + bc) if tc + bc else 0.0
                scores.append((sc, tc, bc, name))
                by_group[gid][name].append(sc)
            scores.sort(reverse=True)
            rows.append(dict(group=gid, version=v["version"], file=v["representative"],
                             best_template=scores[0][3], score=round(scores[0][0], 3),
                             template_coverage=round(scores[0][1], 3), body_coverage=round(scores[0][2], 3),
                             second_template=scores[1][3], second_score=round(scores[1][0], 3)))
    with open(TABLES / "template_match.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, list(rows[0])); w.writeheader(); w.writerows(rows)

    assigned = {}
    for gid, g in groups.items():
        means = sorted(((sum(v) / len(v), k) for k, v in by_group[gid].items()), reverse=True)
        (m1, t1), (m2, t2) = means[0], means[1]
        strength = "match" if m1 >= MATCH else "partial" if m1 >= PARTIAL else "none"
        assigned[gid] = dict(label=g["label"], type=g["type"], n_files=g["n_files"], n_versions=g["n_versions"],
                             strength=strength, template=t1 if strength != "none" else None,
                             score=round(m1, 3), best_candidate=t1, runner_up=t2, runner_up_score=round(m2, 3))
        print(f"{gid} {g['type']:9s} v={g['n_versions']:2d} {g['label'][:38]:38s} "
              f"{m1:.2f} {t1[:34]:34s} | {m2:.2f} {t2[:28]:28s} -> {strength}")
    (DATA / "group_templates.json").write_text(json.dumps(assigned, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
