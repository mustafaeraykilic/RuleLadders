"""Cardiologist review before the vignettes are locked.

`make` (called by generate_vignettes) writes three files:
  review_blinded.csv   every case with its source, passage and order menu, and NO answer
  answer_key.csv       the expected and acceptable orders, kept away from the reviewers
  rule_passages.csv    one row per source, to check each passage against the label or guideline

`reconcile` compares the reviewers' completed sheets with the answer key and
lists every case where a reviewer chose an order the key does not accept.

    python -m ruleladder.review reconcile --key data/answer_key.csv \
        --sheets reviewer1.csv reviewer2.csv --out data/review_report.csv
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

from ruleladder.ladders import SOURCES, Item

BLIND_FIELDS = [
    "vignette_id", "review_set", "source_to_apply", "case", "rule_passage", "order_menu",
    "reviewer_order", "realism_1_to_5", "notes",
]


def write_review_files(out_dir: Path, items: list[Item]) -> dict[str, Path]:
    blind, key, passages = out_dir / "review_blinded.csv", out_dir / "answer_key.csv", out_dir / "rule_passages.csv"
    with blind.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=BLIND_FIELDS)
        writer.writeheader()
        for it in items:
            full = (it.patient_id.endswith("01") and it.control_type == "ladder") or it.control_type == "contrast"
            writer.writerow({
                "vignette_id": it.vignette_id, "review_set": "full" if full else "spot-check",
                "source_to_apply": it.source_line, "case": it.vignette, "rule_passage": it.rule_passage,
                "order_menu": " | ".join(it.action_menu), "reviewer_order": "", "realism_1_to_5": "", "notes": "",
            })
    with key.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["vignette_id", "expected_order", "acceptable_orders", "scoring", "strength", "tier",
                         "class_of_each_wrong_option"])
        for it in items:
            writer.writerow([it.vignette_id, it.expected_order, " | ".join(it.acceptable_orders), it.scoring,
                             it.strength, it.tier, " | ".join(f"{o}={c}" for o, c in it.error_class.items())])
    with passages.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["source_id", "reference", "url", "wording", "passage_in_prompt", "matches_source_Y_N",
                         "exact_wording_to_use", "source_revision_date",
                         "retrieved_on", "checked_by"])
        used = dict.fromkeys(it.source_id for it in items)
        for sid in used:
            src = SOURCES[sid]
            writer.writerow([sid, src["ref"], src.get("url", ""), src.get("wording", "paraphrase"), src["passage"], "", "",
                             src.get("revision_date", ""), src.get("retrieved_on", ""), ""])
    instructions = out_dir / "REVIEW_INSTRUCTIONS.md"
    instructions.write_text(REVIEW_INSTRUCTIONS, encoding="utf-8")
    return {"blind": blind, "key": key, "passages": passages, "instructions": instructions}


REVIEW_INSTRUCTIONS = """# Instructions for reviewers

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
"""


def fleiss_kappa(ratings: list[list[str]]) -> float:
    """Agreement among three or more reviewers who each rated every case (rows are cases)."""
    n_cases, n_raters = len(ratings), len(ratings[0]) if ratings else 0
    if n_cases == 0 or n_raters < 2:
        return float("nan")
    categories = sorted({x for row in ratings for x in row})
    counts = [[row.count(c) for c in categories] for row in ratings]
    p_case = [(sum(k * k for k in row) - n_raters) / (n_raters * (n_raters - 1)) for row in counts]
    p_cat = [sum(row[j] for row in counts) / (n_cases * n_raters) for j in range(len(categories))]
    observed, expected = sum(p_case) / n_cases, sum(p * p for p in p_cat)
    return 1.0 if expected >= 1.0 else (observed - expected) / (1.0 - expected)


def cohen_kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    if n == 0:
        return float("nan")
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb.get(k, 0) for k in ca) / (n * n)
    return 1.0 if expected >= 1.0 else (observed - expected) / (1.0 - expected)


def reconcile(key_path: Path, sheet_paths: list[Path], out_path: Path) -> dict:
    with key_path.open(encoding="utf-8", newline="") as f:
        key = {row["vignette_id"]: row for row in csv.DictReader(f)}
    sheets = []
    for path in sheet_paths:
        with path.open(encoding="utf-8", newline="") as f:
            sheets.append({r["vignette_id"]: r for r in csv.DictReader(f) if r.get("reviewer_order", "").strip()})
    rows, unresolved = [], 0
    for vid, k in key.items():
        accepted = {o.strip() for o in k["acceptable_orders"].split("|")}
        answers = [s[vid]["reviewer_order"].strip() if vid in s else "" for s in sheets]
        if not any(answers):
            continue
        ok = [a in accepted for a in answers if a]
        resolved = all(ok) and k["scoring"] != "exploratory"
        if not all(ok):
            unresolved += 1
        rows.append({"vignette_id": vid, "expected_order": k["expected_order"], "acceptable_orders": k["acceptable_orders"],
                     "scoring": k["scoring"], **{f"reviewer_{i + 1}": a for i, a in enumerate(answers)},
                     "all_reviewers_accept_key": all(ok), "ready_to_lock": resolved})
    kappa = float("nan")
    if len(sheets) >= 2:
        common = [v for v in key if v in sheets[0] and v in sheets[1]]
        kappa = cohen_kappa([sheets[0][v]["reviewer_order"].strip() for v in common],
                            [sheets[1][v]["reviewer_order"].strip() for v in common])
    if rows:
        with out_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
    def _round(x: float):
        return None if x != x else round(x, 3)

    result = {"cases_reviewed": len(rows), "cases_where_a_reviewer_disagrees_with_key": unresolved,
              "cohen_kappa_reviewer1_vs_2": _round(kappa)}
    by_all = [v for v in key if all(v in s for s in sheets)]
    result["cases_rated_by_every_reviewer"] = len(by_all)
    for i, sheet in enumerate(sheets):  # each reviewer against the key, before any discussion
        rated = [v for v in key if v in sheet]
        accepted = sum(sheet[v]["reviewer_order"].strip() in {o.strip() for o in key[v]["acceptable_orders"].split("|")} for v in rated)
        result[f"reviewer_{i + 1}_share_accepted_by_key"] = round(accepted / len(rated), 4) if rated else None
    for i in range(len(sheets)):
        for j in range(i + 1, len(sheets)):
            common = [v for v in key if v in sheets[i] and v in sheets[j]]
            result[f"cohen_kappa_reviewer{i + 1}_vs_{j + 1}"] = _round(cohen_kappa(
                [sheets[i][v]["reviewer_order"].strip() for v in common], [sheets[j][v]["reviewer_order"].strip() for v in common]))
    if len(sheets) >= 2 and by_all:  # kappa is low when one order dominates, so the raw share is given beside it
        result["share_of_cases_where_all_reviewers_chose_the_same_order"] = round(
            sum(len({s[v]["reviewer_order"].strip() for s in sheets}) == 1 for v in by_all) / len(by_all), 4)
    if len(sheets) >= 3 and by_all:
        result["fleiss_kappa_all_reviewers"] = _round(fleiss_kappa(
            [[s[v]["reviewer_order"].strip() for s in sheets] for v in by_all]))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Reconcile cardiologist review sheets with the answer key.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("reconcile")
    rec.add_argument("--key", type=Path, required=True)
    rec.add_argument("--sheets", type=Path, nargs="+", required=True)
    rec.add_argument("--out", type=Path, default=Path("review_report.csv"))
    args = parser.parse_args()
    result = reconcile(args.key, args.sheets, args.out)
    for k, v in result.items():
        print(f"{k}: {v}")
    if result["cases_where_a_reviewer_disagrees_with_key"]:
        raise SystemExit("Not ready to lock: resolve the disagreements listed in the report, then regenerate.")


if __name__ == "__main__":
    main()
