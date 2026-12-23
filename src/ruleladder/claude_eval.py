"""Exploratory proprietary-model runner for Anthropic Claude 5.x (Messages API & 50%-off Batch API).

Zero external dependencies beyond the Python standard library; uses the exact locked RuleLadder
prompts, calculator tools, menu shuffles, JSON parser and JSONL record schema so every output
scores directly with ``python -m ruleladder.score_and_analyze``.

Commands:
    python -m ruleladder.claude_eval check      # $0 check: verify key, models, exact Claude 5 input tokens
    python -m ruleladder.claude_eval smoke      # 20 pilot calls/model (sync) + live-calibrated cost forecast
    python -m ruleladder.claude_eval run        # 50%-off Batch (default) or sync run with resume & --max-usd guard
    python -m ruleladder.claude_eval status     # $0 status check of active/completed batches
    python -m ruleladder.claude_eval stop       # cancel an in-progress batch on Anthropic's servers

Claude 5.x API rules enforced automatically:
  * Never sends deprecated sampling fields (temperature, top_p, top_k -> 400 on Claude 5.x).
  * Uses native Adaptive Thinking (`thinking: {"type": "adaptive", "display": "summarized"}`) and
    `output_config: {"effort": ...}` (default "low" on standard arms, "high" on thinking arms).
  * Preserves full assistant content blocks (including thinking blocks + signatures) across
    multi-turn calculator tool loops in both sync and multi-round Batch modes.
  * Applies 5-minute ephemeral prompt caching on tools + system prompt (>512-token Claude 5 minimum)
    and Turn-1 tool prefixes, stacking with the 50% Batch API discount.
  * Reads ANTHROPIC_API_KEY exclusively from the environment; never prints or stores it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import CancelledError, ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ruleladder import __version__, run_eval
from ruleladder.tools_schema import CLINICAL_TOOLS_SCHEMA, dispatch_tool_call

API_BASE = "https://api.anthropic.com"
ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_MODELS = (
    "claude-haiku-5-5",
    "claude-sonnet-5-5",
    "claude-opus-5-5",
    "claude-fable-5-2",
)
VALID_EFFORTS = ("low", "medium", "high", "xhigh", "max")
VALID_DISPLAYS = ("summarized", "omitted")
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}
FATAL_STATUS = {400, 401, 402, 403, 404}

# Official standard list pricing (USD per 1M tokens, December 2026; Batch API = 0.5x all rates).
# Keys: in, out, cache_5m_write, cache_1h_write, cache_read
PRICING_STD: dict[str, dict[str, float]] = {
    "claude-haiku-5-5": {
        "in": 0.10, "out": 0.50, "cache_5m_write": 0.125, "cache_1h_write": 0.20, "cache_read": 0.01,
    },
    "claude-sonnet-5-5": {
        "in": 2.00, "out": 10.00, "cache_5m_write": 2.50, "cache_1h_write": 4.00, "cache_read": 0.10,
    },
    "claude-opus-5-5": {
        "in": 4.00, "out": 20.00, "cache_5m_write": 5.00, "cache_1h_write": 8.00, "cache_read": 0.20,
    },
    "claude-fable-5-2": {
        "in": 8.00, "out": 40.00, "cache_5m_write": 10.00, "cache_1h_write": 16.00, "cache_read": 0.20,
    },
    "claude-mythos-5-2": {
        "in": 8.00, "out": 40.00, "cache_5m_write": 10.00, "cache_1h_write": 16.00, "cache_read": 0.20,
    },
}

DEFAULT_MAX_TOKENS_STANDARD = 4096
DEFAULT_MAX_TOKENS_THINKING = 16384


# ---------------------------------------------------------------------------
# Cost math & tool schema conversion
# ---------------------------------------------------------------------------
def pricing_for(model: str) -> dict[str, float]:
    """Match exact or prefix model ID against the official Claude 5 pricing table."""
    if model in PRICING_STD:
        return PRICING_STD[model]
    for prefix, rates in PRICING_STD.items():
        if model.startswith(prefix):
            return rates
    return PRICING_STD["claude-sonnet-5-5"]


def usage_cost_usd(model: str, usage: dict[str, Any], *, batch: bool = False) -> float:
    """Compute exact USD cost from an Anthropic usage dictionary."""
    r = pricing_for(model)
    mult = 0.5 if batch else 1.0
    in_tok = int(usage.get("input_tokens") or 0)
    cw_tok = int(usage.get("cache_creation_input_tokens") or 0)
    cr_tok = int(usage.get("cache_read_input_tokens") or 0)
    out_tok = int(usage.get("output_tokens") or 0)
    # Haiku 5.5 long-context tier (>100k input tokens) is 5x; RuleLadder prompts are ~1-3k tokens.
    long_mult = 5.0 if (model.startswith("claude-haiku-5-5") and (in_tok + cw_tok + cr_tok) > 100_000) else 1.0
    usd = (
        in_tok * r["in"] * long_mult
        + cw_tok * r["cache_5m_write"] * long_mult
        + cr_tok * r["cache_read"] * long_mult
        + out_tok * r["out"] * long_mult
    ) / 1e6
    return usd * mult


def anthropic_tools(enable_cache: bool = True) -> list[dict[str, Any]]:
    """Convert RuleLadder's OpenAI tool schema to Anthropic Messages API format."""
    tools: list[dict[str, Any]] = []
    for entry in CLINICAL_TOOLS_SCHEMA:
        fn = entry["function"]
        tools.append({
            "name": fn["name"],
            "description": fn["description"],
            "input_schema": fn["parameters"],
        })
    if enable_cache and tools:
        tools[-1]["cache_control"] = {"type": "ephemeral"}
    return tools


