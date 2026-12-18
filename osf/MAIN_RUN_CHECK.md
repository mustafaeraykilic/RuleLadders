# Main run on the core models: completeness check

Vast.ai instance 66498028 (1x A100 SXM4 80 GB, vLLM 0.35.0, bf16), 17-18 December 2026 (UTC). Checked on
18 December 2026 with `scripts/verify_vast.py` on the archives as downloaded, before the instance was destroyed.
The check reads bookkeeping fields only (keys, counts, errors, revisions, hashes, settings); no reply was scored.

Every file holds exactly the (arm, format, case, run) keys the design calls for, with no duplicates and no server
failures. Every reply carries the locked case file's hash (`vignettes_full.jsonl`
971325575d8afacb89c3d68d720be7d5ece177b25c06ba4befc02b543c4f40d1), the registered system prompt hash, the
registered decoding settings for its arm, seed 20261216 + run, harness 1.5.5, and one model revision per model.

| Model | Revision | Replies | Server failures | Tool loops (model outcome) | Cut off at the token limit | Run (UTC) |
| :-- | :-- | --: | --: | --: | --: | :-- |
| MedGemma 2 26B | 7b3cfd24a9016d61812993108993b225c840f38e | 36,312 of 36,312 | 0 | 29 | 1 | 17 Dec 23:21 - 18 Dec 04:41 |
| Gemma 4 26B | 4d7ae4984b7db7de8f8457170b3f1a419ee76d52 | 26,292 of 26,292 | 0 | 103 | 12 | 18 Dec 04:43 - 08:05 |
| MedGemma 2 E4B | 394ee9f08c07a240872abc64a7b63e0bb8cbc13b | 36,312 of 36,312 | 0 | 0 | 610 | 18 Dec 08:07 - 17:37 |
| Gemma 4 E4B | 4ecc2ba63bcac23ba4a767fc87025b1450f84c9c | 26,292 of 26,292 | 0 | 0 | 0 | 18 Dec 17:39 - 18:43 |
| **Total** | | **125,208 of 125,208** | **0** | | | |

MedGemma 2 E4B's cut-offs: 50 in the main run, 8, 2 and 14 in the three formats, 511 of 900 in the greedy run, 5 in
the missing-help cells and 20 in the defer option. The pilot found the same behaviour at temperature 0
(`osf/PILOT_REPORT.md`); such replies are kept as "no usable order" as registered.

## Archives (kept private until publication)

| File | Bytes | SHA-256 |
| :-- | --: | :-- |
| main_medgemma2_26b.tar.gz | 9,572,749 | 4ae4230c7528fd9ec3c2427aa2a49a08d58f4a4f87718ca2abaa63ea9da0eccc |
| main_gemma4_26b.tar.gz | 6,067,212 | 9621b672d83bbc1cf56ef2b122abf08cd7f96b923b849ee8ce45cbb2a7079996 |
| main_medgemma2_e4b.tar.gz | 44,653,322 | 0cc834d67380a11e78fa5349ef7870aacaade2b4fbd97a56c9d5691c7a862d93 |
| main_gemma4_e4b.tar.gz | 4,785,681 | cea3aedd46465c813caaf63a3a026e7ea01f7eb8e9789a3b75a9e69eaa658a16 |
| extras_smoke_logs.tar.gz | 138,753 | 5bb74bcb775df386 (first 16 hex; Gemma 4 E4B smoke test, driver log, run.out) |

Each archive holds its model's reply files with their `.meta.json`, the package versions, the vLLM server log and
the driver log. The copies downloaded to the study computer are byte-identical to those on the instance.

## Operational notes

- 17 Dec 23:14 UTC: the first start of MedGemma 2 26B failed at once (Hugging Face reset the connection during the
  revision lookup) and the driver moved on to Gemma 4 26B. The run was stopped, `run_vllm.sh` was changed to retry
  the lookup and to serve from the local cache, and the run restarted at 23:19 in the registered order. The few
  No reply of that start was saved: the Gemma 4 26B file's first reply is from 04:43 UTC, and every key appears once.
- The instance stopped itself after the last model (18 Dec 18:43 UTC).
- An exploratory run on Gemma 4 26B (missing-help cells and defer option) followed on 18 December; see
  `osf/DEVIATIONS_LOG.md`. Its files are named `supp_gemma4_26b_*` and are not part of the table above.

## Exploratory run: Gemma 4 26B, missing-help cells and defer option

Same instance, server, revision (4d7ae4984b7db7de8f8457170b3f1a419ee76d52, pinned), settings, seeds and locked case
file as Gemma 4 26B's main run. Checked with the same script on the archive as downloaded.

| File | Replies | Server failures | Tool loops | Cut off at the token limit | Run (UTC, 18 Dec) |
| :-- | --: | --: | --: | --: | :-- |
| supp_gemma4_26b_defer.jsonl | 4,620 of 4,620 | 0 | 0 | 6 | 19:08 - 19:24 |
| supp_gemma4_26b_cells.jsonl | 5,400 of 5,400 | 0 | 0 | 2 | 19:26 - 21:51 |

Archive `supp_gemma4_26b.tar.gz`, 5,573,982 bytes, SHA-256
e84c99c896a72b6565f92f7e0aaa6057532402ef65773860a602f92be15558d8 (the defer part was also saved earlier as
`supp_gemma4_26b_defer.tar.gz`, 380,118 bytes, SHA-256 beginning c4bd9f5f75045272). The driver's log of this run
(`results/supp.out`) is not in the archive; it records 4,620 and 5,400 replies written, then the stop of the
instance at 21:51 UTC.

## Exploratory run: Gemma 4 E4B, defer option

Same server, revision (4ecc2ba63bcac23ba4a767fc87025b1450f84c9c, pinned), settings, seeds and locked case file as
Gemma 4 E4B's main run; 19 Dec 2026 00:59 - 01:05 Istanbul time (18 Dec 21:59 - 22:05 UTC). Checked with the same
script on the archive as downloaded.

| File | Replies | Server failures | Tool loops | Cut off at the token limit |
| :-- | --: | --: | --: | --: |
| supp_gemma4_e4b_defer.jsonl | 4,620 of 4,620 | 0 | 0 | 0 |

Archive `supp_gemma4_e4b_defer.tar.gz`, 352,191 bytes, SHA-256
5ea2ee94ab83ec087cdbfea21c94cc0c764dcc586c954cebfca85d6a5930db1b; it also holds the driver logs of both exploratory
runs (`supp.out`, `supp2.out`).
