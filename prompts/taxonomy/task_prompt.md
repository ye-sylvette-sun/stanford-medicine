# The task

A study compared the successive drafts of several services agreements with each other and with the customer's standard template, and recorded every change clause by clause. The customer is an academic medical centre, called Entity in the documents; the other party is a supplier, called Vendor. Each change was described separately by a reviewer who saw one negotiation at a time, so the labels the reviewers gave do not form one scheme: the same kind of change has several names, and some names are narrower than others.

`items/part_01.json` … `items/part_{n_parts}.json` hold {n_items} changes. Your job is to turn the reviewers' labels into one taxonomy of kinds of change, and to assign every change to it.

Each item has:

- `id`: use it unchanged in your output.
- `clause`: the clause's number and heading in the template, or its opening words.
- `event`: `first_draft_differs_from_template`, `clause_in_first_draft_not_in_template`, `clause_changed` (between two drafts), `clause_inserted` or `clause_removed`.
- `what_changed`: the reviewer's one-sentence description of the change.
- `reviewer_label`: the reviewer's own name for the kind of change.
- `substantive`: whether the reviewer thought the change alters a right, an obligation, an allocation of risk, a price, a payment term, a duration or a remedy.

## The taxonomy

Read all the items first. Then write `taxonomy.json`: a JSON array of categories, each `{"category": "…", "definition": "…", "includes": "…", "excludes": "…"}`.

- A category is a kind of change: what was done to the contract. It is not a clause or a topic ("indemnity"), and not a direction ("favours the supplier"). The same category should be able to occur in different clauses, and a clause can see changes of different categories.
- Between 8 and 16 categories. Fewer, broader categories are better than many thin ones, as long as changes a contracts lawyer would treat differently stay apart.
- Categories must not overlap. `definition` is one sentence. `includes` and `excludes` say in a few words where the border with the nearest other categories runs.
- Names are two to five words, lower case, and do not name the parties or any one deal.
- Every item must fit one category without strain. Do not create a catch-all such as "other"; if a few items fit nowhere, the taxonomy is missing a category.

## The assignments

Then assign every item to exactly one category. Decide from `what_changed` first; `reviewer_label` is a hint, and two items with the same label may belong in different categories. Where an item combines several kinds of change, choose the one that matters most to the parties' positions.

Write one file per part: the assignments for `items/part_01.json` go to `assignments_001.json`, those for `part_02` to `assignments_002.json`, and so on. Each file is a JSON array of objects with exactly these keys, `category` spelled exactly as in `taxonomy.json`:

```json
{"id": "…", "category": "…"}
```

Write `taxonomy.json` before the first assignments file, and do not change it afterwards. Every id must appear exactly once across the assignment files; an id left out is read as unanswered. When every id is written, reply with the number of items assigned.
