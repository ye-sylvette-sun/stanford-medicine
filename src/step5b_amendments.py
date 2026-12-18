"""Step 5b — AI-JUDGED: what each amendment provision does, and what each change between its drafts did.

Like step 5, this needs a model's judgment and so runs as clean Claude Code sessions
in a container (see container.py), one per amendment:

  output/llm_ws/amendments/<G>/        -> /work      about.json, drafts/, items/part_NN.txt;
                                                     the session writes judgments_NNN.json
  output/llm_ws/amendments/_task/<G>/  -> /opt/task  the prompts and the ids to answer

The items are the ones step 4b found (output/intermediate/amendment_events.json):
every numbered provision of the last draft, and every part of the amendment that
differs between two consecutive drafts, attached exhibits included. There is no
template to compare with and the agreement being amended is not in the data, so the
session sees the amendment's drafts only.

The areas a judgment may name (term, price and payment, scope and service, legal terms,
parties and notices, the amendment's own mechanics) are fixed in the prompt: they are
the distinction raised in the 2026-12-02 meeting, commercial terms against
foundational legal ones.

Afterwards this script only collects: it checks every judgment against the allowed
values and writes output/intermediate/amendment_judgments.csv. It changes no judgment.

    python src/step5b_amendments.py --only G09      # one amendment
    python src/step5b_amendments.py                 # all; finished ones are kept
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import container
from common import CONTRACTS, DATA, ROOT
from step5_direction import PART_CHARS, text_of, wrap

STEP, PREFIX = "amendments", "judgments"
PROMPTS = ROOT / "prompts" / "amendments"
AREAS = ["term", "price_payment", "scope_service", "legal_terms", "parties_notices", "amendment_mechanics"]
ALLOWED = {"area": set(AREAS), "confidence": {"high", "medium", "low"},
           "real_change": {True, False}, "substantive": {True, False}}
FAVOURS = {"change": {"stanford", "counterparty", "neutral", "mixed"},
           "provision": {"stanford", "counterparty", "neutral", "mixed", "unclear"}}
KEYS = ["what_changed", "real_change", "area", "favours", "confidence", "substantive", "reason"]
PART_NAME = {"title": "the title", "parties": "the parties paragraph", "recital": "a recital",
             "provision": "a numbered provision", "attachment": "an attached exhibit"}


def provision_text(p, n_drafts):
    return "\n".join([f"===== ITEM {p['id']} =====", "kind: provision", f"part: {p['label']}",
                      *([f"names in the Agreement: {p['target']}"] if p["target"] else []),
                      f"in the first draft: {'yes' if p['in_first_draft'] else 'no'}", "",
                      f"--- TEXT (draft {n_drafts}, the last) ---", wrap(p["text"]), ""]) + "\n"


def change_text(e):
    d = e["draft"]
    out = [f"===== ITEM {e['id']} =====", "kind: change",
           f"part: {PART_NAME[e['kind']]}: {e['part']}",
           *([f"names in the Agreement: {e['target']}"] if e["target"] and e["kind"] == "provision" else []),
           f"event: {e['event']}",
           f"draft: {d} (compared with draft {d - 1}); files drafts/draft_{d - 1:02d}.txt and drafts/draft_{d:02d}.txt",
           f"differences counted: {e['edits']} in {e['places']} place(s)", ""]
    if e["event"] == "attachment_changed":
        return "\n".join(out + ["--- CHANGED PLACES ---", wrap(e["marked"]), ""]) + "\n"
    if e["before"] is not None:
        out += [f"--- BEFORE (draft {d - 1}) ---", wrap(e["before"]), ""]
    else:
        out += ["--- BEFORE: no such part ---", ""]
    if e["after"] is not None:
        out += [f"--- AFTER (draft {d}) ---", wrap(e["after"]), ""]
    else:
        out += ["--- AFTER: the part is gone ---", ""]
    if e["marked"]:
        out += ["--- MARKED ---", wrap(e["marked"]), ""]
    return "\n".join(out) + "\n"


def items_of(g):
    """[(id, kind, text)] for one amendment: the provisions of the last draft, then the changes in draft order."""
    n = len(g["drafts"])
    return [(p["id"], "provision", provision_text(p, n)) for p in g["provisions"]] + \
           [(e["id"], "change", change_text(e)) for e in sorted(g["events"], key=lambda e: e["draft"])]


def stage(gid, g):
    """Lay out one amendment's workspace: its drafts, and the items in parts."""
    items = items_of(g)
    parts, size = [[]], 0
    for i, _, t in items:
        if parts[-1] and size + len(t) > PART_CHARS:
            parts.append([])
            size = 0
        parts[-1].append((i, t))
        size += len(t)
    ids = [i for i, _, _ in items]
    ws = container.stage(STEP, gid, PROMPTS, {
        "n_items": len(ids), "n_parts": len(parts), "n_drafts": len(g["drafts"]),
        "n_provisions": len(g["provisions"]), "n_changes": len(g["events"])}, ids)

    def put(name, text):
        (ws / name).parent.mkdir(exist_ok=True)
        (ws / name).write_text(text, encoding="utf-8", newline="\n")

    for d in g["drafts"]:
        put(f"drafts/draft_{d['draft']:02d}.txt", text_of(CONTRACTS / d["file"]))
    for n, part in enumerate(parts, 1):
        put(f"items/part_{n:02d}.txt", "\n".join(t for _, t in part))
    put("about.json", json.dumps({
        "amendment_title": g["title"],
        "drafts": [{"draft": d["draft"], "file": f"drafts/draft_{d['draft']:02d}.txt",
                    "date": d["date"] if d["date"] > "0001" else None} for d in g["drafts"]],
        "n_items": len(ids),
        "parts": [{"file": f"items/part_{n:02d}.txt", "write_to": f"{PREFIX}_{n:03d}.json",
                   "ids": [i for i, _ in part]} for n, part in enumerate(parts, 1)],
    }, indent=1, ensure_ascii=False))
    container.check_lines(ws)


