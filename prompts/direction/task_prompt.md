# The task

The working directory holds one negotiation between hospital entities of an academic medical centre ("Stanford", the customer) and a supplier of services (the "counterparty").

- In the documents the customer is called **Entity**. The supplier is called **Vendor**; some drafts rename it Contractor or Service Provider.
- `template.txt` is the customer's own standard Services Agreement, the form its drafts start from. Lines in capitals inside square brackets are drafting notes to the customer's own staff.
- `drafts/draft_01.txt`, `draft_02.txt`, … are the successive drafts of this negotiation, oldest first. `about.json` lists them with their dates.
- Nobody recorded which side wrote a draft or asked for a change. A draft can mix changes from both sides.

`changes/part_01.txt` … `changes/part_{n_parts}.txt` hold {n_changes} changes found by comparing these documents clause by clause. `about.json` lists which ids are in which part. Judge every one of them.

In every text file here, long paragraphs are wrapped onto several lines, and a blank line separates paragraphs.

## What an item is

Each change starts with a line `===== CHANGE <id> =====`, followed by:

- `clause`: the clause's number in the template and its heading, or its opening words, and whether the template has this clause.
- `event`, and which documents are compared:
  - `first_draft_differs_from_template`: BEFORE is the template's wording, AFTER is the first draft's.
  - `clause_in_first_draft_not_in_template`: the first draft has a clause that matched no template clause. There is no BEFORE.
  - `clause_changed`: BEFORE is the previous draft's wording, AFTER is this draft's.
  - `clause_inserted`: this draft has a clause the previous draft did not. There is no BEFORE.
  - `clause_removed`: the previous draft had a clause this draft does not. There is no AFTER.
- `BEFORE`, `AFTER`: the full text of the clause on each side.
- `MARKED`, when both sides exist: the clause with the differences marked, `[-removed words-]` and `{+added words+}`. It is a guide to where the differences are; BEFORE and AFTER are the text.

You may read `template.txt` and the drafts for context: a defined term, a cross-reference, where a clause sits. A clause listed as inserted, removed or not in the template may have a counterpart elsewhere under another heading; look before you treat it as new or gone.

## Anonymisation

The documents were anonymised before you got them, and not consistently. Names, places and amounts appear as tokens such as `[ENTITY 1]`, `[FINANCIAL AMOUNT REMOVED]`, "Entity A", "Location", "Entity Email Address", and the same value can be a token in one draft and plain text or blank in the next. A difference that is only this is not a change to the contract.

## What to decide for each item

1. `what_changed`: one sentence, at most 40 words, saying concretely what is different.
2. `real_change`: `true` if the wording of the contract changed. `false` if, on reading it, the difference is only anonymisation, numbering, layout, or the same text restated or moved.
3. `favours`: whose legal or commercial position is better after the change than before.
   - `"stanford"`: the change gives the customer more rights, protection, money or flexibility, or puts more obligation, risk or cost on the supplier.
   - `"counterparty"`: the reverse.
   - `"neutral"`: neither side's position moves. Clarifications, corrections, facts of the deal filled in (names, dates, a description of the services), tidier drafting, administrative mechanics that bind both sides alike.
   - `"mixed"`: the item holds separate shifts in both directions and neither clearly outweighs the other.
   Judge what the change does, not who you think wrote it: a party sometimes concedes a point. For a clause with no BEFORE, compare the agreement with the clause against the agreement without it; for one with no AFTER, the reverse. When `real_change` is `false`, use `"neutral"`.
4. `confidence` in `favours`: `"high"`, `"medium"` or `"low"`.
5. `substantive`: `true` if the change alters a right, an obligation, an allocation of risk, a price, a payment term, a duration or a remedy; `false` if it does not.
6. `change_type`: a label of two to six words for the kind of change, general enough to apply to other clauses and other contracts, in lower case. Do not name the parties or this deal. Use the same label for changes of the same kind.
7. `reason`: at most 30 words on why `favours` is what it is.

## Output

Write one file per part: the judgments for `changes/part_01.txt` go to `judgments_001.json`, those for `part_02` to `judgments_002.json`, and so on (`about.json` gives the names). Each file is a JSON array of objects with exactly these keys:

```json
{"id": "…", "what_changed": "…", "real_change": true, "favours": "stanford", "confidence": "high", "substantive": true, "change_type": "…", "reason": "…"}
```

Write a file as soon as its part is judged and do not modify a file once written. Every id listed in `about.json` must appear exactly once across the files; an id left out is read as unanswered, not as neutral. When every id is written, reply with the number of items judged.
