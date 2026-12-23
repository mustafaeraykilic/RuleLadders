"""Reference models through an OpenAI-compatible gateway (EVREN by default).

    python -m ruleladder.gateway check                      # terms status, model cards, quota; nothing is run
    python -m ruleladder.gateway smoke                      # 20 pilot calls per model (10 cases x 2 arms)
    python -m ruleladder.gateway run                        # 7,620 calls per model on the main file

The reference models answer the ladder cases in two arms (closed book, passage supplied), three runs each, and
enter no test (protocol section 5). Their settings follow the four core models as far as the gateway allows:
temperature 1.0 and top_p 0.95 always, top_k 64 and the seed only where the model card says the gateway takes
them, thinking switched off where the card says it can be. What was sent is stored with every reply, and each
model's card is saved with its retrieval time as the record of the version that was served.

The API key is read from the environment variable named by --key-env (default EVREN_API_KEY) and is sent only
to --base-url. It is never printed or written. This tool never accepts the gateway's terms of use: read them and
accept them yourself before the first call.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path

from ruleladder import run_eval

EVREN = "https://evren-llmapi.ssyz.org.tr/v1"
DEFAULT_MODELS = ("gemma-4-31b", "qwen3.8-flash-next", "deepseek-v4.1-flash")
ARMS = ("closed_book", "rule_supplied")
FIXED_OFFSETS = {"Europe/Istanbul": timedelta(hours=3)}  # no daylight saving since 2016; used when tzdata is absent


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
def _get(base_url: str, path: str, key_env: str, timeout: float = 30.0) -> dict:
    key = os.environ.get(key_env, "")
    if not key:
        raise SystemExit(f"The environment variable {key_env} is empty: set it to your API key first.")
    url = base_url.rstrip("/") + path
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (fixed https base)
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8"))
            code = (body.get("error") or {}).get("code") or body.get("code")
            message = (body.get("error") or {}).get("message") or body.get("message")
        except Exception:
            code, message = None, None
        raise RuntimeError(f"GET {path}: HTTP {exc.code} {code or ''} {message or ''}".strip()) from None


# --------------------------------------------------------------------------
# What the card allows
# --------------------------------------------------------------------------
def flags_for(card: dict) -> list[str]:
    """run_eval flags that send each setting only where the gateway takes it."""
    caps = card.get("capabilities") or {}
    if caps.get("tools") is False:
        raise SystemExit(f"{card.get('id')}: the gateway does not take tool calls for this model, and the passage arm "
                         "offers the calculators. Choose another reference model.")
    flags = ["--thinking-control", "thinking_flag" if caps.get("thinking") else "none"]
    if not caps.get("top_k"):
        flags.append("--no-top-k")
    if not caps.get("seed"):
        flags.append("--no-seed")
    return flags


def card_revision(base_url: str, card: dict) -> str:
    digest = hashlib.sha256(json.dumps(card, sort_keys=True).encode("utf-8")).hexdigest()[:12]
    host = urllib.parse.urlsplit(base_url).hostname
    return (f"{host}|{card.get('id')}|created={card.get('created')}|precision={card.get('precision')}"
            f"|card_sha256={digest}")


def _zone(name: str):
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name)
    except Exception:
        if name in FIXED_OFFSETS:
            return timezone(FIXED_OFFSETS[name], name)
        raise SystemExit(f"Time zone {name} is not known here: install the tzdata package (pip install tzdata).")


def _peak(card: dict) -> dict | None:
    return ((card.get("pricing") or {}).get("peak")) or None


def in_peak(card: dict, now: datetime) -> bool:
    peak = _peak(card)
    if not peak:
        return False
    local = now.astimezone(_zone(peak.get("timezone", "UTC")))
    if local.date().isoformat() in set(peak.get("excluded_dates") or []):
        return False
    start, end = dtime.fromisoformat(peak["start"]), dtime.fromisoformat(peak["end"])
    return local.isoweekday() in set(peak.get("days") or []) and start <= local.time().replace(tzinfo=None) < end


def next_peak_start(card: dict, now: datetime) -> datetime | None:
    peak = _peak(card)
    if not peak:
        return None
    zone = _zone(peak.get("timezone", "UTC"))
    local = now.astimezone(zone)
    start = dtime.fromisoformat(peak["start"])
    excluded = set(peak.get("excluded_dates") or [])
    for ahead in range(0, 15):
        day: date = local.date() + timedelta(days=ahead)
        if day.isoweekday() in set(peak.get("days") or []) and day.isoformat() not in excluded:
            begins = datetime.combine(day, start, tzinfo=zone)
            if begins > local:
                return begins
    return None


def prices(card: dict) -> tuple[float, float, float]:
    """Credits per million input, cached input and output tokens."""
    p = card.get("pricing") or {}
    return tuple(float(p.get(k) or 0.0) * 1e6 for k in ("prompt_token_price", "cached_prompt_token_price",
                                                          "completion_token_price"))  # type: ignore[return-value]


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------
def check(args: argparse.Namespace) -> dict[str, dict]:
    terms = _get(args.base_url, "/terms/status", args.key_env)
    if not terms.get("accepted"):
        raise SystemExit(f"The gateway's terms of use (version {terms.get('current_version')}) are not accepted for "
                         "this account. Read them and accept them yourself (EVREN: the key box of the Playground, or "
                         "GET /v1/terms/text then POST /v1/terms/accept). This tool does not accept them.")
    print(f"Terms of use: version {terms.get('current_version')} accepted.")
    cards_dir = args.out_dir / "model_cards"
    cards_dir.mkdir(parents=True, exist_ok=True)
    cards: dict[str, dict] = {}
    now = datetime.now(timezone.utc)
    for model in args.models:
        card = _get(args.base_url, f"/models/{urllib.parse.quote(model, safe='')}", args.key_env)
        cards[model] = card
        (cards_dir / f"{model}.json").write_text(json.dumps(
            {"retrieved_utc": now.isoformat(timespec="seconds"), "base_url": args.base_url, "card": card},
            indent=2, ensure_ascii=False), encoding="utf-8")
        caps = card.get("capabilities") or {}
        p_in, p_cache, p_out = prices(card)
        try:
            quota = _get(args.base_url, f"/quota?model={urllib.parse.quote(model, safe='')}", args.key_env)
        except RuntimeError as exc:
            quota = {"error": str(exc)}
        print(f"\n{model}: served as {card.get('id')}, precision {card.get('precision')}, created {card.get('created')}, "
              f"context {card.get('context_length')}, default output limit {card.get('default_max_output_tokens')}")
        print(f"  takes: tools={caps.get('tools')} thinking={caps.get('thinking')} seed={caps.get('seed')} "
              f"top_k={caps.get('top_k')}  ->  run flags: {' '.join(flags_for(card))}")
        print(f"  price, credits per million tokens: input {p_in:.3f}, cached input {p_cache:.3f}, output {p_out:.3f}; "
              f"peak price now: {in_peak(card, now)}")
        print(f"  quota: {json.dumps(quota, ensure_ascii=False)[:300]}")
    print(f"\nCards saved in {cards_dir}.")
    return cards


def _summarise(path: Path, card: dict) -> None:
    if not path.exists():
        return
    recs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not recs:
        return
    p_in, _, p_out = prices(card)
    n = len(recs)
    answered = sum(1 for r in recs if r.get("parsed_json"))
    thinking = sum(1 for r in recs if r.get("thought_trace"))
    failed = sum(1 for r in recs if not run_eval.model_outcome(r))
    tin = sum(int((r.get("usage") or {}).get("prompt_tokens") or 0) for r in recs)
    tout = sum(int((r.get("usage") or {}).get("completion_tokens") or 0) for r in recs)
    served = sorted({str(r.get("served_model")) for r in recs})
    print(f"  {path.name}: {n} replies, {answered} with a readable answer, {thinking} with thinking text, "
          f"{failed} server failures; served as {', '.join(served)}")
    print(f"  tokens: {tin:,} in, {tout:,} out; at most {tin * p_in / 1e6 + tout * p_out / 1e6:.2f} credits "
          "at the off-peak price (cached input is cheaper, so the account shows less)")


def out_path(out_dir: Path, model: str, smoke: bool, fmt: str = "standard") -> Path:
    """Registered runs: smoke_<model>.jsonl and full_<model>.jsonl for the three named reference models. Anything
    else (another model, or a response format other than the standard one) is exploratory and goes to supp_*.jsonl,
    apart from the registered files."""
    if smoke:
        return out_dir / f"smoke_{model}.jsonl"
    if fmt != "standard":
        return out_dir / f"supp_{model}_{fmt}.jsonl"
    return out_dir / (f"full_{model}.jsonl" if model in DEFAULT_MODELS else f"supp_full_{model}.jsonl")


def run_models(args: argparse.Namespace, smoke: bool) -> None:
    if not smoke and not args.confirm_registered:
        raise SystemExit("The main file is run only after the OSF registration (protocol section 15). Pass "
                         "--confirm-registered once the study is registered.")
    cards = check(args)
    for model in args.models:
        card = cards[model]
        now = datetime.now(timezone.utc)
        if in_peak(card, now) and not args.allow_peak:
            raise SystemExit(f"{model}: the gateway charges its peak price now. Run outside the peak hours, or pass "
                             "--allow-peak to pay it.")
        stop_at = None if args.allow_peak else next_peak_start(card, now)
        fmt = getattr(args, "format", "standard")
        if smoke:
            vignettes, reps, limit = args.pilot_file, 1, args.smoke_cases
        else:
            vignettes, reps, limit = args.main_file, 3, None
        out = out_path(args.out_dir, model, smoke, fmt)
        subset = "ladder" if fmt == "standard" else "near"  # the core models' format sub-studies use the near rungs
        argv = ["--vignettes", str(vignettes), "--out", str(out), "--model", model,
                "--model-revision", card_revision(args.base_url, card), "--base-url", args.base_url,
                "--api-key-env", args.key_env, "--subset", subset, "--arms", *ARMS, "--replicates", str(reps),
                "--concurrency", str(args.concurrency), "--format", fmt, *flags_for(card)]
        if limit:
            argv += ["--limit", str(limit)]
        if stop_at is not None:
            argv += ["--stop-at", (stop_at - timedelta(minutes=5)).isoformat()]
        print(f"\n{model}: {'smoke test' if smoke else 'run'} -> {out}"
              + (f"; cases not started by {stop_at - timedelta(minutes=5):%a %H:%M} are left for the next run"
                 if stop_at else ""))
        result = run_eval.run(run_eval.build_parser().parse_args(argv))
        print(f"  {json.dumps(result)}")
        _summarise(out, card)
        if result.get("not_run"):
            print(f"  {result['not_run']} calls were left for later: run the same command again after the peak hours.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Reference models through an OpenAI-compatible gateway (EVREN by default).")
    p.add_argument("command", choices=("check", "smoke", "run"))
    p.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS))
    p.add_argument("--base-url", default=EVREN)
    p.add_argument("--key-env", default="EVREN_API_KEY", help="Environment variable that holds the API key")
    p.add_argument("--concurrency", type=int, default=4, help="Requests in flight per model (keep below the quota)")
    p.add_argument("--out-dir", type=Path, default=Path("results/reference"))
    p.add_argument("--main-file", type=Path, default=Path("data/vignettes_full.jsonl"))
    p.add_argument("--pilot-file", type=Path, default=Path("data/vignettes_pilot.jsonl"))
    p.add_argument("--smoke-cases", type=int, default=10)
    p.add_argument("--allow-peak", action="store_true", help="Run during the gateway's peak-price hours")
    p.add_argument("--format", choices=("standard", "order_first", "order_only", "condition_written"),
                   default="standard", help="Response format; anything but standard is an exploratory run "
                   "on the near rungs, saved as supp_<model>_<format>.jsonl")
    p.add_argument("--confirm-registered", action="store_true", help="Needed for run: the study is registered on OSF")
    return p


def main() -> None:
    args = build_parser().parse_args()
    if args.command == "check":
        check(args)
    else:
        run_models(args, smoke=args.command == "smoke")


if __name__ == "__main__":
    sys.exit(main())
