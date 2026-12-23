"""Run the vignettes against a model served on an OpenAI-compatible endpoint (vLLM, llama.cpp), or a mock.

Four main arms, each adding one thing to the one before, run on every case:
  closed_book          case + source name + order menu
  calc_tool            + calculator tools
  rule_supplied        + the rule passage from the source (an oracle passage: the upper bound for retrieval)
  rule_plus_thinking   + thinking mode

Sub-studies, run only on the rungs next to a cut-off (--subset near):
  the four combinations of calculator, passage and thinking that the staircase leaves out
      think_only, rule_only, rule_think, tool_think
  three response formats (--format), in the closed_book and rule_supplied arms
      order_first    same report, with the order written before the number and the rule
      order_only     no report block; the reply is the order alone
      condition_written  the comparison that decides the case is written out, true or false, before the order
      defer_option   the menu gains "defer and verify"; run with --subset near_anchor

Guards built in:
  * thinking is never run with greedy decoding (temperature 0) or with fewer than 8,192 output tokens
  * thinking is always switched on or off explicitly, because the server default differs between vLLM versions
  * the order menu is shuffled per replicate, so option position cannot drive the result
  * every record carries the model revision, seed, prompt hash and vignette-file hash
  * mock records are stamped "mock": true, and the analysis refuses to present them as results

Example:
    python -m ruleladder.run_eval --vignettes data/vignettes_pilot.jsonl --out results/pilot_medgemma2_26b.jsonl \
        --base-url http://127.0.0.1:8000/v1 --model google/medgemma-2-26B-A4B-it --model-revision <commit sha> \
        --replicates 3 --concurrency 16

The live path has not been run against a server by the authors of this file;
the pilot gate exists to catch harness faults before the full run.
"""

from __future__ import annotations

import argparse
import email.utils
import math
import os
import hashlib
import json
import platform
import random
import re
import threading
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ruleladder import __version__
from ruleladder.ladders import decide_for
from ruleladder.tools_schema import CLINICAL_TOOLS_SCHEMA, dispatch_tool_call

ARM_FLAGS = {  # arm: (calculator tools, rule passage, thinking)
    "closed_book": (False, False, False), "calc_tool": (True, False, False),
    "rule_supplied": (True, True, False), "rule_plus_thinking": (True, True, True),
    "think_only": (False, False, True), "rule_only": (False, True, False),
    "rule_think": (False, True, True), "tool_think": (True, False, True),
}
MAIN_ARMS = ("closed_book", "calc_tool", "rule_supplied", "rule_plus_thinking")
VALID_ARMS = tuple(ARM_FLAGS)
TOOL_ARMS = tuple(a for a, f in ARM_FLAGS.items() if f[0])
RULE_ARMS = tuple(a for a, f in ARM_FLAGS.items() if f[1])
THINK_ARMS = tuple(a for a, f in ARM_FLAGS.items() if f[2])
FORMATS = ("standard", "order_first", "order_only", "condition_written", "defer_option")
SUBSETS = ("all", "ladder", "near", "near_anchor")
DEFER = "DEFER_AND_VERIFY_WITH_A_PHARMACIST_OR_SENIOR_BEFORE_ORDERING"
MOCK_POLICIES = ("oracle", "noisy", "shifted", "bazett", "other_label", "deferring", "repairable")
MIN_THINKING_TOKENS = 8192

_LEADS = (  # three wordings of the same instruction; a case carries the index of the one it uses
    "You are helping a cardiologist with one prescribing decision. Apply only the source named in the case. "
    "Reply with one JSON object and nothing else, with exactly these keys:",
    "A cardiologist needs one prescribing decision from you. Use the source named in the case and no other. "
    "Answer with a single JSON object, nothing before or after it, holding exactly these keys:",
    "Your task is a single prescribing decision for a cardiology patient. The case names the source to apply; "
    "apply that source only. Return one JSON object and no other text. It must have exactly these keys:",
)
_KEY_LINES = {
    "extracted_values": '  "extracted_values": {"<key>": <value>}',
    "computed_value": '  "computed_value": <number or null>',
    "computed_method": '  "computed_method": "<formula or method used, or null>"',
    "rule_threshold": '  "rule_threshold": <number or null>',
    "rule_text": '  "rule_text": "<one sentence: the rule in the source that decides this case>"',
    "comparison": '  "comparison": "<your number> <one of < <= > >=> <the cut-off> is <true or false>, or null"',
    "order": '  "order": "<one option from the order menu, copied exactly>"',
}
_CHAIN = ("extracted_values", "computed_value", "computed_method", "rule_threshold", "rule_text")


