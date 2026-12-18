"""Step 5 — AI-JUDGED: what each change did, and whose position it improved.

This step needs a model's judgment, so it does not run in whatever session is
editing this code. Each negotiation is judged by one clean Claude Code session in a
container (see container.py): no user settings, no CLAUDE.md, no memory, no skills,
no MCP, no network tools, and only that negotiation's files on its filesystem.

  output/llm_ws/direction/<G>/        -> /work      about.json, template.txt, drafts/,
                                                    changes/part_NN.txt; the session
                                                    writes judgments_NNN.json
  output/llm_ws/direction/_task/<G>/  -> /opt/task  the prompts and the ids to answer

The changes are the ones step 4 found in the title, recitals and main body
(output/intermediate/change_events.json). Exhibits are left out: price tables and
statements of work, where most remaining anonymisation noise sits.

Afterwards this script only collects: it checks every judgment against the allowed
values and writes output/intermediate/direction_judgments.csv. It changes no judgment.

    python src/step5_direction.py --only G13        # one negotiation
    python src/step5_direction.py                   # all; finished ones are kept
"""
import argparse
import csv
import json
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import container
from common import CONTRACTS, DATA, ROOT, TEMPLATES, norm
from docx_text import read_paragraphs

STEP, PREFIX = "direction", "judgments"
PROMPTS = ROOT / "prompts" / "direction"
ALLOWED = {"favours": {"stanford", "counterparty", "neutral", "mixed"},
           "confidence": {"high", "medium", "low"},
           "real_change": {True, False}, "substantive": {True, False}}
KEYS = ["what_changed", "real_change", "favours", "confidence", "substantive", "change_type", "reason"]
WRAP = 160                      # short lines: the Read tool cuts a line off at 2,000 characters
PART_CHARS = 40_000             # about 10k tokens of changes to a part


def wrap(text):
    """Paragraphs, each wrapped to short lines, a blank line between them. No word is split."""
    return "\n\n".join(textwrap.fill(p, WRAP, break_long_words=False, break_on_hyphens=False)
                       for p in text.split("\n") if p.strip())


def text_of(path):
    return wrap("\n".join(norm(p.text) for p in read_paragraphs(path))) + "\n"


def change_text(e, drafts):
    """One change as plain text: a header, then BEFORE / AFTER / MARKED as they apply."""
    side = {"template": "the template", **{f"draft {d['draft']}": f"draft {d['draft']}" for d in drafts}}
    out = [f"===== CHANGE {e['id']} =====",
           f"clause: {e['clause'][:150]}",
           f"clause is in the template: {'yes' if e['in_template'] else 'no'}",
           *([f"under template article: {e['under_article']}"] if e["under_article"] else []),
           f"event: {e['event']}",
           f"draft: {e['draft']} (compared with {side[e['compared_with']]})", ""]
    if e["before"] is not None:
        out += [f"--- BEFORE ({side[e['compared_with']]}) ---", wrap(e["before"]), ""]
    else:
        out += ["--- BEFORE: no such clause ---", ""]
    if e["after"] is not None:
        out += [f"--- AFTER (draft {e['draft']}) ---", wrap(e["after"]), ""]
    else:
        out += ["--- AFTER: clause is gone ---", ""]
    if e["marked"]:
        out += ["--- MARKED ---", wrap(e["marked"]), ""]
    return "\n".join(out) + "\n"


def stage(gid, g):
    """Lay out one negotiation's workspace: the template, the drafts, the changes in parts."""
    parts, size = [[]], 0
    for e in g["events"]:
        t = change_text(e, g["drafts"])
        if parts[-1] and size + len(t) > PART_CHARS:
            parts.append([])
            size = 0
        parts[-1].append((e["id"], t))
        size += len(t)
    ids = [e["id"] for e in g["events"]]
    ws = container.stage(STEP, gid, PROMPTS, {"n_changes": len(ids), "n_parts": len(parts)}, ids)

    def put(name, text):
        (ws / name).parent.mkdir(exist_ok=True)
        (ws / name).write_text(text, encoding="utf-8", newline="\n")

    put("template.txt", text_of(TEMPLATES / g["template"]))
    for d in g["drafts"]:
        put(f"drafts/draft_{d['draft']:02d}.txt", text_of(CONTRACTS / d["file"]))
    for n, part in enumerate(parts, 1):
        put(f"changes/part_{n:02d}.txt", "\n".join(t for _, t in part))
    put("about.json", json.dumps({
        "agreement_title": g["title"],
        "drafts": [{"draft": d["draft"], "file": f"drafts/draft_{d['draft']:02d}.txt",
                    "date": d["date"] if d["date"] > "0001" else None} for d in g["drafts"]],
        "n_changes": len(ids),
        "parts": [{"file": f"changes/part_{n:02d}.txt", "write_to": f"{PREFIX}_{n:03d}.json",
                   "ids": [i for i, _ in part]} for n, part in enumerate(parts, 1)],
    }, indent=1, ensure_ascii=False))
    container.check_lines(ws)


def collect(events):
    """Every judgment beside the change it is about. Values outside the allowed sets are flagged, not fixed."""
    rows = []
    for gid, g in events.items():
        got = container.answers(STEP, gid, PREFIX)
        for e in g["events"]:
            j = got.get(e["id"])
            row = dict(group=gid, id=e["id"], judged=j is not None)
            if j is not None:
                bad = sorted({k for k, ok in ALLOWED.items() if j.get(k) not in ok} | {k for k in KEYS if k not in j})
                row.update({k: j.get(k, "") for k in KEYS}, invalid_fields=" ".join(bad))
            rows.append(row)
    with open(DATA / "direction_judgments.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, ["group", "id", "judged", *KEYS, "invalid_fields"], restval="")
        w.writeheader()
        w.writerows(rows)
    print(f"{sum(r['judged'] for r in rows)}/{len(rows)} changes judged -> output/intermediate/direction_judgments.csv")
    for r in rows:
        if r.get("invalid_fields"):
            print(f"  ! value outside the allowed set: {r['group']} {r['id']}: {r['invalid_fields']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", action="append", help="negotiation id, e.g. G13 (repeatable)")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--collect-only", action="store_true")
    args = ap.parse_args()

    events = json.loads((DATA / "change_events.json").read_text(encoding="utf-8"))
    gids = [g for g in events if (not args.only or g in args.only) and events[g]["events"]]
    todo = [g for g in gids if not container.finished(STEP, g, PREFIX, [e["id"] for e in events[g]["events"]])]
    if todo and not args.collect_only:
        for g in todo:
            stage(g, events[g])
        container.run_step(STEP, PREFIX, PROMPTS, [DATA / "change_events.json"], todo, args.parallel,
                           kept=[g for g in gids if g not in todo])
    collect(events)


if __name__ == "__main__":
    main()