def build_message_params(
    *,
    model: str,
    arm: str,
    fmt: str,
    prompt_variant: int,
    messages: list[dict[str, Any]],
    max_tokens: int,
    effort: str,
    thinking_display: str = "summarized",
    disable_thinking: bool = False,
    enable_cache: bool = True,
) -> dict[str, Any]:
    """Construct a Claude 5.x Messages API request body with caching and adaptive effort."""
    sys_block: dict[str, Any] = {
        "type": "text",
        "text": run_eval.system_prompt(prompt_variant, fmt),
    }
    if enable_cache:
        sys_block["cache_control"] = {"type": "ephemeral"}

    params: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "system": [sys_block],
        "messages": messages,
    }
    if disable_thinking:
        params["thinking"] = {"type": "disabled"}
    else:
        params["thinking"] = {"type": "adaptive", "display": thinking_display}
        params["output_config"] = {"effort": effort}

    if arm in run_eval.TOOL_ARMS:
        params["tools"] = anthropic_tools(enable_cache=enable_cache)
        params["tool_choice"] = {"type": "auto"}
    return params


def add_turn_cache_breakpoint(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a shallow copy of messages with an ephemeral cache breakpoint on the latest user turn."""
    if not messages:
        return messages
    out: list[dict[str, Any]] = []
    for idx, msg in enumerate(messages):
        content = msg["content"]
        if isinstance(content, list):
            # Strip any prior cache_control from older messages so we stay within Anthropic's 4-breakpoint limit.
            cleaned = []
            for blk in content:
                if isinstance(blk, dict) and "cache_control" in blk:
                    b2 = dict(blk)
                    b2.pop("cache_control", None)
                    cleaned.append(b2)
                else:
                    cleaned.append(blk)
            if idx == len(messages) - 1 and msg["role"] == "user" and cleaned and isinstance(cleaned[-1], dict):
                cleaned[-1] = {**cleaned[-1], "cache_control": {"type": "ephemeral"}}
            out.append({"role": msg["role"], "content": cleaned})
        elif idx == len(messages) - 1 and msg["role"] == "user" and isinstance(content, str):
            out.append({
                "role": "user",
                "content": [{"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}],
            })
        else:
            out.append(msg)
    return out


# ---------------------------------------------------------------------------
# HTTP client (zero dependencies)
# ---------------------------------------------------------------------------
class AnthropicHTTPError(RuntimeError):
    def __init__(self, status: int, message: str, retry_after: float | None = None):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.retry_after = retry_after


def _api_key(key_env: str) -> str:
    key = os.environ.get(key_env, "").strip()
    if not key:
        raise SystemExit(
            f"Environment variable {key_env} is empty. Set it in this PowerShell window first "
            "(see docs/REPRODUCE.md)."
        )
    return key


def _headers(api_key: str) -> dict[str, str]:
    return {
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "content-type": "application/json",
        "accept": "application/json",
        "user-agent": f"ruleladder/{__version__}",
    }


def _request_json(
    method: str,
    url: str,
    api_key: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout: float = 300.0,
    retries: int = 6,
) -> Any:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, data=data, headers=_headers(api_key), method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed https api.anthropic.com)
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            body_txt = exc.read().decode("utf-8", errors="replace")
            try:
                err_obj = json.loads(body_txt)
                msg = (err_obj.get("error") or {}).get("message") or body_txt[:400]
                etype = (err_obj.get("error") or {}).get("type") or ""
                detail = f"{etype}: {msg}".strip(": ")
            except Exception:
                detail = body_txt[:400]
            ra = exc.headers.get("retry-after") or exc.headers.get("Retry-After")
            retry_s = float(ra) if (ra and ra.replace(".", "", 1).isdigit()) else None
            if exc.code in FATAL_STATUS or exc.code not in RETRY_STATUS or attempt == retries:
                raise AnthropicHTTPError(exc.code, detail, retry_s) from None
            wait = min(120.0, retry_s if retry_s is not None else 2.0 * (2 ** attempt))
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if attempt == retries:
                raise AnthropicHTTPError(0, f"{type(exc).__name__}: {exc}") from None
            time.sleep(min(60.0, 2.0 * (2 ** attempt)))


def _request_jsonl(url: str, api_key: str, *, timeout: float = 300.0) -> list[dict[str, Any]]:
    req = urllib.request.Request(url, headers=_headers(api_key), method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        text = resp.read().decode("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# Response parsing & RuleLadder record builder
# ---------------------------------------------------------------------------
def _merge_usage(acc: dict[str, int], u: dict[str, Any] | None) -> None:
    if not u:
        return
    in_tok = int(u.get("input_tokens") or 0)
    cw_tok = int(u.get("cache_creation_input_tokens") or 0)
    cr_tok = int(u.get("cache_read_input_tokens") or 0)
    out_tok = int(u.get("output_tokens") or 0)
    acc["input_tokens"] += in_tok
    acc["cache_creation_input_tokens"] += cw_tok
    acc["cache_read_input_tokens"] += cr_tok
    acc["output_tokens"] += out_tok
    # OpenAI-compatible totals read by ruleladder.score_and_analyze
    acc["prompt_tokens"] += in_tok + cw_tok + cr_tok
    acc["completion_tokens"] += out_tok


def _empty_usage() -> dict[str, int]:
    return {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
        "output_tokens": 0,
    }


def _extract_blocks(content: list[dict[str, Any]]) -> tuple[list[str], list[str], list[dict[str, Any]]]:
    thoughts: list[str] = []
    texts: list[str] = []
    tool_uses: list[dict[str, Any]] = []
    for blk in content or []:
        btype = blk.get("type")
        if btype == "thinking":
            t = blk.get("thinking") or ""
            if t:
                thoughts.append(str(t))
        elif btype == "text":
            t = blk.get("text") or ""
            if t:
                texts.append(str(t))
        elif btype == "tool_use":
            tool_uses.append(blk)
    return thoughts, texts, tool_uses


def _map_stop_reason(stop_reason: str | None) -> str | None:
    if stop_reason == "max_tokens":
        return "length"
    if stop_reason in ("end_turn", "stop_sequence"):
        return "stop"
    return stop_reason


def _build_record(
    *,
    model: str,
    served_model: str | None,
    arm: str,
    fmt: str,
    item: dict[str, Any],
    rep: int,
    seed: int,
    menu: list[str],
    effort: str,
    max_tokens: int,
    disable_thinking: bool,
    mode: str,
    vignettes_hash: str,
    final_text: str,
    reasoning_parts: list[str],
    tool_trace: list[dict[str, Any]],
    usage: dict[str, int],
    latency_s: float,
    api_error: str | None,
    finish_reason: str | None,
    batch_ids: list[str] | None = None,
) -> dict[str, Any]:
    variant = int(item.get("prompt_variant", 0))
    thought, parsed, parse_error = run_eval.extract_thought_and_json(final_text, "\n".join(reasoning_parts))
    cost = round(usage_cost_usd(model, usage, batch=(mode == "batch")), 6)
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": model,
        "model_revision": f"api.anthropic.com|{served_model or model}|mode={mode}|effort={effort}",
        "arm": arm,
        "format": fmt,
        "prompt_variant": variant,
        "vignette_id": item["vignette_id"],
        "replicate": rep,
        "seed": seed,
        "menu_order": menu,
        "decoding": {
            "temperature": None,
            "top_p": None,
            "top_k": None,
            "seed_sent": False,
            "max_tokens": max_tokens,
            "enable_thinking": not disable_thinking,
            "thinking_control": "disabled" if disable_thinking else f"adaptive:{effort}",
            "effort": None if disable_thinking else effort,
            "api_mode": mode,
        },
        "harness_version": __version__,
        "system_prompt_sha256": run_eval.prompt_sha256(variant, fmt),
        "vignettes_sha256": vignettes_hash,
        "mock": False,
        "mock_policy": None,
        "raw_content": final_text,
        "thought_trace": thought,
        "parsed_json": parsed,
        "parse_error": parse_error if not api_error else (parse_error or api_error),
        "tool_trace": tool_trace,
        "usage": usage,
        "cost_usd": cost,
        "latency_s": round(latency_s, 3),
        "api_error": api_error,
        "finish_reason": _map_stop_reason(finish_reason),
        "served_model": served_model or model,
        "batch_ids": batch_ids or [],
    }


# ---------------------------------------------------------------------------
# Synchronous live execution (used for smoke tests & --mode sync)
# ---------------------------------------------------------------------------
def run_sync_one(
    *,
    api_key: str,
    model: str,
    item: dict[str, Any],
    arm: str,
    fmt: str,
    rep: int,
    seed: int,
    menu: list[str],
    effort: str,
    max_tokens: int,
    thinking_display: str,
    disable_thinking: bool,
    enable_cache: bool,
    vignettes_hash: str,
) -> dict[str, Any]:
    variant = int(item.get("prompt_variant", 0))
    messages: list[dict[str, Any]] = [
        {"role": "user", "content": run_eval.build_user_prompt(item, arm, menu, fmt)},
    ]
    tool_trace: list[dict[str, Any]] = []
    reasoning: list[str] = []
    usage = _empty_usage()
    final_text, api_error, stop_reason, served_model = "", None, None, None
    started = time.perf_counter()

    for turn in range(6):
        msg_payload = add_turn_cache_breakpoint(messages) if (enable_cache and turn > 0) else messages
        params = build_message_params(
            model=model, arm=arm, fmt=fmt, prompt_variant=variant, messages=msg_payload,
            max_tokens=max_tokens, effort=effort, thinking_display=thinking_display,
            disable_thinking=disable_thinking, enable_cache=enable_cache,
        )
        try:
            resp = _request_json("POST", f"{API_BASE}/v1/messages", api_key, params)
        except AnthropicHTTPError as exc:
            if exc.status in FATAL_STATUS:
                raise run_eval.FatalAPIError(str(exc)) from exc
            api_error = str(exc)[:500]
            break

        served_model = resp.get("model") or served_model
        _merge_usage(usage, resp.get("usage"))
        content = resp.get("content") or []
        stop_reason = resp.get("stop_reason")
        t_thoughts, t_texts, t_tools = _extract_blocks(content)
        reasoning.extend(t_thoughts)

        if stop_reason != "tool_use" or not t_tools:
            final_text = "\n".join(t_texts)
            break

        # Preserve assistant content verbatim (including thinking blocks + signatures).
        messages.append({"role": "assistant", "content": content})
        tool_results: list[dict[str, Any]] = []
        for tb in t_tools:
            tname = tb["name"]
            tinput = tb.get("input") or {}
            result = dispatch_tool_call(tname, tinput)
            tool_trace.append({"name": tname, "arguments": json.dumps(tinput), "result": result})
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tb["id"],
                "content": json.dumps(result),
            })
        messages.append({"role": "user", "content": tool_results})
    else:
        api_error = api_error or "tool_loop_not_finished"

    return _build_record(
        model=model, served_model=served_model, arm=arm, fmt=fmt, item=item, rep=rep, seed=seed,
        menu=menu, effort=effort, max_tokens=max_tokens, disable_thinking=disable_thinking,
        mode="sync", vignettes_hash=vignettes_hash, final_text=final_text, reasoning_parts=reasoning,
        tool_trace=tool_trace, usage=usage, latency_s=time.perf_counter() - started,
        api_error=api_error, finish_reason=stop_reason,
    )


# ---------------------------------------------------------------------------
# 50%-OFF Multi-Round Message Batches Engine
# ---------------------------------------------------------------------------
def _state_path(out_path: Path) -> Path:
    return Path(str(out_path) + ".batch_state.json")


def _save_state(path: Path, state: dict[str, Any]) -> None:
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _custom_id(job_idx: int, turn: int) -> str:
    return f"j{job_idx:06d}_t{turn}"


def _estimate_round_cost_usd(
    model: str, active_states: list[dict[str, Any]], *, avg_in_per_req: float = 2000.0, avg_out_per_req: float = 450.0,
) -> float:
    r = pricing_for(model)
    n = len(active_states)
    return 0.5 * (n * avg_in_per_req * r["in"] + n * avg_out_per_req * r["out"]) / 1e6


def _write_meta(args: argparse.Namespace, out_path: Path, vignettes_hash: str, extra: dict[str, Any]) -> None:
    fmt = getattr(args, "format", "standard")
    vfile = getattr(args, "vignettes", None) or getattr(args, "pilot_file", None)
    meta = {
        "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "harness_version": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "provider": "anthropic",
        "api_base": API_BASE,
        "anthropic_version": ANTHROPIC_VERSION,
        "system_prompt_sha256_by_wording": [run_eval.prompt_sha256(v, fmt) for v in range(len(run_eval._LEADS))],
        "vignettes_file": str(vfile),
        "vignettes_sha256": vignettes_hash,
        **extra,
    }
    Path(str(out_path) + ".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def run_batch_pipeline(
    *,
    api_key: str,
    model: str,
    items_by_id: dict[str, dict[str, Any]],
    jobs: list[tuple[str, dict[str, Any], int]],
    out_path: Path,
    fmt: str,
    seed_base: int,
    effort_std: str,
    effort_think: str,
    max_tok_std: int,
    max_tok_think: int,
    thinking_display: str,
    disable_thinking: bool,
    enable_cache: bool,
    vignettes_hash: str,
    max_usd: float,
    poll_seconds: float,
    chunk_size: int,
) -> dict[str, Any]:
    """Run all pending jobs through Anthropic's 50%-off Message Batches API with automatic multi-round tool loops.

    State is checkpointed to `<out>.batch_state.json` after every batch submission and download,
    so Ctrl+C or closing the terminal never loses progress or double-bills.
    """
    st_path = _state_path(out_path)
    if st_path.exists():
        state = json.loads(st_path.read_text(encoding="utf-8"))
        print(f"  Resuming saved batch state from {st_path.name} "
              f"(spent so far: ${state.get('spent_usd', 0.0):.3f}, active jobs: {len(state.get('active', {}))})")
    else:
        # Sort jobs by (arm, prompt_variant, vignette_id, replicate) to maximize prompt-cache hits.
        sorted_jobs = sorted(
            jobs,
            key=lambda j: (j[0], int(j[1].get("prompt_variant", 0)), j[1]["vignette_id"], j[2]),
        )
        active: dict[str, dict[str, Any]] = {}
        for idx, (arm, item, rep) in enumerate(sorted_jobs):
            seed = seed_base + rep
            menu = run_eval.shuffled_menu(item, rep, seed_base, fmt)
            active[str(idx)] = {
                "job_idx": idx,
                "arm": arm,
                "vignette_id": item["vignette_id"],
                "replicate": rep,
                "seed": seed,
                "menu": menu,
                "turn": 0,
                "messages": [{"role": "user", "content": run_eval.build_user_prompt(item, arm, menu, fmt)}],
                "tool_trace": [],
                "reasoning": [],
                "usage": _empty_usage(),
                "batch_ids": [],
                "served_model": None,
            }
        state = {
            "model": model,
            "format": fmt,
            "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "spent_usd": 0.0,
            "completed_count": 0,
            "pending_batches": [],  # list of {"batch_id": str, "turn": int, "id_map": {custom_id: job_key}}
            "active": active,
        }
        _save_state(st_path, state)

    written_this_session = 0

    while state["active"] or state["pending_batches"]:
        # 1. If batches are already in flight, poll until all finish, then ingest results.
        if state["pending_batches"]:
            still_pending = []
            for binfo in state["pending_batches"]:
                bid = binfo["batch_id"]
                info = _request_json("GET", f"{API_BASE}/v1/messages/batches/{bid}", api_key)
                status = info.get("processing_status")
                rc = info.get("request_counts") or {}
                print(
                    f"  [batch {bid}] status={status} "
                    f"(processing={rc.get('processing', 0)}, succeeded={rc.get('succeeded', 0)}, "
                    f"errored={rc.get('errored', 0)}, canceled={rc.get('canceled', 0)})",
                    flush=True,
                )
                if status != "ended":
                    still_pending.append(binfo)
                    continue

                results_url = info.get("results_url")
                if not results_url:
                    raise SystemExit(f"Batch {bid} ended with no results_url: {info}")
                lines = _request_jsonl(results_url, api_key)
                id_map: dict[str, str] = binfo["id_map"]
                finished_records: list[dict[str, Any]] = []

                for entry in lines:
                    cid = entry.get("custom_id")
                    jkey = id_map.get(cid)
                    if jkey is None or jkey not in state["active"]:
                        continue
                    js = state["active"][jkey]
                    item = items_by_id[js["vignette_id"]]
                    arm = js["arm"]
                    is_think = arm in run_eval.THINK_ARMS
                    effort = effort_think if is_think else effort_std
                    max_tok = max_tok_think if is_think else max_tok_std
                    res = entry.get("result") or {}
                    rtype = res.get("type")

                    if rtype != "succeeded":
                        err_msg = f"batch_{rtype}: {json.dumps(res.get('error') or res)[:300]}"
                        rec = _build_record(
                            model=model, served_model=js["served_model"], arm=arm, fmt=fmt, item=item,
                            rep=js["replicate"], seed=js["seed"], menu=js["menu"], effort=effort,
                            max_tokens=max_tok, disable_thinking=disable_thinking, mode="batch",
                            vignettes_hash=vignettes_hash, final_text="", reasoning_parts=js["reasoning"],
                            tool_trace=js["tool_trace"], usage=js["usage"], latency_s=0.0,
                            api_error=err_msg, finish_reason=None, batch_ids=js["batch_ids"],
                        )
                        finished_records.append(rec)
                        del state["active"][jkey]
                        continue

                    msg = res["message"]
                    js["served_model"] = msg.get("model") or js["served_model"]
                    u_turn = msg.get("usage") or {}
                    _merge_usage(js["usage"], u_turn)
                    state["spent_usd"] += usage_cost_usd(model, u_turn, batch=True)

                    content = msg.get("content") or []
                    stop_reason = msg.get("stop_reason")
                    t_thoughts, t_texts, t_tools = _extract_blocks(content)
                    js["reasoning"].extend(t_thoughts)

                    if stop_reason == "tool_use" and t_tools and js["turn"] < 5:
                        js["messages"].append({"role": "assistant", "content": content})
                        tool_results = []
                        for tb in t_tools:
                            tname = tb["name"]
                            tinput = tb.get("input") or {}
                            out_val = dispatch_tool_call(tname, tinput)
                            js["tool_trace"].append({
                                "name": tname, "arguments": json.dumps(tinput), "result": out_val,
                            })
                            tool_results.append({
                                "type": "tool_result",
                                "tool_use_id": tb["id"],
                                "content": json.dumps(out_val),
                            })
                        js["messages"].append({"role": "user", "content": tool_results})
                        js["turn"] += 1
                    else:
                        api_err = "tool_loop_not_finished" if (stop_reason == "tool_use" and t_tools) else None
                        rec = _build_record(
                            model=model, served_model=js["served_model"], arm=arm, fmt=fmt, item=item,
                            rep=js["replicate"], seed=js["seed"], menu=js["menu"], effort=effort,
                            max_tokens=max_tok, disable_thinking=disable_thinking, mode="batch",
                            vignettes_hash=vignettes_hash, final_text="\n".join(t_texts),
                            reasoning_parts=js["reasoning"], tool_trace=js["tool_trace"],
                            usage=js["usage"], latency_s=0.0, api_error=api_err,
                            finish_reason=stop_reason, batch_ids=js["batch_ids"],
                        )
                        finished_records.append(rec)
                        del state["active"][jkey]

                if finished_records:
                    with out_path.open("a", encoding="utf-8", newline="\n") as f:
                        for rec in finished_records:
                            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    written_this_session += len(finished_records)
                    state["completed_count"] += len(finished_records)
                print(
                    f"  [batch {bid}] ingested {len(finished_records)} finished replies; "
                    f"{len(state['active'])} awaiting next tool round; cumulative spend: ${state['spent_usd']:.3f}",
                    flush=True,
                )

            state["pending_batches"] = still_pending
            _save_state(st_path, state)
            if still_pending:
                time.sleep(poll_seconds)
                continue

        # 2. No batches pending: submit the next round for all remaining active jobs (in chunks).
        if not state["active"]:
            break

        if state["spent_usd"] >= max_usd:
            print(
                f"  STOPPED by --max-usd guard: spent ${state['spent_usd']:.2f} >= limit ${max_usd:.2f}. "
                f"{len(state['active'])} jobs remain saved in {st_path.name}."
            )
            break

        active_keys = sorted(state["active"].keys(), key=lambda k: int(k))
        # Group by turn so every round submits cleanly
        chunk_keys = active_keys[:chunk_size]
        requests_payload: list[dict[str, Any]] = []
        id_map = {}
        turn_tag = state["active"][chunk_keys[0]]["turn"]
        for jkey in chunk_keys:
            js = state["active"][jkey]
            item = items_by_id[js["vignette_id"]]
            arm = js["arm"]
            is_think = arm in run_eval.THINK_ARMS
            effort = effort_think if is_think else effort_std
            max_tok = max_tok_think if is_think else max_tok_std
            msgs = add_turn_cache_breakpoint(js["messages"]) if (enable_cache and js["turn"] > 0) else js["messages"]
            params = build_message_params(
                model=model, arm=arm, fmt=fmt, prompt_variant=int(item.get("prompt_variant", 0)),
                messages=msgs, max_tokens=max_tok, effort=effort, thinking_display=thinking_display,
                disable_thinking=disable_thinking, enable_cache=enable_cache,
            )
            cid = _custom_id(js["job_idx"], js["turn"])
            id_map[cid] = jkey
            requests_payload.append({"custom_id": cid, "params": params})

        print(
            f"  Submitting batch of {len(requests_payload)} requests (turn {turn_tag}, "
            f"cumulative spend ${state['spent_usd']:.3f} / cap ${max_usd:.2f})...",
            flush=True,
        )
        resp = _request_json("POST", f"{API_BASE}/v1/messages/batches", api_key, {"requests": requests_payload})
        bid = resp["id"]
        for jkey in chunk_keys:
            state["active"][jkey]["batch_ids"].append(bid)
        state["pending_batches"].append({"batch_id": bid, "turn": turn_tag, "id_map": id_map})
        _save_state(st_path, state)
        print(f"  Submitted batch {bid} (status={resp.get('processing_status')}). Safe to Ctrl+C; re-run to resume.",
              flush=True)
        time.sleep(min(poll_seconds, 10.0))

    if not state["active"] and not state["pending_batches"] and st_path.exists():
        # Archive completed batch state for provenance, removing active queue
        done_state = Path(str(out_path) + ".batch_done.json")
        _save_state(done_state, state)
        st_path.unlink(missing_ok=True)

    return {
        "model": model,
        "mode": "batch",
        "written": written_this_session,
        "remaining": len(state["active"]),
        "spent_usd": round(state["spent_usd"], 4),
        "out": str(out_path),
    }


# ---------------------------------------------------------------------------
# Subcommands: check, smoke, run, status, stop
# ---------------------------------------------------------------------------
def _summarise_file(path: Path, model: str, batch: bool) -> dict[str, Any]:
    if not path.exists():
        return {}
    recs = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not recs:
        return {}
    n = len(recs)
    parsed = sum(1 for r in recs if r.get("parsed_json"))
    thought = sum(1 for r in recs if r.get("thought_trace"))
    failed = sum(1 for r in recs if not run_eval.model_outcome(r))
    tools_used = sum(1 for r in recs if r.get("tool_trace"))
    u_tot = _empty_usage()
    cost_sync = 0.0
    cost_batch = 0.0
    for r in recs:
        ru = r.get("usage") or {}
        _merge_usage(u_tot, ru)
        cost_sync += usage_cost_usd(model, ru, batch=False)
        cost_batch += usage_cost_usd(model, ru, batch=True)
    served = sorted({str(r.get("served_model")) for r in recs})
    print(f"  {path.name}: {n} replies | parsed={parsed}/{n} ({100*parsed/n:.1f}%) | "
          f"thought={thought}/{n} | tools={tools_used}/{n} | errors={failed} | served={', '.join(served)}")
    print(f"  tokens: {u_tot['input_tokens']:,} in, {u_tot['cache_creation_input_tokens']:,} cache_w, "
          f"{u_tot['cache_read_input_tokens']:,} cache_r, {u_tot['output_tokens']:,} out")
    print(f"  measured cost: ${cost_sync:.4f} (sync) | ${cost_batch:.4f} (50%-off batch)")
    return {"n": n, "parsed": parsed, "usage": u_tot, "cost_sync": cost_sync, "cost_batch": cost_batch}


def cmd_check(args: argparse.Namespace) -> None:
    """$0.00 check: verify API key, inspect available models, and count exact Claude 5 input tokens."""
    api_key = _api_key(args.key_env)
    models_resp = _request_json("GET", f"{API_BASE}/v1/models?limit=100", api_key)
    avail = {m["id"]: m for m in models_resp.get("data") or []}
    print(f"Anthropic API connection OK. {len(avail)} models visible on this account.\n")

    pilot_items = [json.loads(l) for l in args.pilot_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    sample = pilot_items[0]
    cards_dir = args.out_dir / "model_cards"
    cards_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    for model in args.models:
        card = avail.get(model)
        status = "AVAILABLE" if card else "NOT IN /v1/models LIST (may still resolve as alias)"
        if card:
            (cards_dir / f"{model}.json").write_text(
                json.dumps({"retrieved_utc": now, "card": card}, indent=2), encoding="utf-8"
            )
        r = pricing_for(model)
        print(f"{model}: {status}")
        print(f"  Batch 50%-off rates ($/MTok): in=${r['in']*0.5:.3f}, out=${r['out']*0.5:.3f}, "
              f"cache_5m_w=${r['cache_5m_write']*0.5:.4f}, cache_r=${r['cache_read']*0.5:.4f}")
        # Free token-count call for closed_book and rule_supplied
        for arm in ("closed_book", "rule_supplied"):
            menu = run_eval.shuffled_menu(sample, 1, args.seed, "standard")
            params = build_message_params(
                model=model, arm=arm, fmt="standard", prompt_variant=int(sample.get("prompt_variant", 0)),
                messages=[{"role": "user", "content": run_eval.build_user_prompt(sample, arm, menu, "standard")}],
                max_tokens=DEFAULT_MAX_TOKENS_STANDARD, effort=args.effort_standard,
                thinking_display=args.thinking_display, disable_thinking=args.disable_thinking, enable_cache=True,
            )
            params.pop("max_tokens", None)
            params.pop("output_config", None)
            try:
                tc = _request_json("POST", f"{API_BASE}/v1/messages/count_tokens", api_key, params)
                print(f"  exact input tokens ({arm:13s}, sample case): {tc.get('input_tokens')} tok (free endpoint)")
            except AnthropicHTTPError as exc:
                print(f"  count_tokens ({arm:13s}) -> {exc}")
        print()


def cmd_smoke(args: argparse.Namespace) -> None:
    """Run 20 pilot calls per model (10 cases x 2 arms, sync) and project exact full-run USD costs."""
    api_key = _api_key(args.key_env)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    vignettes_hash = run_eval.sha256_file(args.pilot_file)
    all_items = [json.loads(l) for l in args.pilot_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    items = run_eval.spread(run_eval.select_items(all_items, "ladder"), args.smoke_cases)
    arms = ("closed_book", "rule_supplied")

    print(f"Running Claude smoke test: {len(items)} pilot cases x {len(arms)} arms = {len(items)*len(arms)} calls/model\n")
    grand_spent = 0.0
    forecasts: list[tuple[str, float, float, float, float]] = []

    for model in args.models:
        out_path = args.out_dir / f"smoke_{model}.jsonl"
        done = run_eval.load_done(out_path)
        jobs = [
            (arm, item, 1) for arm in arms for item in items
            if (model, arm, "standard", item["vignette_id"], 1) not in done
        ]
        _write_meta(args, out_path, vignettes_hash, {
            "model": model, "mode": "sync_smoke", "effort_standard": args.effort_standard,
            "disable_thinking": args.disable_thinking, "arms": list(arms),
        })
        print(f"=== Smoke: {model} ({len(jobs)} new calls, {len(done)} already done) -> {out_path} ===")
        lock = threading.Lock()
        spent_m = 0.0

        def worker(job: tuple[str, dict[str, Any], int]) -> dict[str, Any]:
            arm, item, rep = job
            menu = run_eval.shuffled_menu(item, rep, args.seed, "standard")
            return run_sync_one(
                api_key=api_key, model=model, item=item, arm=arm, fmt="standard", rep=rep,
                seed=args.seed + rep, menu=menu, effort=args.effort_standard,
                max_tokens=args.max_tokens_standard, thinking_display=args.thinking_display,
                disable_thinking=args.disable_thinking, enable_cache=not args.no_cache,
                vignettes_hash=vignettes_hash,
            )

        with out_path.open("a", encoding="utf-8", newline="\n") as f, \
                ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
            futs = [pool.submit(worker, j) for j in jobs]
            for fut in as_completed(futs):
                rec = fut.result()
                with lock:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    f.flush()
                    spent_m += float(rec.get("cost_usd") or 0.0)
                    if grand_spent + spent_m >= args.max_usd:
                        for other in futs:
                            other.cancel()
                        raise SystemExit(f"Stopped smoke test at --max-usd=${args.max_usd:.2f}")

        grand_spent += spent_m
        s = _summarise_file(out_path, model, batch=False)
        if s and s["n"] > 0:
            per_call_batch = s["cost_batch"] / s["n"]
            c_2882 = per_call_batch * 2882
            c_7620 = per_call_batch * 7620
            c_8646 = per_call_batch * 8646
            forecasts.append((model, per_call_batch * 1000, c_2882, c_7620, c_8646))
        print()

    if forecasts:
        print("=== EMPIRICALLY CALIBRATED 50%-OFF BATCH COST FORECAST (FROM LIVE SMOKE TOKENS) ===")
        print(f"{'Model':20s} | {'$/1k calls':>10s} | {'2,882 (1 rep)':>13s} | {'7,620 (EVREN)':>13s} | {'8,646 (All 3x)':>14s}")
        for m, p1k, c1, c2, c3 in forecasts:
            print(f"{m:20s} | ${p1k:9.3f} | ${c1:12.2f} | ${c2:12.2f} | ${c3:13.2f}")
        print(f"\nTotal smoke spend: ${grand_spent:.4f}")


def cmd_run(args: argparse.Namespace) -> None:
    """Run an exploratory full/subset Claude 5 evaluation in 50%-off Batch (default) or sync mode."""
    if not args.confirm_registered:
        raise SystemExit("Main vignette runs require --confirm-registered (OSF osf.io/ey4a2).")
    api_key = "" if args.dry_run else _api_key(args.key_env)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    all_items = [json.loads(l) for l in args.vignettes.read_text(encoding="utf-8").splitlines() if l.strip()]
    items = run_eval.spread(run_eval.select_items(all_items, args.subset), args.limit)
    if args.controls_only:
        items = [i for i in items if i.get("control_type") != "ladder"]
    if args.control_type:
        items = [i for i in items if i.get("control_type") == args.control_type]
    items_by_id = {i["vignette_id"]: i for i in items}
    vignettes_hash = run_eval.sha256_file(args.vignettes)

    model = args.model
    if args.out:
        out_path = args.out
    elif args.control_type:
        out_path = args.out_dir / f"supp_{model}_{args.control_type}_{'_'.join(args.arms)}.jsonl"
    elif args.controls_only:
        out_path = args.out_dir / f"supp_{model}_controls_{'_'.join(args.arms)}.jsonl"
    elif args.format != "standard":
        out_path = args.out_dir / f"supp_{model}_{args.subset}_{args.format}.jsonl"
    else:
        out_path = args.out_dir / f"supp_full_{model}.jsonl"
    done = run_eval.load_done(out_path)
    jobs = [
        (arm, item, rep)
        for arm in args.arms
        for item in items
        for rep in range(1, args.replicates + 1)
        if (model, arm, args.format, item["vignette_id"], rep) not in done
    ]
    print(f"Model: {model} | mode={args.mode} | out={out_path}")
    print(f"Cases: {len(items)} | arms={args.arms} | reps={args.replicates} | "
          f"pending={len(jobs)} | already_done={len(done)} | max_usd=${args.max_usd:.2f}")
    if args.dry_run:
        r = pricing_for(model)
        mult = 0.5 if args.mode == "batch" else 1.0
        n_cb = sum(1 for a, _, _ in jobs if a == "closed_book")
        n_tool = len(jobs) - n_cb
        n_think = sum(1 for a, _, _ in jobs if a in run_eval.THINK_ARMS)
        est_in_m = (n_cb * 625 + n_tool * 2835) / 1e6
        est_out_m = ((len(jobs) - n_think) * 450 + n_think * 1850) / 1e6
        est_nocache = mult * (est_in_m * r["in"] + est_out_m * r["out"])
        est_cached = mult * ((n_cb * 625 + n_tool * 1400) / 1e6 * r["in"] + (n_tool * 1435) / 1e6 * r["cache_read"] + est_out_m * r["out"])
        print(f"DRY RUN — nothing sent. Rough estimate ({args.mode}): ${est_cached:.2f} (with cache) to ${est_nocache:.2f} (no cache).")
        return

    _write_meta(args, out_path, vignettes_hash, {
        "model": model, "mode": args.mode, "subset": args.subset, "format": args.format,
        "arms": list(args.arms), "replicates": args.replicates,
        "effort_standard": args.effort_standard, "effort_thinking": args.effort_thinking,
        "disable_thinking": args.disable_thinking, "max_usd": args.max_usd,
    })

    if not jobs and not _state_path(out_path).exists():
        print("All requested replies are already complete.")
        _summarise_file(out_path, model, batch=(args.mode == "batch"))
        return

    if args.mode == "batch":
        summary = run_batch_pipeline(
            api_key=api_key, model=model, items_by_id=items_by_id, jobs=jobs, out_path=out_path,
            fmt=args.format, seed_base=args.seed, effort_std=args.effort_standard,
            effort_think=args.effort_thinking, max_tok_std=args.max_tokens_standard,
            max_tok_think=args.max_tokens_thinking, thinking_display=args.thinking_display,
            disable_thinking=args.disable_thinking, enable_cache=not args.no_cache,
            vignettes_hash=vignettes_hash, max_usd=args.max_usd, poll_seconds=args.poll_seconds,
            chunk_size=args.batch_chunk,
        )
        print("Batch summary:", json.dumps(summary))
        _summarise_file(out_path, model, batch=True)
        return

    # Live synchronous mode with hard --max-usd guard
    lock = threading.Lock()
    stop = threading.Event()
    spent = 0.0
    written = 0

    def worker(job: tuple[str, dict[str, Any], int]) -> dict[str, Any] | None:
        if stop.is_set():
            return None
        arm, item, rep = job
        is_think = arm in run_eval.THINK_ARMS
        effort = args.effort_thinking if is_think else args.effort_standard
        max_tok = args.max_tokens_thinking if is_think else args.max_tokens_standard
        menu = run_eval.shuffled_menu(item, rep, args.seed, args.format)
        return run_sync_one(
            api_key=api_key, model=model, item=item, arm=arm, fmt=args.format, rep=rep,
            seed=args.seed + rep, menu=menu, effort=effort, max_tokens=max_tok,
            thinking_display=args.thinking_display, disable_thinking=args.disable_thinking,
            enable_cache=not args.no_cache, vignettes_hash=vignettes_hash,
        )

    with out_path.open("a", encoding="utf-8", newline="\n") as f, \
            ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
        futs = [pool.submit(worker, j) for j in jobs]
        for fut in as_completed(futs):
            try:
                rec = fut.result()
            except CancelledError:
                continue
            if rec is None:
                continue
            with lock:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                written += 1
                spent += float(rec.get("cost_usd") or 0.0)
                if written % 50 == 0:
                    print(f"  progress: {written}/{len(jobs)} written | spent ${spent:.3f} / ${args.max_usd:.2f}",
                          flush=True)
                if spent >= args.max_usd and not stop.is_set():
                    stop.set()
                    for other in futs:
                        other.cancel()
                    print(f"  STOPPED by --max-usd=${args.max_usd:.2f} at ${spent:.3f}.")
    _summarise_file(out_path, model, batch=False)


def cmd_status(args: argparse.Namespace) -> None:
    """$0.00 status check across Anthropic's Message Batches API and local state files."""
    api_key = _api_key(args.key_env)
    resp = _request_json("GET", f"{API_BASE}/v1/messages/batches?limit=20", api_key)
    batches = resp.get("data") or []
    print(f"Recent Anthropic Message Batches ({len(batches)} shown):")
    for b in batches:
        rc = b.get("request_counts") or {}
        print(
            f"  {b['id']} | status={b.get('processing_status'):11s} | created={b.get('created_at')} | "
            f"proc={rc.get('processing', 0)} ok={rc.get('succeeded', 0)} "
            f"err={rc.get('errored', 0)} canc={rc.get('canceled', 0)}"
        )
    if args.out_dir.exists():
        states = sorted(args.out_dir.glob("*.batch_state.json"))
        if states:
            print("\nLocal active batch state files:")
            for sp in states:
                st = json.loads(sp.read_text(encoding="utf-8"))
                print(f"  {sp.name}: model={st.get('model')} active_jobs={len(st.get('active', {}))} "
                      f"pending_batches={[x['batch_id'] for x in st.get('pending_batches', [])]} "
                      f"spent=${st.get('spent_usd', 0.0):.3f}")


def cmd_stop(args: argparse.Namespace) -> None:
    """Immediately cancel one or all in-progress Anthropic Message Batches."""
    api_key = _api_key(args.key_env)
    ids = list(args.batch_id or [])
    if args.all:
        resp = _request_json("GET", f"{API_BASE}/v1/messages/batches?limit=50", api_key)
        ids.extend(
            b["id"] for b in (resp.get("data") or [])
            if b.get("processing_status") == "in_progress"
        )
    ids = sorted(set(ids))
    if not ids:
        print("No in-progress batches found to cancel.")
        return
    for bid in ids:
        res = _request_json("POST", f"{API_BASE}/v1/messages/batches/{bid}/cancel", api_key, {})
        print(f"Cancel requested for {bid}: status={res.get('processing_status')}")


# ---------------------------------------------------------------------------
# CLI parser
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Exploratory Claude 5.x evaluation harness (sync + 50%-off multi-round Batch API)."
    )
    sub = p.add_subparsers(dest="command", required=True)

    def add_common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--key-env", default="ANTHROPIC_API_KEY")
        sp.add_argument("--out-dir", type=Path, default=Path("results/claude"))
        sp.add_argument("--seed", type=int, default=20261216)
        sp.add_argument("--effort-standard", choices=VALID_EFFORTS, default="low")
        sp.add_argument("--effort-thinking", choices=VALID_EFFORTS, default="high")
        sp.add_argument("--thinking-display", choices=VALID_DISPLAYS, default="summarized")
        sp.add_argument("--disable-thinking", action="store_true",
                        help="Attempt thinking.type='disabled' (unsupported on Opus/Sonnet/Fable 5.x)")
        sp.add_argument("--no-cache", action="store_true", help="Disable ephemeral prompt caching")

    p_chk = sub.add_parser("check", help="$0 check: verify key, model list, and exact Claude 5 input token counts")
    add_common(p_chk)
    p_chk.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS))
    p_chk.add_argument("--pilot-file", type=Path, default=Path("data/vignettes_pilot.jsonl"))

    p_smk = sub.add_parser("smoke", help="20 pilot calls/model (sync) + empirically calibrated Batch cost forecast")
    add_common(p_smk)
    p_smk.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS))
    p_smk.add_argument("--pilot-file", type=Path, default=Path("data/vignettes_pilot.jsonl"))
    p_smk.add_argument("--smoke-cases", type=int, default=10)
    p_smk.add_argument("--concurrency", type=int, default=4)
    p_smk.add_argument("--max-tokens-standard", type=int, default=DEFAULT_MAX_TOKENS_STANDARD)
    p_smk.add_argument("--max-usd", type=float, default=5.0, help="Hard USD ceiling for smoke test (default $5)")

    p_run = sub.add_parser("run", help="Run exploratory Claude 5 evaluation (50%-off batch default, resumable)")
    add_common(p_run)
    p_run.add_argument("--model", required=True)
    p_run.add_argument("--mode", choices=("batch", "sync"), default="batch")
    p_run.add_argument("--vignettes", type=Path, default=Path("data/vignettes_full.jsonl"))
    p_run.add_argument("--out", type=Path, default=None)
    p_run.add_argument("--subset", choices=run_eval.SUBSETS, default="all")
    p_run.add_argument("--controls-only", action="store_true", help="Run only the 171 control cases")
    p_run.add_argument("--control-type", choices=("contrast", "note", "sex_swap"), default=None,
                       help="Run only one control type (e.g. 'contrast' for the 10 angioedema cases)")
    p_run.add_argument("--arms", nargs="+", choices=run_eval.VALID_ARMS, default=["closed_book", "rule_supplied"])
    p_run.add_argument("--format", choices=run_eval.FORMATS, default="standard")
    p_run.add_argument("--replicates", type=int, default=3)
    p_run.add_argument("--limit", type=int, default=None)
    p_run.add_argument("--concurrency", type=int, default=6)
    p_run.add_argument("--max-tokens-standard", type=int, default=DEFAULT_MAX_TOKENS_STANDARD)
    p_run.add_argument("--max-tokens-thinking", type=int, default=DEFAULT_MAX_TOKENS_THINKING)
    p_run.add_argument("--max-usd", type=float, default=40.0,
                       help="Hard session spend cap in USD (stops submitting new rounds if reached)")
    p_run.add_argument("--dry-run", action="store_true",
                       help="Preview exact pending case/call counts and rough USD without calling the API")
    p_run.add_argument("--poll-seconds", type=float, default=30.0)
    p_run.add_argument("--batch-chunk", type=int, default=5000,
                       help="Max requests per Anthropic batch submission (<=100,000)")
    p_run.add_argument("--confirm-registered", action="store_true")

    p_st = sub.add_parser("status", help="$0 status check of active/completed Anthropic batches")
    p_st.add_argument("--key-env", default="ANTHROPIC_API_KEY")
    p_st.add_argument("--out-dir", type=Path, default=Path("results/claude"))

    p_stop = sub.add_parser("stop", help="Cancel in-progress Anthropic batch(es) immediately")
    p_stop.add_argument("--key-env", default="ANTHROPIC_API_KEY")
    p_stop.add_argument("--batch-id", nargs="*", help="Specific msgbatch_... ID(s) to cancel")
    p_stop.add_argument("--all", action="store_true", help="Cancel all currently in-progress batches")
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    if args.command == "check":
        cmd_check(args)
    elif args.command == "smoke":
        cmd_smoke(args)
    elif args.command == "run":
        cmd_run(args)
    elif args.command == "status":
        cmd_status(args)
    elif args.command == "stop":
        cmd_stop(args)


if __name__ == "__main__":
    sys.exit(main())