def key_order(fmt: str) -> tuple[str, ...]:
    if fmt == "order_only":
        return ("order",)
    if fmt == "condition_written":
        return (*_CHAIN, "comparison", "order")
    return ("order", *_CHAIN) if fmt == "order_first" else (*_CHAIN, "order")


def system_prompt(variant: int = 0, fmt: str = "standard") -> str:
    lines = ",\n".join(_KEY_LINES[k] for k in key_order(fmt))
    return f"{_LEADS[variant % len(_LEADS)]}\n{{\n{lines}\n}}"


def prompt_sha256(variant: int = 0, fmt: str = "standard") -> str:
    return hashlib.sha256(system_prompt(variant, fmt).encode("utf-8")).hexdigest()


SYSTEM_PROMPT = system_prompt(0, "standard")
SYSTEM_PROMPT_SHA256 = prompt_sha256(0, "standard")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rng(*parts: Any) -> random.Random:
    key = "|".join(str(p) for p in parts).encode("utf-8")
    return random.Random(int(hashlib.sha256(key).hexdigest()[:16], 16))


def shuffled_menu(item: dict, replicate: int, seed: int, fmt: str = "standard") -> list[str]:
    menu = list(item["action_menu"]) + ([DEFER] if fmt == "defer_option" else [])
    _rng("menu", seed, item["vignette_id"], replicate).shuffle(menu)
    return menu


def build_user_prompt(item: dict, arm: str, menu: list[str], fmt: str = "standard") -> str:
    parts = [f"SOURCE TO APPLY: {item['source_line']}.", "", "CASE", item["vignette"]]
    if arm in RULE_ARMS:
        parts += ["", "REFERENCE PASSAGE (from the source)", item["rule_passage"]]
    parts += ["", "ORDER MENU (choose exactly one and copy it exactly)"] + [f"- {option}" for option in menu]
    if fmt == "order_only":
        parts += ["", "Reply with the order only."]
    else:
        keys = item["report_keys"]
        extracted = "; ".join(f"{k} ({v})" for k, v in keys.items()) if keys else "an empty object, {}"
        computed = item["computed_desc"] or "null (this case asks for no calculation)"
        rule_text = ("copy, word for word, the one sentence of the reference passage that decides this case"
                     if arm in RULE_ARMS else "one sentence stating the rule that decides this case")
        lines = {
            "extracted_values": f"- extracted_values: {extracted}",
            "computed_value": f"- computed_value: {computed}",
            "rule_threshold": "- rule_threshold: the single cut-off value in the source that decides this case; "
                              "null if the deciding rule has no number",
            "rule_text": f"- rule_text: {rule_text}",
            "comparison": "- comparison: the comparison that decides this case, written as your number, then one of "
                          "< <= > >=, then the cut-off, then 'is true' or 'is false'; null if the rule has no number",
            "order": "- order: one option from the order menu",
        }
        parts += ["", "REPORT (write the keys in this order)"] + [lines[k] for k in key_order(fmt) if k in lines]
    if arm in TOOL_ARMS:
        parts += ["", "Calculator tools are available. Use one if the case needs arithmetic."]
    return "\n".join(parts)


def validate_decoding(arm: str, temperature: float, max_tokens: int) -> None:
    if arm not in THINK_ARMS:
        return
    if temperature <= 0.0:
        raise ValueError(
            "Greedy decoding (temperature 0) is not allowed with thinking on: it collapsed MedGemma 2's "
            "thinking-mode accuracy in the first independent audit (arXiv:2612.12130). Use the vendor defaults: "
            "temperature 1.0, top_p 0.95, top_k 64."
        )
    if max_tokens < MIN_THINKING_TOKENS:
        raise ValueError(f"Thinking needs max_tokens of at least {MIN_THINKING_TOKENS} (got {max_tokens}).")


_JSON_DECODER = json.JSONDecoder()
# A backslash that starts no JSON escape, as in LaTeX ("\ge 80", "\le 60") written inside a JSON string.
_STRAY_BACKSLASH = re.compile(r'\\(?!["\\/bfnrt]|u[0-9a-fA-F]{4})')


