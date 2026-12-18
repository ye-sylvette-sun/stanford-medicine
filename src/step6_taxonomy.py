"""Step 6 — AI-JUDGED: one taxonomy of kinds of change, from step 5's free-text labels.

Step 5 gave every change a free-text `change_type`, one negotiation per session, so
the labels do not form one scheme. Here ONE clean containerised session (see
container.py; same rules as step 5) reads all the changes step 5 called real, writes
a taxonomy, and assigns every change to it.

  output/llm_ws/taxonomy/all/        -> /work      items/part_NN.json; the session writes
                                                   taxonomy.json and assignments_NNN.json
  output/llm_ws/taxonomy/_task/all/  -> /opt/task  the prompts and the ids to answer

The session sees each change's clause, event, description, the reviewer's label and
whether it was called substantive. It does not see which side the change favours, and
it does not see the contract text.

Afterwards this script only collects: it writes output/intermediate/taxonomy.json (the
session's categories, each change's category, and any category it used that is not in
its own taxonomy). It changes no assignment.

    python src/step6_taxonomy.py
"""
import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import container
from common import DATA, ROOT

STEP, SID, PREFIX = "taxonomy", "all", "assignments"
PROMPTS = ROOT / "prompts" / "taxonomy"
PER_PART = 60


def items():
    """The changes step 5 called real, with what the taxonomy session may see of them."""
    events = json.loads((DATA / "change_events.json").read_text(encoding="utf-8"))
    about = {(g, e["id"]): e for g, v in events.items() for e in v["events"]}
    rows = list(csv.DictReader(open(DATA / "direction_judgments.csv", encoding="utf-8-sig")))
    if any(r["judged"] != "True" for r in rows) or len(rows) != len(about):
        sys.exit("step 5 is not complete for the current changes; finish it first.")
    return [dict(id=f"{r['group']}:{r['id']}", clause=about[r["group"], r["id"]]["clause"][:150],
                 event=about[r["group"], r["id"]]["event"], what_changed=r["what_changed"],
                 reviewer_label=r["change_type"], substantive=r["substantive"] == "True")
            for r in rows if r["real_change"] == "True"]


def stage(its):
    parts = [its[i:i + PER_PART] for i in range(0, len(its), PER_PART)]
    ws = container.stage(STEP, SID, PROMPTS, {"n_items": len(its), "n_parts": f"{len(parts):02d}"},
                         [i["id"] for i in its])
    (ws / "items").mkdir()
    for n, part in enumerate(parts, 1):
        (ws / "items" / f"part_{n:02d}.json").write_text(
            json.dumps(part, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    container.check_lines(ws)


def collect(its):
    f = container.ws_dir(STEP, SID) / "taxonomy.json"
    if not f.is_file():
        sys.exit(f"no taxonomy.json in {f.parent}")
    categories = json.loads(f.read_text(encoding="utf-8"))
    names = {c.get("category") for c in categories}
    got = {i: r.get("category") for i, r in container.answers(STEP, SID, PREFIX).items()}
    assigned = {i["id"]: got[i["id"]] for i in its if got.get(i["id"]) is not None}
    outside = sorted(i for i, c in assigned.items() if c not in names)
    (DATA / "taxonomy.json").write_text(json.dumps(
        dict(categories=categories, assignments=assigned, category_not_in_taxonomy=outside),
        indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(categories)} categories; {len(assigned)}/{len(its)} changes assigned "
          f"-> output/intermediate/taxonomy.json")
    for i in outside:
        print(f"  ! category not in the taxonomy: {i}: {assigned[i]!r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--collect-only", action="store_true")
    args = ap.parse_args()
    its = items()
    done = container.finished(STEP, SID, PREFIX, [i["id"] for i in its]) and \
        (container.ws_dir(STEP, SID) / "taxonomy.json").is_file()
    if not done and not args.collect_only:
        stage(its)
        container.run_step(STEP, PREFIX, PROMPTS, [DATA / "direction_judgments.csv"], [SID], parallel=1)
    collect(its)


if __name__ == "__main__":
    main()
