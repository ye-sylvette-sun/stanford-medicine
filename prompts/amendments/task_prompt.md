# The task

The working directory holds one amendment to an existing agreement between hospital entities of an academic medical centre ("Stanford", the customer) and a supplier of goods or services (the "counterparty").

- In the documents the customer is called **Entity** (related hospital entities appear as Additional Entity, ENTITY 1, and the like). The supplier is called **Vendor**.
- "The Agreement" in these documents is the existing agreement that the amendment changes. **You do not have the Agreement**, only the amendment. What the Agreement said before is known only as far as the amendment itself shows it.
- `drafts/draft_01.txt`, `draft_02.txt`, … are the successive drafts of this amendment, oldest first, {n_drafts} in all. `about.json` lists them with their dates. A draft is the amendment's own text followed by the exhibits attached to it.
- Nobody recorded which side wrote a draft or asked for a change. A draft can mix changes from both sides.

`items/part_01.txt` … `items/part_{n_parts}.txt` hold {n_items} items: {n_provisions} provisions of the last draft and {n_changes} changes between drafts. `about.json` lists which ids are in which part. Judge every one of them.

In every text file here, long paragraphs are wrapped onto several lines, and a blank line separates paragraphs. Tables were flattened: each cell is a paragraph of its own.

## The two kinds of item

Each item starts with a line `===== ITEM <id> =====`.

**`kind: provision`** (ids ending in `-P`). One numbered provision of the amendment as it stands in the last draft, with the text that belongs to it (a restated section, a table). `TEXT` is that provision. The question is what this provision does to the Agreement.

**`kind: change`** (ids ending in `-d2`, `-d3`, …). One part of the amendment that differs between two consecutive drafts. `part` says which part: the title, the parties paragraph, a recital, a numbered provision, or an attached exhibit. `event` says what happened:

- `…_changed`: BEFORE is the previous draft's wording, AFTER is this draft's. `MARKED` shows the differences, `[-removed words-]` and `{+added words+}`; it is a guide to where they are. `[…]` stands for unchanged text left out.
- `…_inserted`: this draft has a part the previous draft did not. There is no BEFORE.
- `…_removed`: the previous draft had a part this draft does not. There is no AFTER.
- `attachment_changed`: an attached exhibit differs. Exhibits are long, so only the changed places are shown, each on a line starting with `@`, with the nearest heading above it where one was found. A line `[… N more changed places … not shown …]` means the rest is in the drafts: open the two drafts named in the item and compare that exhibit before you judge.

You may read the drafts for context. A part listed as inserted or removed may have a counterpart elsewhere in the same draft under another number; look before you treat it as new or gone.

## Anonymisation

The documents were anonymised before you got them, and not consistently. Names, places and amounts appear as tokens such as `[ENTITY 1]`, `[FINANCIAL INFORMATION REDACTED]`, "Entity A", "Regional Campus", "Entity Email Address", and the same value can be a token in one draft and plain text or blank in the next. Whole price tables are sometimes replaced by a single token. A difference that is only this is not a change to the amendment.

## What to decide for each item

1. `what_changed`: one sentence, at most 40 words. For a provision: what it does to the Agreement. For a change: concretely what is different between the two drafts.
2. `real_change`:
   - For a provision: `true` if it changes or adds to the parties' deal under the Agreement. `false` if it is the amendment's standard machinery and changes nothing (for example that capitalised terms keep their meaning, or that the Agreement otherwise remains in effect).
   - For a change: `true` if the wording of the amendment changed. `false` if, on reading it, the difference is only anonymisation, numbering, layout, or the same text restated or moved.
3. `area`: the one area the item mainly concerns.
   - `"term"`: how long the Agreement runs: extension, renewal, renewal options, expiry.
   - `"price_payment"`: prices, rates, fees, price escalation, payment terms, invoicing, expenses.
   - `"scope_service"`: what is supplied and how well: the services or goods, the locations or equipment covered, service levels, performance standards and indicators, response times, reporting, staffing, operating procedures.
   - `"legal_terms"`: the allocation of legal rights and risk: liability, indemnity, insurance, warranties, termination rights, confidentiality, data and privacy, intellectual property, compliance, audit, tax, dispute resolution, assignment, entire agreement, order of precedence, restrictions on hiring.
   - `"parties_notices"`: who the parties are and how they are reached or named: a party added or removed, a renamed party reference, notice addresses, contact persons.
   - `"amendment_mechanics"`: the amendment's own machinery: its title, recitals that recount history, its effective date, the defined-terms and remains-in-effect clauses, numbering and cross-references.
4. `favours`: whose legal or commercial position is better because of the item.
   - `"stanford"`: it gives the customer more rights, protection, money or flexibility, or puts more obligation, risk or cost on the supplier.
   - `"counterparty"`: the reverse.
   - `"neutral"`: neither side's position moves. Clarifications, corrections, facts of the deal filled in or brought up to date (names, addresses, dates, lists), tidier drafting, mechanics that bind both sides alike.
   - `"mixed"`: the item holds separate shifts in both directions and neither clearly outweighs the other.
   - `"unclear"`: only for a provision: it replaces or changes wording of the Agreement that you cannot see, and the new wording alone does not show which way the position moved.
   For a provision, compare the Agreement with this provision against the Agreement without it, as far as the amendment shows. For a change, compare the amendment after the change with the amendment before it; for a part with no BEFORE, the amendment with the part against the amendment without it; for one with no AFTER, the reverse. Judge what the item does, not who you think wrote it: a party sometimes concedes a point. When `real_change` is `false`, use `"neutral"`.
5. `confidence` in `favours`: `"high"`, `"medium"` or `"low"`.
6. `substantive`: `true` if the item alters a right, an obligation, an allocation of risk, a price, a payment term, a duration or a remedy; `false` if it does not.
7. `reason`: at most 30 words on why `favours` is what it is.

## Output

Write one file per part: the judgments for `items/part_01.txt` go to `judgments_001.json`, those for `part_02` to `judgments_002.json`, and so on (`about.json` gives the names). Each file is a JSON array of objects with exactly these keys:

```json
{"id": "…", "what_changed": "…", "real_change": true, "area": "term", "favours": "neutral", "confidence": "high", "substantive": true, "reason": "…"}
```

Write a file as soon as its part is judged and do not modify a file once written. Every id listed in `about.json` must appear exactly once across the files; an id left out is read as unanswered, not as neutral. When every id is written, reply with the number of items judged.