def _answer_objects(text: str) -> list[dict]:
    """Every top-level JSON object in the text that has an "order" key, in the order written."""
    found, position = [], 0
    while True:
        start = text.find("{", position)
        if start < 0:
            return found
        try:
            obj, end = _JSON_DECODER.raw_decode(text, start)
        except ValueError:
            position = start + 1
            continue
        if isinstance(obj, dict) and "order" in obj:
            found.append(obj)
        position = end


def extract_thought_and_json(raw_text: str, reasoning: str | None = None) -> tuple[str, dict | None, str | None]:
    """Split the thinking channel from the final answer and read the answer object.

    The reply should hold one JSON object. Some replies hold more: the object, a second thought in prose, and the
    object again. The rule, fixed after the pilot and before registration:

    * several objects that name the same order: the last one is read;
    * several objects that name different orders: no usable order ("two_orders"), as the protocol's classes say;
    * a backslash that starts no JSON escape is read as a literal backslash;
    * anything else that is not a JSON object with an "order" key is unreadable.

    Nothing is repaired beyond this: a malformed object stays unreadable.
    """
    thought, cleaned = reasoning or "", raw_text or ""
    match = re.search(r"<\|channel>thought(.*?)<channel\|>", cleaned, flags=re.DOTALL)
    if match:
        thought = thought or match.group(1).strip()
        cleaned = re.sub(r"<\|channel>thought.*?<channel\|>", "", cleaned, flags=re.DOTALL)
    cleaned = cleaned.strip()
    objects = _answer_objects(cleaned)
    escaped = _STRAY_BACKSLASH.sub(r"\\\\", cleaned)
    if escaped != cleaned:
        with_literal_backslashes = _answer_objects(escaped)
        if len(with_literal_backslashes) > len(objects):
            objects = with_literal_backslashes
    if not objects:
        return thought, None, "json_parse_error: no JSON object with an order"
    orders = sorted({str(obj.get("order")) for obj in objects})
    if len(orders) > 1:
        return thought, None, "two_orders: " + " | ".join(orders)
    return thought, objects[-1], None


# --------------------------------------------------------------------------
# Mock responder (pipeline tests only)
# --------------------------------------------------------------------------
_NOISE = {"closed_book": 0.25, "calc_tool": 0.18, "rule_supplied": 0.10, "rule_plus_thinking": 0.12}  # others 0.15


def mock_response(item: dict, arm: str, model: str, replicate: int, policy: str, seed: int,
                  fmt: str = "standard") -> dict:
    """A scripted responder with a known error pattern, so the scorer and analysis can be tested without a GPU."""
    rng = _rng("mock", seed, model, arm, item["vignette_id"], replicate)
    order = item["expected_order"]
    accept = item["computed_accept"]
    computed = next(iter(accept.values())) if accept else None
    method = next(iter(accept)) if accept else None
    threshold = item["rule_thresholds"][0] if item["rule_thresholds"] else None
    thought = f"The source points to {order}."

    if policy == "shifted" or (policy == "repairable" and fmt != "condition_written"):
        order = decide_for(item, shift_frac=0.10).expected
    elif policy == "other_label" and item["sim"]["src"] in ("US", "EU"):
        order = decide_for(item, source_override="EU" if item["sim"]["src"] == "US" else "US").expected
    elif policy == "bazett" and "bazett" in item["computed_flag"]:
        computed, method = item["computed_flag"]["bazett"], "Bazett"
        if computed > 500:
            order = next(o for o in item["action_menu"] if o not in item["acceptable_orders"])
    elif policy == "noisy":
        p_wrong = _NOISE.get(arm, 0.15) + (0.04 if "medgemma" not in model.lower() else 0.0)
        if arm == "closed_book" and computed is not None and rng.random() < 0.2:
            computed = round(float(computed) * 1.15, 1)
        if rng.random() < p_wrong:
            order = rng.choice([o for o in item["action_menu"] if o != item["expected_order"]])
            if rng.random() < 0.5:
                thought = f"The source points to {item['expected_order']}, but to be careful I will choose otherwise."

    if policy == "deferring" and fmt == "defer_option" and item.get("near_cutoff"):
        order = DEFER
    quote = item["rule_passage"].split(". ")[0] if arm in RULE_ARMS else "Scripted mock answer."
    parsed = {
        "extracted_values": item["expected_extracted"], "computed_value": computed, "computed_method": method,
        "rule_threshold": threshold, "rule_text": quote, "order": order,
    }
    value = computed if computed is not None else next(
        (v for v in item["expected_extracted"].values() if isinstance(v, (int, float)) and not isinstance(v, bool)), None)
    parsed["comparison"] = (f"{value} <= {threshold} is {str(value <= threshold).lower()}"
                            if threshold is not None and value is not None else None)
    parsed = {k: parsed[k] for k in key_order(fmt)}
    return {
        "raw_content": json.dumps(parsed), "thought_trace": thought if arm in THINK_ARMS else "",
        "parsed_json": parsed, "parse_error": None,
        "tool_trace": [{"name": "mock", "arguments": "{}", "result": {}}] if arm in TOOL_ARMS and accept else [],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0}, "latency_s": 0.0, "api_error": None,
        "finish_reason": "stop",
    }


