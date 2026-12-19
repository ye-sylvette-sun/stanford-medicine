# Which template clauses get changed in negotiation

Code for a study of contract negotiations at Stanford Medicine. The question: for each
clause of a contract template, how often is it changed, in how many documents, and in
how many negotiations? And for each change: which side is better off after it, and what
kind of change is it?

Input: a set of contract templates and anonymised drafts of negotiated contracts (several
drafts per negotiation). The pipeline groups the drafts into negotiations, finds the
template each one is built on, cuts template and drafts into clauses, counts the changes,
and has a model read each change. Amendments, which have no template, are analysed on
their own.

> **This repository holds the code and the prompts only.** The contracts are
> confidential, so the input files, every output (tables, report, model transcripts) and
> the results are not here. The code runs once the two input folders are in place.

## Where a model is used, and where it is not

Steps 1 to 4b and the report (7) are rule-based Python. No language model reads, labels
or judges any contract in them, and the counts come from them alone.

Steps 5, 5b and 6 (which side a change favours, what kind of change it is, what an
amendment provision does) need judgement, so they are done by a model, under one rule:
**every AI-judged step runs as a clean Claude Code session in a container, with full
logs.** Nothing judged by a model enters the results any other way. In the report these
parts carry the tag "judged by a model".

## Layout

```
Contract Templates for AI Project/   the templates (.docx / .dotx)         not in the repository
Redacted V2/                         the anonymised drafts (.docx)         not in the repository
filename_tokens.local.txt            optional, see "Rules"                 not in the repository
output/                              everything the pipeline writes        not in the repository

src/
  common.py               paths, text normalisation, the diff, the anonymisation-noise rules
  docx_text.py            paragraphs of a .docx, with heading style and list numbering
  step1_inventory.py      1.  group files into negotiations, merge copies, order the drafts   (no model)
  step2_template_match.py 2.  which template each negotiation is built on                     (no model)
  step3_clauses.py        3.  cut template and drafts into clauses, align them                (no model)
  step4_stats.py          4.  count the changes per template clause                           (no model)
  step4b_amendments.py    4b. the amendments: recitals, numbered provisions, exhibits         (no model)
  step5_direction.py      5.  what each change did, one session per negotiation               (AI)
  step6_taxonomy.py       6.  one taxonomy of the kinds of change, one session                (AI)
  step5b_amendments.py    5b. what each amendment provision and change did                    (AI)
  container.py            the only code that starts a model: container, credential, logs, manifest
  step7_report.py         7.  the report page and the tables of what the model judged         (no model)
  step8_review.py         8.  a simple page and a spreadsheet for a person to review          (no model)
  run_all.py              steps 1 to 4b, 7 and 8

prompts/<step>/           system_prompt.md and task_prompt.md of steps 5, 6 and 5b
                          (direction/, taxonomy/, amendments/)

docker/
  Dockerfile              the judging sandbox, base pinned by digest
  requirements.lock.txt   the resolved Python closure, one sha256 per wheel
  lockgen.py              regenerates the lock
  isolation.py            what a session may see: tools, path hook, environment
  classify_one.py         the only code that runs inside the container
```

## Run

Requirements: Python 3.13 and `pip install -r requirements.txt` (`lxml`, `openpyxl`).
Steps 5, 5b and 6 also need Docker, the image, and a Claude Code subscription token.

```
python src/run_all.py                # steps 1 to 4b, the report and the review page; about one minute
python src/step5_direction.py        # AI: one clean session per negotiation; finished ones are kept
python src/step6_taxonomy.py         # AI: one clean session, a taxonomy of kinds of change
python src/step5b_amendments.py      # AI: one clean session per amendment; finished ones are kept
python src/step7_report.py           # rebuild the page and the judged tables
python src/step8_review.py           # rebuild the review page and the spreadsheet
```

Every step can be run on its own; each reads the previous step's output.

For the AI-judged steps:

```
docker build -t stanford-medicine-judge:0.2.199 docker
cp .env.example .env                 # then put the token from `claude setup-token` in it
```

The runs go on the Claude Code subscription. The only credential passed into a container
is `CLAUDE_CODE_OAUTH_TOKEN` (if it is not set, the subscription login file
`~/.claude/.credentials.json` is mounted read-only instead). The driver stops if the
value is not an OAuth token (`sk-ant-oat…`), and an `ANTHROPIC_API_KEY` on the host
never reaches a session.

## Outputs (`output/`, not in the repository)

