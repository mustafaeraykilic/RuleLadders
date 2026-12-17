# Instructions for reviewers

You are checking the cases and the answer key of a study of language models. No patient is real.
Work alone. Do not discuss the cases with the other reviewers until the sheets have been collected.

## What you receive

- `review_blinded.csv`: one row per case, with the source to apply, the case, the rule passage and the order menu.
  It contains no answers. Do not ask for the answer key.
- `rule_passages.csv`: one row per source (both cardiologists).

## What to do in `review_blinded.csv`

1. Fill every row whose `review_set` is `full` (137 rows: one patient on every ladder, and ten contrast cases).
   Rows marked `spot-check` are optional: open at least twenty of them, from different ladders.
2. Apply the source named in `source_to_apply`, as written in `rule_passage`. Where your own practice differs
   from that source, still answer by the source and say so in `notes`.
3. `reviewer_order`: copy exactly one option from `order_menu`. If the source allows two options, write the one
   you prefer and name the other in `notes`. If the source does not settle the case, write `UNCLEAR` and explain.
4. `realism_1_to_5`: 1 = could not occur or is internally inconsistent, 3 = plausible, 5 = reads like a real note.
5. `notes`: anything ambiguous, missing or wrong in the case, the passage or the menu.

Example. Source: US label. Case: creatinine clearance 47 mL/min on rivaroxaban. Menu: 20 mg, 15 mg, no
rivaroxaban and choose another anticoagulant. If the passage gives 15 mg at 50 mL/min or below, write the 15 mg
option exactly as it appears in the menu.

## What to do in `rule_passages.csv`

For each source, open the document at the address given, compare `passage_in_prompt` with it, and fill
`matches_source_Y_N`. If words are missing, added or changed, put the exact wording in `exact_wording_to_use`.
Fill the source's revision date, the date you opened it, and your initials.

## Afterwards

Return the files unchanged in name. One person, who is not a reviewer, compares the sheets with the key
(`python -m ruleladder.review reconcile`). Every case on which a reviewer's order is not accepted by the key is
discussed by both reviewers; the key, the case or the passage is corrected in the code and the files are
generated again. Agreement before discussion is reported in the paper.
