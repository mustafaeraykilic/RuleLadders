"""Write R37_switch_curves.csv, the data behind Supplementary Figure S2.

For six cut-offs, the share of MedGemma 2 26B orders that are the one required beyond the cut-off, at each step of
the ladder, unassisted and with calculators and label text.

Run:    python switch_curves.py <scored_records.csv of the core models>
Reads:  ../inputs/transitions.json (steps and expected orders around each cut-off)
Writes: ../tables/R37_switch_curves.csv
"""
import csv
import json
import pathlib
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
MODEL = "google/medgemma-2-26B-A4B-it"
CURVES = [  # ladder, cut-off, title, axis label
    ("L01B", 60, "Apixaban, weight (US)", "Weight, kg"),
    ("L06_EU", 15, "Rivaroxaban, renal function (EU)", "Creatinine clearance, mL/min"),
    ("L07_US", 95, "Edoxaban, renal function (US)", "Creatinine clearance, mL/min"),
    ("L08B_EU", 80, "Dabigatran, age (EU)", "Age, years"),
    ("L03B", 450, "Sotalol, baseline QT (US)", "QT interval, ms"),
    ("L10", 5.0, "Spironolactone, potassium", "Potassium, mmol/L"),
]


def main(scored: str) -> None:
    transitions = json.loads((HERE.parent / "inputs" / "transitions.json").read_text(encoding="utf-8"))
    wanted = {c[0] for c in CURVES}
    cells: dict[tuple, list] = {}
    with open(scored, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if (r["model"] == MODEL and r["ladder_id"] in wanted and r["control_type"] == "ladder"
                    and r["format"] == "standard" and r["decoding"] == "sampled"
                    and r["arm"] in ("closed_book", "rule_supplied")):
                key = (r["ladder_id"], r["arm"], int(float(r["step_index"])))
                cells.setdefault(key, []).append((float(r["swept_value"]), r["order"]))
    rows = []
    for ladder, cut, title, unit in CURVES:
        t = next(x for x in transitions if x["ladder_id"] == ladder and abs(x["cutoff"] - cut) < 1e-9)
        steps = [int(s) for s in t["steps"]]
        for arm in ("closed_book", "rule_supplied"):
            for step in steps:
                replies = cells[(ladder, arm, step)]
                share = sum(order == t["expected_after"] for _, order in replies) / len(replies)
                rows.append([ladder, title, unit, cut, t["sweep_dir"], arm, step,
                             round(statistics.median(v for v, _ in replies), 6), round(share, 4), len(replies)])
    with open(HERE.parent / "tables" / "R37_switch_curves.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow("ladder_id title unit cutoff sweep_dir arm step median_value share_after n".split())
        w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1])