| Where | Content |
|---|---|
| `report.html` | The result as one page: the template as a heat-map, the counts per clause, the changes behind them, the model's readings. Self-contained, opens from disk. |
| `review.html` | The page for a person checking the model: each negotiation built on a template, its drafts, every change from one draft to the next with the differences highlighted, and beside each change the model's reading (real or not, which side is better off, kind of change). A few summary tables on top. |
| `files_and_templates.xlsx` | Every negotiation with its template (or "no template"), and every file with its negotiation and draft number. |
| `tables/inventory.csv` | Every file: negotiation, unique draft, order, date and how it was derived, copy of which file, tracked changes and comments left in the file. |
| `tables/template_match.csv` | Every unique draft against its best and second-best template. |
| `tables/clause_stats.csv` | One row per template clause: the counts. |
| `tables/clause_versions.csv` | One row per clause per draft: status against the template and against the draft before. |
| `tables/added_clauses.csv` | Main-body clauses that match no template clause, grouped when the same clause recurs across negotiations. |
| `tables/version_changes.csv` | For every negotiation: how much each draft changed from the one before. |
| `tables/judged_changes.csv` | AI-judged. One row per change in the negotiations built on a template: real or not, who is better off, confidence, substantive, category, what changed, why. |
| `tables/taxonomy.csv` | AI-judged. The categories of change, with definitions and counts. |
| `tables/direction_by_clause.csv` | Counts of the above per template clause. |
| `tables/amendment_provisions.csv` | Partly AI-judged. One row per numbered provision of an amendment's last draft: the section or exhibit it names (by pattern), how often it changed between drafts, and the model's reading. |
| `tables/amendment_changes.csv` | Partly AI-judged. One row per part of an amendment that differs between two consecutive drafts: size in edits and words, and the model's reading. |
| `intermediate/` | What one step hands to the next (`groups.json`, `clauses.json`, `change_events.json`, the collected judgments, …). |
| `llm_logs/<step>/` | Steps 5, 6 and 5b: per session `<id>.trajectory.jsonl` (full transcript), `<id>.json` (session record), `<id>.container.log`; per run a `run_manifest_<UTC>.json`; `source/`, the code and prompts as run. |
| `llm_ws/<step>/<id>/` | What each session saw and what it wrote; `_task/<id>/` holds its prompts. |

## The counts (steps 1 to 4)

Two comparisons are kept apart.

- **Against the template**: a draft's wording of a clause against the template's. What
  the first draft already changes is drafting (or a template revised since), not
  negotiation the files show.
- **Between drafts**: each unique draft against the one before it in the same negotiation.

For each template clause, between drafts:

1. **edits**: changed spans of text, summed over all drafts;
2. **documents**: unique drafts that changed the clause relative to the draft before;
3. **negotiations**: negotiations in which at least one draft did.

Also: in how many negotiations the first and the last draft differ from the template,
and for each draft that changed a clause, whether it left the clause with fewer or more
words different from the template (toward / away). The template is the customer's own
paper, so that hints at direction, but it is word counting, not a reading of whom a
change favours.

### Rules

- **Text**: `word/document.xml`, tracked insertions kept, tracked deletions dropped.
- **Negotiation**: files of the same type (agreement / n-th amendment / statement of
  work, from the title) that share at least half of their deal-specific paragraphs; a
  group whose dated files are more than a year apart is split.
- **Unique draft**: files whose names differ only by a copy suffix or a token such as
  `DRAFT`, and whose text differs by under 5% of words, or whose only differences are
  noise. Further file-name tokens of this kind that belong to the data can be listed in
  `filename_tokens.local.txt`, one per line.
- **Order**: last date in the file name; `V1.2` before `V1.3`; an undated file goes
  where it adds the least change.
- **Template match**: for each paragraph, the share of its word 3-grams found in the
  other document; the score is the harmonic mean of template coverage and body coverage.
  Match from 0.60, partial from 0.35.
- **Clause**: a level-2 numbered section with its sub-paragraphs, found by the Word
  heading styles; article headings, recitals and exhibit sections are clauses too. A
  draft's clause joins the template clause it is at least half similar to; neighbours
  with no heading of their own are folded in when a draft has split one section into
  several paragraphs.
- **Not a change**: redaction tokens and substitutions the anonymiser is seen to make
  between two copies of one draft; a real name in the template against its anonymised
  form; filled-in template blanks; a term renamed five or more times in one document
  (Vendor→Contractor); capitalisation; punctuation. Optional template text that a draft
  does not use is not a change either.

## Steps 5 and 6: what each change did (AI-judged)

**Unit.** Step 4 writes `intermediate/change_events.json`: every change in the title,
opening paragraphs and main body of the negotiations built on a template. There are five
kinds: the first draft differs from the template; a clause in the first draft matches no
template clause; a clause changed between two drafts; a clause inserted; a clause
removed. Exhibits are left out. One session judges one negotiation. A session is
agentic: it reads the list of changes in parts, looks things up in the template and the
drafts as it sees fit, and writes its judgments part by part. Changes of one negotiation
are therefore judged in one context, not independently.