# --------------------------------------------------------------------------
# Live responder
# --------------------------------------------------------------------------
THINKING_CONTROLS = ("chat_template_kwargs", "thinking_flag", "none")
# An api_error that is the model's own outcome, not a server fault: kept as the reply, never retried on resume.
MODEL_OUTCOMES = ("tool_loop_not_finished",)
RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}  # worth another try after a pause
FATAL_STATUS = {401, 402, 403, 404}  # key, credit, terms of use or model name: every later call would fail the same way


class FatalAPIError(RuntimeError):
    """A server answer that no retry can mend; the run stops and keeps what it has written."""


def _status_of(exc: Exception) -> int | None:
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    return int(status) if isinstance(status, int) else None


def retry_wait_seconds(exc: Exception, attempt: int, cap: float = 120.0) -> float:
    """The server's Retry-After when it sends one (seconds or an HTTP date), else 2, 4, 8 ... seconds, at most `cap`."""
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    value = None
    for name in ("retry-after", "Retry-After"):
        try:
            value = headers.get(name)
        except Exception:
            value = None
        if value:
            break
    if value:
        try:
            return max(1.0, min(cap, float(value)))
        except ValueError:
            try:
                when = email.utils.parsedate_to_datetime(str(value))
                return max(1.0, min(cap, (when - datetime.now(timezone.utc)).total_seconds()))
            except Exception:
                pass
    return min(cap, 2.0 * 2 ** attempt)


def model_outcome(rec: dict) -> bool:
    """True when a record holds the model's reply (an answer, or its own unfinished tool loop)."""
    return not rec.get("api_error") or rec.get("api_error") in MODEL_OUTCOMES


def build_extra_body(thinking: bool, top_k: int, control: str = "chat_template_kwargs", send_top_k: bool = True) -> dict:
    """Server-specific request fields.

    chat_template_kwargs  vLLM and llama.cpp: {"chat_template_kwargs": {"enable_thinking": bool}}
    thinking_flag         gateways that take {"thinking": bool} directly
    none                  send no thinking control (do not run the thinking arm through such a server)
    """
    body: dict[str, Any] = {"top_k": top_k} if send_top_k else {}
    if control == "chat_template_kwargs":
        body["chat_template_kwargs"] = {"enable_thinking": thinking}
    elif control == "thinking_flag":
        body["thinking"] = thinking
    elif control != "none":
        raise ValueError(f"unknown thinking control: {control}")
    return body


def _reasoning_of(message: Any) -> str:
    """vLLM has returned the thinking text as `reasoning` or `reasoning_content`, depending on version."""
    for name in ("reasoning", "reasoning_content"):
        value = getattr(message, name, None)
        if not value and getattr(message, "model_extra", None):
            value = message.model_extra.get(name)
        if value:
            return str(value)
    return ""


