"""Run the rule-based steps in order: 1 to 4b, then the report (7) and the review page (8). No step here calls a model.

Steps 5, 5b and 6 are AI-judged and are run on their own, each in clean containers
(step5_direction.py, step5b_amendments.py, step6_taxonomy.py); the report includes their
judgments when they exist. After steps 1 to 4b change, the changes a model judged may no
longer be the ones the code finds: compare output/intermediate/change_events.json and
amendment_events.json with the hashes in the manifests before relying on old judgments.
"""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
for name in ("step1_inventory", "step2_template_match", "step3_clauses", "step4_stats", "step4b_amendments", "step7_report", "step8_review"):
    print(f"\n== {name}")
    module = importlib.import_module(name)
    if name == "step2_template_match":          # step 1 has just rewritten the lexicon the diff uses
        import common
        common.load_lexicon()
    module.main()