**What the session sees.** `/work` holds only that negotiation: `template.txt`, the
drafts as text, `about.json`, and `changes/part_NN.txt` (each change with its BEFORE,
AFTER and a marked-up diff). Long paragraphs are wrapped, because the Read tool cuts a
line at 2,000 characters without saying so.

**What it writes**, per change: `what_changed`; `real_change` (false when the difference
is only anonymisation or layout); `favours` (`stanford` / `counterparty` / `neutral` /
`mixed`); `confidence`; `substantive`; a free-text `change_type`; `reason`. The script
then checks the values against the allowed sets. It changes no judgment.

**Step 6** takes the free-text change types to one taxonomy: a single session reads
every real change's clause, description and label, without the contract text and without
knowing which side the change favours, writes the categories and assigns each change to
one. The taxonomy is induced by that one session, and a second run can cut the scheme
differently, so the categories are one reasonable grouping, not a fixed coding scheme.

## Steps 4b and 5b: the amendments

No template covers an amendment, and the agreement being amended may not be among the
files, so an amendment is read on its own.

**Step 4b (code).** An amendment is cut by its own layout: title, parties paragraph,
recitals, then each numbered provision between "THEREFORE" and the signature block with
the text that belongs to it (a restated section, a table), then each attached exhibit.
Parts are followed from draft to draft by the section or exhibit they name and by their
wording. One part that differs between two consecutive drafts is one change, however
many edits it holds; the same noise rules apply as for the agreements. The section or
exhibit a provision names is read from its first sentence by pattern.

**Step 5b (AI-judged).** One clean session per amendment, which sees only that
amendment's drafts. For each provision of the last draft and each change between drafts
the session gives `what_changed`, `real_change`, `area`, `favours`, `confidence`,
`substantive`, `reason`. The six areas are fixed in the prompt, not induced: term; price
and payment; scope and service levels; legal terms; parties and notices; the amendment's
own mechanics. For a provision, `favours` may be `unclear`: the wording it replaces is
in an agreement the session cannot see.

## How the AI-judged steps are isolated and recorded

**Isolation.** The image has no `~/.claude/settings.json`, no CLAUDE.md, no memory, no
skills, no MCP. The session gets its own system prompt in place of Claude Code's,
`setting_sources=[]`, the tools Read/Grep/Glob/Write only, and a hook that refuses any
path outside `/work`. The host mounts the workspace, the prompts (read-only) and the
entrypoint `docker/classify_one.py` (read-only). The design follows the
[contract-risk](https://github.com/ye-sylvette-sun/contract-risk) project
(`docker/judge_one.py`, `risk_detect/isolation.py`).

**Record.** Each run writes a manifest with the image id, the hashes of the Dockerfile,
the lock, the isolation code in the image, the entrypoint, every prompt, every input and
every staged file, and each session's outcome and transcript hash. The code and prompts
as run are copied to `llm_logs/<step>/source/`. The dollar figures in the logs are
Claude Code's list-price equivalents, not charges.

**Image and model.** The runs used `claude-opus-5-5` (effort high), which needs Claude
Code 2.1.280 or newer. `docker/` holds the recipe for `stanford-medicine-judge:0.2.199`:
an Ubuntu base pinned by digest and `claude-agent-sdk==0.2.199` (Claude Code 2.1.352),
hash-locked by `docker/lockgen.py` against the sha256 values pypi.org publishes.

## Limits

- **One model, one pass.** The readings in steps 5, 5b and 6 are not checked by a lawyer.
- **Anonymisation is inconsistent between drafts.** The same value is a token in one
  draft and plain text or blank in the next. The rules remove most of it, not all; it is
  worst in exhibit tables and in the amendments. The sessions are told about it and mark
  such differences as not real.
- **Who changed what is unknown.** Most files have their changes already accepted, and
  nothing records which side wrote a draft. `favours` says which side is better off
  after a change, not who asked for it.
- **The first draft in the files is not always the template as sent.** A first draft can
  already depart from the template.
- **A clause rewritten beyond half its words** shows as "not in the template" plus a
  template clause left unused.
- **Amendments.** A whole exhibit that changed is one change, so a rewritten rate table
  and a corrected date count the same. For an exhibit with many changed places the
  session is shown the first 1,500 words of them and told to compare the drafts for the
  rest.
- **Statements of work** and agreements on the counterparty's own paper are grouped and
  measured (`version_changes.csv`) but not analysed further.