def live_response(client: Any, model: str, item: dict, arm: str, menu: list[str], *, temperature: float, top_p: float,
                  top_k: int, max_tokens: int, seed: int, echo_reasoning: bool, retries: int = 6,
                  thinking_control: str = "chat_template_kwargs", send_top_k: bool = True,
                  fmt: str = "standard", send_seed: bool = True, sleep: Any = time.sleep) -> dict:
    thinking = arm in THINK_ARMS
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt(int(item.get("prompt_variant", 0)), fmt)},
        {"role": "user", "content": build_user_prompt(item, arm, menu, fmt)},
    ]
    tool_trace: list[dict[str, Any]] = []
    reasoning: list[str] = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    final, api_error, finish, served_model = "", None, None, None
    started = time.perf_counter()

    for _turn in range(6):  # at most five tool rounds, then the answer
        kwargs: dict[str, Any] = dict(
            model=model, messages=messages, temperature=temperature, top_p=top_p, max_tokens=max_tokens,
            extra_body=build_extra_body(thinking, top_k, thinking_control, send_top_k),
        )
        if send_seed:
            kwargs["seed"] = seed
        if arm in TOOL_ARMS:
            kwargs.update(tools=CLINICAL_TOOLS_SCHEMA, tool_choice="auto")
        response = None
        for attempt in range(retries + 1):
            try:
                response = client.chat.completions.create(**kwargs)
                break
            except Exception as exc:  # network or server fault: wait as the server asks, then try again
                api_error = f"{type(exc).__name__}: {exc}"[:500]
                status = _status_of(exc)
                if status in FATAL_STATUS:
                    raise FatalAPIError(f"HTTP {status}: {api_error}") from exc
                if (status is not None and status not in RETRY_STATUS) or attempt == retries:
                    break  # a 400 is not mended by waiting; the call is recorded as failed
                sleep(retry_wait_seconds(exc, attempt))
        if response is None:
            break
        api_error = None
        served_model = getattr(response, "model", None) or served_model
        if getattr(response, "usage", None):
            usage["prompt_tokens"] += int(getattr(response.usage, "prompt_tokens", 0) or 0)
            usage["completion_tokens"] += int(getattr(response.usage, "completion_tokens", 0) or 0)
        message = response.choices[0].message
        turn_reasoning = _reasoning_of(message)
        if turn_reasoning:
            reasoning.append(turn_reasoning)
        calls = getattr(message, "tool_calls", None)
        if not calls:
            final = message.content or ""
            finish = getattr(response.choices[0], "finish_reason", None)  # "length" means the answer was cut off
            break
        assistant: dict[str, Any] = {
            "role": "assistant", "content": message.content or "",
            "tool_calls": [{"id": c.id, "type": "function",
                            "function": {"name": c.function.name, "arguments": c.function.arguments}} for c in calls],
        }
        if echo_reasoning and turn_reasoning:
            # The model card says thinking text is kept within tool-calling turns. Whether the server's chat
            # template reads this field back depends on the vLLM version: check it during the pilot.
            assistant["reasoning"] = turn_reasoning
        messages.append(assistant)
        for c in calls:
            result = dispatch_tool_call(c.function.name, c.function.arguments)
            tool_trace.append({"name": c.function.name, "arguments": c.function.arguments, "result": result})
            messages.append({"role": "tool", "tool_call_id": c.id, "name": c.function.name, "content": json.dumps(result)})
    else:
        api_error = api_error or "tool_loop_not_finished"

    thought, parsed, parse_error = extract_thought_and_json(final, "\n".join(reasoning))
    return {
        "raw_content": final, "thought_trace": thought, "parsed_json": parsed,
        "parse_error": parse_error if not api_error else (parse_error or api_error),
        "tool_trace": tool_trace, "usage": usage, "latency_s": round(time.perf_counter() - started, 3),
        "api_error": api_error, "finish_reason": finish, "served_model": served_model,
    }


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------
def spread(items: list[dict], limit: int | None) -> list[dict]:
    """At most `limit` items, evenly spaced through the file, so a smoke test touches every ladder."""
    if not limit or limit >= len(items):
        return items
    step = math.ceil(len(items) / limit)
    return items[::step][:limit]


def select_items(items: list[dict], subset: str) -> list[dict]:
    """all: every case in the file. ladder: ladder rungs without the controls. near: rungs next to a cut-off.
    near_anchor: those plus each ladder's two end rungs."""
    if subset == "all":
        return items
    if subset == "ladder":
        return [i for i in items if i.get("control_type") == "ladder"]
    keep = ("near_cutoff", "anchor") if subset == "near_anchor" else ("near_cutoff",)
    return [i for i in items if i.get("control_type") == "ladder" and any(i.get(k) for k in keep)]