def collect(events):
    """Every judgment beside the item it is about. Values outside the allowed sets are flagged, not fixed."""
    rows = []
    for gid, g in events.items():
        got = container.answers(STEP, gid, PREFIX)
        for i, kind, _ in items_of(g):
            j = got.get(i)
            row = dict(group=gid, id=i, kind=kind, judged=j is not None)
            if j is not None:
                bad = sorted({k for k, ok in ALLOWED.items() if j.get(k) not in ok} | {k for k in KEYS if k not in j}
                             | ({"favours"} if j.get("favours") not in FAVOURS[kind] else set()))
                row.update({k: j.get(k, "") for k in KEYS}, invalid_fields=" ".join(bad))
            rows.append(row)
    with open(DATA / "amendment_judgments.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, ["group", "id", "kind", "judged", *KEYS, "invalid_fields"], restval="")
        w.writeheader()
        w.writerows(rows)
    print(f"{sum(r['judged'] for r in rows)}/{len(rows)} items judged -> output/intermediate/amendment_judgments.csv")
    for r in rows:
        if r.get("invalid_fields"):
            print(f"  ! value outside the allowed set: {r['group']} {r['id']}: {r['invalid_fields']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", action="append", help="amendment id, e.g. G09 (repeatable)")
    ap.add_argument("--parallel", type=int, default=3)
    ap.add_argument("--collect-only", action="store_true")
    ap.add_argument("--stage-only", action="store_true", help="lay out the workspaces and stop: nothing is run")
    args = ap.parse_args()

    events = json.loads((DATA / "amendment_events.json").read_text(encoding="utf-8"))
    gids = [g for g in events if not args.only or g in args.only]
    todo = [g for g in gids if not container.finished(STEP, g, PREFIX, [i for i, _, _ in items_of(events[g])])]
    if todo and not args.collect_only:
        for g in todo:
            stage(g, events[g])
        if args.stage_only:
            return
        container.run_step(STEP, PREFIX, PROMPTS, [DATA / "amendment_events.json"], todo, args.parallel,
                           kept=[g for g in gids if g not in todo])
    collect(events)


if __name__ == "__main__":
    main()
