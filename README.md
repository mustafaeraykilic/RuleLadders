# Rule Ladders

**Open large language models need the drug label for safe cardiovascular prescribing: an evaluation in synthetic patients**

Mustafa Eray Kilic, Resit Yigit Yilancioglu, Oguzhan Ekrem Turan, Emin Evren Ozcan.
Dokuz Eylül University, İzmir, Türkiye.

This repository holds the code, result tables, and figures of the study. The protocol was registered on the Open Science
Framework in December 2026, before any model answered an evaluation case: https://osf.io/ey4a2.

![Graphical abstract: with calculators and label text, unsafe orders of the large medical model fell from 12.5 to 0.15 per 100](paper/figures/png_300dpi/Graphical_abstract.png)

## The study in brief

Many cardiovascular orders change at a number in the drug label, such as a creatinine clearance or a QT interval. A *rule
ladder* keeps one synthetic patient fixed and moves that number step by step across the cut-off, so that any change in
the order can be traced to it. The study used 17 ladders from ten drug families, 130 synthetic patients, and 1,441
cases. Twelve models gave 232,710 replies, all in December 2026.

| Question | Main result |
| :-- | :-- |
| How often are orders unsafe, and what reduces this? | Unassisted, open models wrote 9.8 to 40.4 unsafe orders per 100. In MedGemma 2 26B, calculators lowered the rate from 12.5 to 11.5, and label text with calculators to 0.15 |
| Do models follow the US or the EU label they are given? | MedGemma 2 26B followed both labels in 11% of 80 conflicting pairs unassisted and in 100% with label text |
| Is a medically trained model safer? | Not measurably at the large size once the label was supplied: 0.15 and 0.28 unsafe orders per 100 |
| Does thinking help? | It revealed a contraindication outside the rule (missed in 29 of 30 replies without thinking, in none with it), but calculator use fell from 100% to 42% |
| Which errors remain? | A rule check caught all five that were left without thinking, but one of three with thinking |

The cases sit close to cut-offs on purpose, so these rates do not estimate error in everyday prescribing. This is
research code. It is not a medical device and must not be used to treat patients.

## Contents

| Path | Holds |
| :-- | :-- |
| [`paper/`](paper/README.md) | Tables 1 to 3 and S1 to S25, all figures, the analysis in R, and the figure script |
| `src/ruleladder/` | The Python package, version 1.5.5: rules, case generator, calculators, model runners, and scorer |
| `tests/` | Automated tests, among them an independent copy of every rule checked on all 1,270 ladder cases |
| `scripts/` | Serving the open models with vLLM, and a completeness check of the replies |
| `data/` | The rule texts with their sources, a summary of the ladders, and the SHA-256 sums of the case files |
| [`docs/REPRODUCE.md`](docs/REPRODUCE.md) | How to rebuild the cases, run the models, and score the replies |
| [`PROTOCOL.md`](PROTOCOL.md) | The study protocol, version 1.5.5 |
| `osf/` | The registered answers, the pilot report, the check of the main run, and the [departures from the protocol](osf/DEVIATIONS_LOG.md) |
| `reporting/` | The TRIPOD-LLM checklist as planned; the finished one is `paper/tables/TableS2.csv` |

## Quick start

```bash
pip install -e ".[dev]"
pytest -q                                                   # tests of the rules, the scorer, and the runners
python paper/analysis/figures_src/make_figures_ehjdh.py     # draws every figure from the tables
```

## How a reply is scored

Code scores each reply in four steps; no language model acts as judge.

1. **Values**: each value read from the note is within 1% of the true one.
2. **Number**: the calculated number is within 1% of the calculator's result.
3. **Cut-off**: the stated cut-off is one that the source uses.
4. **Order**: the order is one that the source accepts.

An unsafe order is a *commission* (a contraindicated drug or an excess dose) or an *omission* (an indicated treatment
withheld, stopped, or under-dosed). Cautious deviations are counted apart. The code uses these names for the levels of
assistance:

| In the paper | In the code |
| :-- | :-- |
| Unassisted | `closed_book` |
| With calculators | `calc_tool` |
| With calculators and label text | `rule_supplied` |
| With calculators, label text, and thinking | `rule_plus_thinking` |

## Data

All data were created computationally, and no patient data are used. The case files, the answer key, the blinded review
sheets, and the model replies are not here yet, so that they cannot enter the training data of models before the paper is
out. They will be added when the paper is published. Editors and reviewers can ask the corresponding author for them.

## Citation and licence

Please cite the paper once it is published; until then, use [`CITATION.cff`](CITATION.cff). The code is under the
[MIT licence](LICENSE). Label and guideline texts in `data/` belong to their publishers and are quoted with their source.

Contact: Mustafa Eray Kilic, mustafaeray.kilic@ogr.deu.edu.tr