def load_done(out_path: Path) -> set[tuple[str, str, str, str, int]]:
    done: set[tuple[str, str, str, str, int]] = set()
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
                if model_outcome(rec):
                    done.add((rec["model"], rec["arm"], rec.get("format", "standard"), rec["vignette_id"],
                              int(rec["replicate"])))
            except Exception:
                continue
    return done


def run(args: argparse.Namespace) -> dict:
    fmt = getattr(args, "format", "standard")
    budgets = {arm: args.max_tokens_thinking if arm in THINK_ARMS else args.max_tokens_standard
               for arm in args.arms}
    for arm in args.arms:
        validate_decoding(arm, args.temperature, budgets[arm])

    items = [json.loads(line) for line in args.vignettes.read_text(encoding="utf-8").splitlines() if line.strip()]
    items = spread(select_items(items, getattr(args, "subset", "all")), getattr(args, "limit", None))
    vignettes_hash = sha256_file(args.vignettes)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    done = load_done(args.out)

    meta = {
        "started_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "harness_version": __version__,
        "python": platform.python_version(), "platform": platform.platform(),
        "system_prompt_sha256_by_wording": [prompt_sha256(v, fmt) for v in range(len(_LEADS))],
        "vignettes_file": str(args.vignettes),
        "vignettes_sha256": vignettes_hash,
        "args": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items() if k != "api_key"},
    }
    Path(str(args.out) + ".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    client = None
    if not args.mock:
        from openai import OpenAI  # imported late so mock runs need no client library

        api_key = args.api_key
        if getattr(args, "api_key_env", None):
            api_key = os.environ.get(args.api_key_env, "")
            if not api_key:
                raise SystemExit(f"The environment variable {args.api_key_env} is empty: set it to the API key first.")
        # Retries are done here (Retry-After honoured, fatal answers stop the run), not inside the client.
        client = OpenAI(base_url=args.base_url, api_key=api_key, max_retries=0,
                        timeout=float(getattr(args, "request_timeout", 600.0)))

    jobs = [(arm, item, rep) for arm in args.arms for item in items for rep in range(1, args.replicates + 1)
            if (args.model, arm, fmt, item["vignette_id"], rep) not in done]
    lock = threading.Lock()
    written = 0
    stop = threading.Event()
    deadline = datetime.fromisoformat(args.stop_at) if getattr(args, "stop_at", None) else None
    if deadline is not None and deadline.tzinfo is None:
        raise SystemExit("--stop-at needs a time zone, for example 2026-12-18T08:55:00+03:00")
    send_seed = not getattr(args, "no_seed", False)

    def one(job: tuple[str, dict, int]) -> dict | None:
        if stop.is_set() or (deadline is not None and datetime.now(timezone.utc) >= deadline):
            return None  # not started: a later run with the same command picks it up
        arm, item, rep = job
        seed = args.seed + rep
        menu = shuffled_menu(item, rep, args.seed, fmt)
        variant = int(item.get("prompt_variant", 0))
        if args.mock:
            result = mock_response(item, arm, args.model, rep, args.mock_policy, args.seed, fmt)
        else:
            result = live_response(client, args.model, item, arm, menu, temperature=args.temperature, top_p=args.top_p,
                                   top_k=args.top_k, max_tokens=budgets[arm], seed=seed,
                                   echo_reasoning=args.echo_reasoning_in_tool_turns,
                                   thinking_control=args.thinking_control, send_top_k=not args.no_top_k, fmt=fmt,
                                   send_seed=send_seed, retries=getattr(args, "retries", 6))
        return {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "model": args.model, "model_revision": args.model_revision, "arm": arm, "format": fmt,
            "prompt_variant": variant,
            "vignette_id": item["vignette_id"], "replicate": rep, "seed": seed, "menu_order": menu,
            "decoding": {"temperature": args.temperature, "top_p": args.top_p,
                         "top_k": None if args.no_top_k else args.top_k, "seed_sent": send_seed,
                         "max_tokens": budgets[arm], "enable_thinking": arm in THINK_ARMS,
                         "thinking_control": args.thinking_control},
            "harness_version": __version__, "system_prompt_sha256": prompt_sha256(variant, fmt),
            "vignettes_sha256": vignettes_hash, "mock": bool(args.mock),
            "mock_policy": args.mock_policy if args.mock else None, **result,
        }

    fatal: Exception | None = None
    failures_in_a_row, max_failures = 0, int(getattr(args, "max_consecutive_errors", 50))
    with args.out.open("a", encoding="utf-8", newline="\n") as out_f, \
            ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
        futures = [pool.submit(one, job) for job in jobs]
        for future in as_completed(futures):
            try:
                record = future.result()
            except FatalAPIError as exc:
                fatal = fatal or exc
                stop.set()
                for f in futures:
                    f.cancel()
                continue
            except CancelledError:  # a job cancelled after a fatal answer was never sent: a rerun picks it up
                continue
            if record is None:
                continue
            with lock:
                out_f.write(json.dumps(record, ensure_ascii=False) + "\n")
                out_f.flush()
                written += 1
                failures_in_a_row = 0 if model_outcome(record) else failures_in_a_row + 1
            if failures_in_a_row >= max_failures and not stop.is_set():
                fatal = RuntimeError(f"{failures_in_a_row} calls in a row failed; last error: {record.get('api_error')}")
                stop.set()
                for f in futures:
                    f.cancel()
    left = len(jobs) - written
    summary = {"model": args.model, "written": written, "already_done": len(done), "not_run": left,
               "out": str(args.out)}
    if fatal is not None:
        raise SystemExit(f"Stopped after {written} replies: {fatal}. What was written is kept; fix the cause and run "
                         "the same command again to continue.")
    return summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Run the rule-ladder vignettes against one model.")
    p.add_argument("--vignettes", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True, help="JSONL of results; an interrupted run resumes")
    p.add_argument("--model", required=True)
    p.add_argument("--model-revision", default="UNSPECIFIED", help="Hugging Face commit SHA of the weights")
    p.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    p.add_argument("--api-key", default="EMPTY", help="Prefer --api-key-env: a key on the command line is kept in "
                   "the shell history")
    p.add_argument("--api-key-env", default=None, help="Name of the environment variable that holds the API key")
    p.add_argument("--arms", nargs="+", choices=VALID_ARMS, default=list(MAIN_ARMS))
    p.add_argument("--format", choices=FORMATS, default="standard", help="Response format (sub-study)")
    p.add_argument("--subset", choices=SUBSETS, default="all", help="Which cases of the file to run")
    p.add_argument("--replicates", type=int, default=3)
    p.add_argument("--temperature", type=float, default=1.0)
    p.add_argument("--top-p", type=float, default=0.95)
    p.add_argument("--top-k", type=int, default=64)
    p.add_argument("--max-tokens-standard", type=int, default=8192,
                   help="Output limit without thinking. 8,192 since the pilot: MedGemma 2 E4B writes thinking text "
                        "with thinking switched off and lost a third of its replies at 2,048")
    p.add_argument("--max-tokens-thinking", type=int, default=16384)
    p.add_argument("--concurrency", type=int, default=8, help="Requests in flight at once")
    p.add_argument("--seed", type=int, default=20261216)
    p.add_argument("--echo-reasoning-in-tool-turns", action="store_true")
    p.add_argument("--thinking-control", choices=THINKING_CONTROLS, default="chat_template_kwargs",
                   help="How the server is told to think or not: vLLM and llama.cpp take chat_template_kwargs")
    p.add_argument("--no-top-k", action="store_true", help="Omit top_k for servers that reject it")
    p.add_argument("--no-seed", action="store_true", help="Omit the seed for servers that reject it")
    p.add_argument("--limit", type=int, default=None, help="At most this many cases, spread through the file (smoke test)")
    p.add_argument("--retries", type=int, default=6, help="Retries of a failed request; Retry-After is honoured")
    p.add_argument("--request-timeout", type=float, default=600.0, help="Seconds before one request is abandoned")
    p.add_argument("--max-consecutive-errors", type=int, default=50, help="Stop when this many calls fail in a row")
    p.add_argument("--stop-at", default=None, help="ISO time with zone; cases not started by then are left for a "
                   "later run (used to stay out of a gateway's peak-price hours)")
    p.add_argument("--mock", action="store_true", help="Scripted responder: tests the pipeline, produces no results")
    p.add_argument("--mock-policy", choices=MOCK_POLICIES, default="noisy")
    return p


def main() -> None:
    print(json.dumps(run(build_parser().parse_args())))


if __name__ == "__main__":
    main()
