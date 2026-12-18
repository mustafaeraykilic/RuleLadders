# Reference models on EVREN

The four core models (MedGemma 2 and Gemma 4, E4B and 26B) run on the rented GPU (`docs/VAST_RUNBOOK.md`). The
three reference models run on the EVREN LLM gateway and enter no test:

| Model on EVREN | What it is | Off-peak price, credits per million tokens (input, cached input, output) |
| :-- | :-- | :-- |
| `gemma-4-31b` | Google Gemma 4 31B, dense | 0.378, 0.045, 1.285 |
| `qwen3.8-flash-next` | Qwen3.8 Flash Next, mixture of experts | 0.567, 0.060, 1.776 |
| `deepseek-v4.1-flash` | DeepSeek V4.1 Flash, version 1214, mixture of experts | 0.567, 0.011, 2.268 |

Prices as listed on EVREN's model page on 17 December 2026; the `check` command prints the current ones.

**Cost and time.** Each model answers the 1,270 ladder cases in the closed-book and passage arms, three runs each:
7,620 calls, about 8.7 to 8.9 million input and 1.5 to 1.6 million output tokens (from the pilot). Off-peak that is
about 5.3 credits for Gemma 4 31B, 7.7 for Qwen3.8 Flash Next and 8.5 for DeepSeek V4.1 Flash, about 22 for the
three before any discount for cached input. Prices double on weekdays from 09:00 to 18:00 Istanbul time. The
three together need about 31 million tokens, and the account's daily quota is 25 million for all keys and
models, so run one or two models per day. The smoke test costs about 0.02 credits per model.

## Once

1. **Python 3.11 or newer** in the repository folder, with the live extras:

   ```powershell
   py -3.12 -m venv .venv
   .venv\Scripts\activate
   pip install -e ".[live]"
   ```

2. **A key.** On evren.ssyz.org.tr, API Anahtarları: create a key (`evren_llm_...`). If the page lets you, limit it
   to the three models. Never paste the key into a chat, a file of this repository or a command line.

3. **The terms of use.** Read them and accept them yourself, once per account (the key box of the Test Alanı does
   it in one click, or `GET /v1/terms/text` then `POST /v1/terms/accept`). The tools here never accept them; until
   you have, every call returns 403 `terms_not_accepted`.

## Each session

4. **Put the key in this window only.** It is gone when the window closes.

   ```powershell
   # Works in Windows PowerShell 5.1 and PowerShell 7: the key is not shown as you type or paste it
   $s = Read-Host -AsSecureString "EVREN key"
   $env:EVREN_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
   Remove-Variable s
   ```

   Do not use `Read-Host -MaskInput` in Windows PowerShell 5.1 (the blue window that Windows opens by
   default): 5.1 has no such switch, so it prints the key on screen as plain text. Never paste the
   console's text anywhere while a key is on screen; if a key has been shown or shared, delete it on
   evren.ssyz.org.tr and make a new one.

   On Linux or macOS: `read -rs EVREN_API_KEY && export EVREN_API_KEY`.

5. **Check** (runs no model):

   ```powershell
   python -m ruleladder.gateway check
   ```

   It confirms the terms are accepted, saves each model card to `results/reference/model_cards/`, and prints what
   the gateway takes for each model (tools, thinking, seed, top_k), the run flags it will use, the prices, whether
   the peak price applies now, and the account's quota.

## Before registration: smoke test on pilot cases

6. Outside the peak hours:

   ```powershell
   python -m ruleladder.gateway smoke
   ```

   Ten pilot cases in each of the two arms, one run, per model (20 calls). For each model it prints how many
   replies were readable, how many carried thinking text (should be 0: thinking is switched off), server failures,
   the model name the gateway returned, and the tokens used. Keep `results/reference/smoke_*.jsonl`, their
   `.meta.json` and the model cards: the bundler zips `results/reference/` into the private archive of the registration. If a model's replies do not parse or carry
   thinking text, say so in the pilot report before registration and drop or replace that model.

## After registration only: the run

7. One model per evening or weekend day, outside the peak hours:

   ```powershell
   python -m ruleladder.gateway run --confirm-registered --models gemma-4-31b
   python -m ruleladder.gateway run --confirm-registered --models qwen3.8-flash-next
   python -m ruleladder.gateway run --confirm-registered --models deepseek-v4.1-flash
   ```

   - It refuses to start during the peak hours (pass `--allow-peak` to pay double) and leaves the cases it has not
     started by 08:55 on the next weekday for later. Run the same command again to continue; finished replies are
     never requested again.
   - Four requests in flight by default. If `check` shows a higher concurrency limit and the model is not busy,
     `--concurrency 8` roughly halves the time.
   - A 429 or 503 is waited out as the gateway's Retry-After asks. A refused key, missing credit, unaccepted terms
     or an unknown model (401, 402, 403, 404) stops the run at once; 50 failures in a row stop it too. What was
     written is kept.
   - The daily token quota ends a day's run with 429 `daily_token_limit_exceeded`: continue the next day.

8. **Score them apart from the core models** (they enter no test):

   ```powershell
   python -m ruleladder.score_and_analyze --vignettes data/vignettes_full.jsonl --results "results/reference/full_*.jsonl" --out-dir analysis_reference
   ```

9. Keep `results/reference/` whole: the replies, their `.meta.json` and the model cards are the record of which
   version the gateway served. Delete the key on the API Anahtarları page when the study no longer needs it.

## What is sent

Temperature 1.0 and top_p 0.95 for every model; top_k 64 and the seed only where the model card says the gateway
takes them; `thinking: false` where the card says thinking can be switched; the same system prompt, case text,
calculator tools and order menu as for the core models. The key goes only to `https://evren-llmapi.ssyz.org.tr/v1`
and is never written to a file. The cases are synthetic; the gateway's terms of use say what it keeps.
