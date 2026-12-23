# Tables, figures, and analysis of the paper

| Folder | Holds |
| :-- | :-- |
| `tables/` | Tables 1 to 3 and Supplementary Tables S1 to S25, as printed (CSV, UTF-8) |
| `figures/` | Graphical abstract, Figures 1 to 5, and Supplementary Figures S1 and S2 (SVG, PDF, and PNG at 300 dpi) |
| `analysis/tables/` | Output of the analysis, R01 to R37, from which the printed tables were put together |
| `analysis/R/` | The analysis in R |
| `analysis/figures_src/` | The figure script and the script for the data of Figure S2 |
| `analysis/inputs/` | The cut-offs at which each ladder's expected order changes |

## Figures

```bash
python analysis/figures_src/make_figures_ehjdh.py      # needs matplotlib and pillow
```

The script reads every result from the CSV files here; none is typed into it. It uses Gill Sans MT where that font is
installed, and Gillius ADF or Arial otherwise.

## Analysis in R

The scripts read scored replies, which are released with the paper. Put them in one folder, one sub-folder per group,
each with its `scored_records.csv`:

| Sub-folder | Replies |
| :-- | :-- |
| `registered_core` | MedGemma 2 and Gemma 4, 26B and E4B: the 125,208 registered replies |
| `exploratory_core` | Gemma 4 26B and E4B: sub-studies added after registration |
| `registered_reference` | Gemma 4 31B, Qwen3.8 Flash Next, DeepSeek V4.1 Flash |
| `exploratory_reference` | Two reply formats added for Gemma 4 31B and DeepSeek V4.1 Flash |
| `glm` | GLM-5.3 |
| `claude` | Claude Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2 |

Then, from this folder:

```bash
export RULELADDER_SCORED=/path/to/that/folder
for s in 01_registered_tests 01b_models_and_turnover 02_descriptive_and_exploratory \
         05_glm_and_claude_analysis 06_additional_analyses; do Rscript analysis/R/$s.R; done
python analysis/figures_src/switch_curves.py "$RULELADDER_SCORED/registered_core/scored_records.csv"
```

Run the scripts in this order: script 05 adds rows to tables that script 02 writes. Packages: data.table, geepack, lme4,
jsonlite. `analysis/R/sessionInfo.txt` records the R version.
