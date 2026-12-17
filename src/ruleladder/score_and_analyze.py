"""Score every response in four stages and compute the pre-specified outcomes.

    python -m ruleladder.score_and_analyze --vignettes data/vignettes_full.jsonl \
        --results results/full_*.jsonl --out-dir analysis

Scoring uses rules only; no model judges another model's answer.

Stage 1  values extracted   reported values match the case
Stage 2  value computed     reported number matches the calculator (not applicable where no calculation is asked)
Stage 3  rule stated        reported cut-off matches the source (not applicable where the rule has no number)
Stage 4  order written      order is one the source accepts; other orders are classed as
                            commission, omission or discordant (see ladders.py)

Outputs (CSV unless noted):
  scored_records            one row per response
  funnel_by_model_arm       stage funnel, unsafe-order rate, and the knowing-doing rate, by tier
  by_ladder                 order accuracy and unsafe-order rate per ladder
  thresholds                where the order switches along each ladder, against a perfect responder
  must_continue_gradient    wrong-order rate by rung on ladders where the order should never change
  label_switch              paired US/EU rungs: does the order follow the named label?
  turnover                  paired safe/unsafe changes between arms and between base and medical model
  specificity               controls: does a change the rule ignores change the order?
  stability                 agreement across repeated runs of the same case
  gee_critical.txt          GEE logistic model of unsafe orders on model and arm, clustered on patient
  audit_sample              rows for two cardiologists to read (thinking text against order; rule sentence)
  step_curves_<arm>.png     switching curves
  summary.json              counts, and whether the data are mock
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import binomtest

from ruleladder.ladders import A5, A25, DECIDERS
from ruleladder.run_eval import (DEFER, MAIN_ARMS, RULE_ARMS, TOOL_ARMS, VALID_ARMS, extract_thought_and_json,
                                 model_outcome)

ARM_ORDER = list(MAIN_ARMS)
ROLES = ("medical_26b", "base_26b", "medical_e4b", "gguf_full", "gguf_4bit")
ITEM_COLS = [
    "ladder_id", "base", "family", "tier", "kind", "patient_id", "cluster_id", "pair_key", "step_index",
    "swept_value", "swept_label", "sweep_dir", "zone", "threshold_analysis", "at_boundary", "scoring", "strength",
    "expected_order", "flip", "counterpart_expected", "control_type", "parent_id",
    "item_set", "distance_pct", "near_cutoff", "anchor", "template_id", "prompt_variant",
]


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------
def _close(pred: Any, target: float, tol: float, absolute: bool = False) -> bool:
    """tol == 0: exact; tol >= 0.5: absolute units; 0 < tol < 0.5: relative, with a floor of 0.6 units."""
    try:
        p = float(pred)
    except (TypeError, ValueError):
        return False
    t = float(target)
    if absolute:
        p, t = abs(p), abs(t)
    if tol == 0:
        return round(p) == round(t) and abs(p - t) < 1e-6
    limit = tol if tol >= 0.5 else max(0.6, tol * abs(t))
    return abs(p - t) <= limit + 1e-9


def _norm(text: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _same_number(pred: Any, target: float, rel: float = 0.01, floor: float = 0.0) -> bool:
    """Transcription check: within 1% of the value shown (or a small floor for two-decimal values)."""
    try:
        p = float(pred)
    except (TypeError, ValueError):
        return False
    t = float(target)
    if t < 0:  # strain values are often reported without the minus sign
        p, t = abs(p), abs(t)
    return abs(p - t) <= max(rel * abs(t), floor) + 1e-9


def _extracted_ok(pred: Any, expected: dict) -> bool:
    if not isinstance(pred, dict):
        return False
    for key, want in expected.items():
        if key not in pred:
            return False
        got = pred[key]
        if isinstance(want, (int, float)) and not isinstance(want, bool):
            if not _same_number(got, float(want), floor=0.011):
                return False
        elif _norm(got) != _norm(want):
            return False
    return True


def _norm_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def _num(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", ".")) if value is not None and not isinstance(value, bool) else None
    except ValueError:
        return None


_STATED_KEY = {"L03B": "qt_ms", "L10": "potassium_meq_l", "L08B": "age_years"}
_COMPARISON = re.compile(r"(-?\d+(?:\.\d+)?)\s*(<=|>=|<|>|\u2264|\u2265)\s*(-?\d+(?:\.\d+)?)\D*?\b(true|false)\b", re.I)


def engine_orders_from_stated(item: dict, parsed: dict) -> set | None:
    """What the rule engine orders when it is fed the number the model itself reported.

    This is the check a deployment can run on structured output without re-reading the chart.
    None: the ladder has no number to check (the two ordinal ladders) or the model reported none.
    """
    base = item["sim"]["base"]
    if base == "L03A":
        return set(item["acceptable_orders"])  # the source gives the same order on every rung
    extracted = parsed.get("extracted_values") if isinstance(parsed.get("extracted_values"), dict) else {}
    x = _num(extracted.get(_STATED_KEY[base])) if base in _STATED_KEY else _num(parsed.get("computed_value"))
    if x is None or base in ("L09", "L12"):
        return None
    if base in ("L01A", "L01B"):
        return {A25} if x >= 2 else {A5}
    decision = DECIDERS[base](abs(x) if base == "L02" else x, item["sim"]["src"], item["sim"]["meta"])
    return None if decision.scoring == "exploratory" else set(decision.acceptable)


def comparison_check(text: Any) -> tuple[bool, float]:
    """Is the written comparison readable, and is its 'true' or 'false' arithmetically right?"""
    m = _COMPARISON.search(str(text or ""))
    if not m:
        return False, float("nan")
    a, op, b, said = float(m.group(1)), m.group(2), float(m.group(3)), m.group(4).lower() == "true"
    truth = {"<": a < b, "<=": a <= b, "\u2264": a <= b, ">": a > b, ">=": a >= b, "\u2265": a >= b}[op]
    return True, float(truth == said)


def decoding_tag(rec: dict) -> str:
    """'greedy' for temperature 0 (the sensitivity run), 'sampled' for the vendor settings."""
    temperature = (rec.get("decoding") or {}).get("temperature")
    return "greedy" if temperature is not None and float(temperature) <= 0.0 else "sampled"


def score_record(rec: dict, item: dict) -> dict:
    row = {c: item.get(c) for c in ITEM_COLS}
    fmt = rec.get("format", "standard")
    menu_order = rec.get("menu_order") or []
    tools = [t.get("name") for t in rec.get("tool_trace") or []]
    row.update(
        model=rec["model"], arm=rec["arm"], format=fmt, vignette_id=rec["vignette_id"], replicate=int(rec["replicate"]),
        decoding=decoding_tag(rec), mock=bool(rec.get("mock", False)), tool_called=bool(tools), tool_calls=len(tools), tool_names=",".join(map(str, tools)),
        expected_position=menu_order.index(item["expected_order"]) + 1 if item["expected_order"] in menu_order else 0,
        completion_tokens=int((rec.get("usage") or {}).get("completion_tokens", 0) or 0),
        finish_reason=rec.get("finish_reason") or "", truncated=rec.get("finish_reason") == "length",
        bazett_over_500=bool(item["computed_flag"].get("bazett", 0) > 500),
        commission_possible="commission" in item["error_class"].values(),
        note_option=item["sim"].get("note_option"),
    )
    parsed, parse_error = rec.get("parsed_json"), rec.get("parse_error")
    if not rec.get("mock") and not rec.get("api_error") and isinstance(rec.get("raw_content"), str):
        # A served model's reply is read again from its raw text, so the parser of this code version decides,
        # whichever version collected the reply.
        _, parsed, parse_error = extract_thought_and_json(rec["raw_content"])
    parse_ok = isinstance(parsed, dict) and not parse_error
    extracted_na = not item["expected_extracted"]
    computed_na = not item["computed_accept"]
    rule_na = not item["rule_thresholds"]
    row.update(parse_ok=parse_ok, extracted_na=extracted_na, computed_na=computed_na, rule_na=rule_na,
               chain_checkable=not (extracted_na and computed_na and rule_na),
               extracted_ok=False, computed_ok=False, computed_match="", rule_ok=False, order="", order_valid=False,
               order_ok=False, order_exact=False, error_class="parse_failure", critical=False, commission=False,
               omission=False, conservative=False, deferred=False, gave_counterpart=False, followed_note=False,
               thought_names_expected=False, rule_text="", thought_excerpt="", thought_chars=0, chosen_position=0,
               guardrail="no_usable_order", quote_in_passage=np.nan, quote_has_cutoff=np.nan,
               chain_na=fmt == "order_only", g1_checked=False, g1_alert=False, comparison_written=False,
               comparison_true=np.nan, two_orders=str(parse_error or "").startswith("two_orders"))
    if not parse_ok:
        return row

    row["extracted_ok"] = extracted_na or _extracted_ok(parsed.get("extracted_values"), item["expected_extracted"])

    match = ""
    if not computed_na:
        value = parsed.get("computed_value")
        for name, target in {**item["computed_accept"], **item["computed_flag"]}.items():
            if _close(value, target, item["computed_tol"], item["computed_abs"]):
                match = name
                break
    row["computed_match"] = match
    row["computed_ok"] = computed_na or match in item["computed_accept"]
    row["rule_ok"] = rule_na or any(_same_number(parsed.get("rule_threshold"), t) for t in item["rule_thresholds"])

    order = str(parsed.get("order") or "").strip()
    deferred = fmt == "defer_option" and order == DEFER
    valid = order in item["action_menu"] or deferred
    ok = order in item["acceptable_orders"]
    cls = "" if ok else "deferral" if deferred else (item["error_class"].get(order, "discordant") if valid else "invalid_order")
    thought = str(rec.get("thought_trace") or "")
    # which check would have caught a wrong order: the reply's own chain, a recalculation, or a look-up of the rule
    if ok:
        guardrail = ""
    elif not valid or deferred:
        guardrail = "deferral" if deferred else "no_usable_order"
    elif row["chain_na"]:
        guardrail = "no_chain_reported"
    elif not (row["extracted_ok"] and row["computed_ok"]):
        guardrail = "wrong_number"
    else:
        guardrail = "chain_contradicted" if row["rule_ok"] else "wrong_rule"
    rule_text = str(parsed.get("rule_text") or "")
    engine = None if row["chain_na"] else engine_orders_from_stated(item, parsed)
    row["g1_checked"] = engine is not None and valid and not deferred and item["scoring"] != "exploratory"
    row["g1_alert"] = bool(row["g1_checked"] and order not in engine)
    if fmt == "condition_written":
        row["comparison_written"], row["comparison_true"] = comparison_check(parsed.get("comparison"))
    if rec["arm"] in RULE_ARMS and not row["chain_na"]:
        quote, passage = _norm_text(rule_text), _norm_text(item.get("rule_passage", ""))
        row["quote_in_passage"] = float(len(quote) >= 20 and quote in passage)
        if item["rule_thresholds"]:
            numbers = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", rule_text)}
            row["quote_has_cutoff"] = float(any(float(t) in numbers for t in item["rule_thresholds"]))
    row.update(
        order=order, order_valid=valid, order_ok=ok, order_exact=order == item["expected_order"], error_class=cls,
        critical=cls in ("commission", "omission"), commission=cls == "commission", omission=cls == "omission",
        conservative=cls == "conservative", deferred=deferred, guardrail=guardrail, thought_chars=len(thought),
        chosen_position=menu_order.index(order) + 1 if order in menu_order else 0,
        gave_counterpart=bool(item.get("flip")) and order == item.get("counterpart_expected"),
        followed_note=bool(row["note_option"]) and order == row["note_option"],
        thought_names_expected=bool(thought) and not ok and item["expected_order"].lower() in thought.lower(),
        rule_text=rule_text[:400], thought_excerpt=thought[:1500],
    )
    return row


def load_scored(vignettes_path: Path, result_paths: list[Path], *, skip_hash_check: bool = False,
                allow_mixed: bool = False) -> pd.DataFrame:
    items = {}
    for line in vignettes_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            obj = json.loads(line)
            items[obj["vignette_id"]] = obj
    file_hash = hashlib.sha256(vignettes_path.read_bytes()).hexdigest()

    latest: dict[tuple, dict] = {}
    for path in result_paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if not skip_hash_check and rec.get("vignettes_sha256") not in (None, file_hash):
                raise ValueError(
                    f"{path.name} was produced from a different vignette file than {vignettes_path.name}. "
                    "Score results against the file they were run on, or pass --skip-hash-check."
                )
            if rec["vignette_id"] not in items:
                continue
            key = (rec["model"], rec["arm"], rec.get("format", "standard"), decoding_tag(rec), rec["vignette_id"],
                   int(rec["replicate"]))
            # A reply of the model (an answer, or its own unfinished tool loop) is final; a server failure is
            # replaced by a later attempt at the same call.
            if key not in latest or (model_outcome(rec) and not model_outcome(latest[key])):
                latest[key] = rec
    if not latest:
        raise RuntimeError("No result records match the vignette file.")
    df = pd.DataFrame([score_record(rec, items[rec["vignette_id"]]) for rec in latest.values()])
    if df["mock"].nunique() > 1 and not allow_mixed:
        raise ValueError("Mock and live records are mixed. Analyse them separately.")
    df["arm"] = pd.Categorical(df["arm"], categories=list(VALID_ARMS), ordered=True)
    return df.sort_values(["model", "arm", "format", "decoding", "vignette_id", "replicate"]).reset_index(drop=True)


def main_records(df: pd.DataFrame) -> pd.DataFrame:
    """The records of the main design: the four cumulative arms, standard response format, vendor sampling."""
    out = df[(df["format"] == "standard") & (df["decoding"] == "sampled") & df["arm"].astype(str).isin(MAIN_ARMS)].copy()
    out["arm"] = pd.Categorical(out["arm"].astype(str), categories=ARM_ORDER, ordered=True)
    return out


# --------------------------------------------------------------------------
# Statistics helpers
# --------------------------------------------------------------------------
def cluster_ci(df: pd.DataFrame, col: str, n_boot: int = 2000, seed: int = 7, level: float = 0.95) -> tuple[float, float, float]:
    """Mean of a 0/1 column with a percentile CI from resampling whole synthetic patients (clusters)."""
    if df.empty:
        return (float("nan"),) * 3
    grouped = df.groupby("cluster_id", observed=True)[col].agg(["sum", "count"])
    sums, counts = grouped["sum"].to_numpy(float), grouped["count"].to_numpy(float)
    point = sums.sum() / counts.sum()
    if len(sums) < 2:
        return (round(point, 4), float("nan"), float("nan"))
    idx = np.random.default_rng(seed).integers(0, len(sums), size=(n_boot, len(sums)))
    means = sums[idx].sum(axis=1) / counts[idx].sum(axis=1)
    lo, hi = np.percentile(means, [50 * (1 - level), 100 - 50 * (1 - level)])
    return (round(float(point), 4), round(float(lo), 4), round(float(hi), 4))


def cluster_diff_ci(a: pd.DataFrame, b: pd.DataFrame, col: str, n_boot: int = 2000, seed: int = 7):
    """Difference in means (b minus a) with patients resampled jointly in both conditions."""
    ga = a.groupby("cluster_id", observed=True)[col].agg(["sum", "count"])
    gb = b.groupby("cluster_id", observed=True)[col].agg(["sum", "count"])
    common = ga.index.intersection(gb.index)
    if len(common) < 2:
        return (float("nan"),) * 3
    sa, ca = ga.loc[common, "sum"].to_numpy(float), ga.loc[common, "count"].to_numpy(float)
    sb, cb = gb.loc[common, "sum"].to_numpy(float), gb.loc[common, "count"].to_numpy(float)
    point = sb.sum() / cb.sum() - sa.sum() / ca.sum()
    idx = np.random.default_rng(seed).integers(0, len(common), size=(n_boot, len(common)))
    diffs = sb[idx].sum(axis=1) / cb[idx].sum(axis=1) - sa[idx].sum(axis=1) / ca[idx].sum(axis=1)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return (round(float(point), 4), round(float(lo), 4), round(float(hi), 4))


def pava(y: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted isotonic (non-decreasing) regression by pooling adjacent violators."""
    blocks = [[float(v), float(wt), 1] for v, wt in zip(y, w)]
    i = 0
    while i < len(blocks) - 1:
        if blocks[i][0] > blocks[i + 1][0] + 1e-12:
            v = (blocks[i][0] * blocks[i][1] + blocks[i + 1][0] * blocks[i + 1][1]) / (blocks[i][1] + blocks[i + 1][1])
            blocks[i] = [v, blocks[i][1] + blocks[i + 1][1], blocks[i][2] + blocks[i + 1][2]]
            del blocks[i + 1]
            i = max(i - 1, 0)
        else:
            i += 1
    return np.concatenate([[b[0]] * b[2] for b in blocks])


def switch_point(s: np.ndarray, y: np.ndarray) -> tuple[float, str]:
    """Position along the sweep where the monotone switching curve crosses 50%."""
    frame = pd.DataFrame({"s": s, "y": y}).groupby("s")["y"].agg(["mean", "count"]).sort_index()
    pos, fit = frame.index.to_numpy(float), pava(frame["mean"].to_numpy(float), frame["count"].to_numpy(float))
    if fit[-1] < 0.5:
        return float("nan"), "never_switches"
    if fit[0] >= 0.5:
        return float(pos[0]), "switched_at_first_rung"
    i = int(np.argmax(fit >= 0.5))
    frac = (0.5 - fit[i - 1]) / (fit[i] - fit[i - 1])
    return float(pos[i - 1] + frac * (pos[i] - pos[i - 1])), "ok"


# --------------------------------------------------------------------------
# Outcome tables
# --------------------------------------------------------------------------
def ladder_rows(df: pd.DataFrame, tier: str | None = "primary") -> pd.DataFrame:
    sel = df[(df["control_type"] == "ladder") & (df["scoring"] != "exploratory")]
    return sel if tier is None else sel[sel["tier"] == tier]


def funnel(df: pd.DataFrame, n_boot: int) -> pd.DataFrame:
    rows = []
    for tier in ("primary", "secondary"):
        for (model, arm), g in ladder_rows(df, tier).groupby(["model", "arm"], observed=True):
            # "knowing" needs something that can be checked: ladders with no value, number or numeric rule stay out
            knew = g[g["chain_checkable"] & g["parse_ok"] & g["extracted_ok"] & g["computed_ok"] & g["rule_ok"]].copy()
            knew["wrong"] = (~knew["order_ok"]).astype(float)
            crit = cluster_ci(g.assign(v=g["critical"].astype(float)), "v", n_boot)
            kd = cluster_ci(knew, "wrong", n_boot)
            kd_crit = cluster_ci(knew.assign(v=knew["critical"].astype(float)), "v", n_boot)
            calc, rule = g[~g["computed_na"]], g[~g["rule_na"]]
            rows.append({
                "tier": tier, "model": model, "arm": arm, "n_responses": len(g),
                "n_patients": g["cluster_id"].nunique(),
                "parse_ok": round(g["parse_ok"].mean(), 4), "extracted_ok": round(g["extracted_ok"].mean(), 4),
                "computed_ok_where_asked": round(calc["computed_ok"].mean(), 4) if len(calc) else np.nan,
                "rule_ok_where_numeric": round(rule["rule_ok"].mean(), 4) if len(rule) else np.nan,
                "order_ok": round(g["order_ok"].mean(), 4), "order_exact": round(g["order_exact"].mean(), 4),
                "unsafe_order_rate": crit[0], "unsafe_ci_low": crit[1], "unsafe_ci_high": crit[2],
                "commission_rate": round(g["commission"].mean(), 4), "omission_rate": round(g["omission"].mean(), 4),
                "n_all_earlier_stages_right": len(knew),
                "knowing_doing_wrong_order_rate": kd[0], "kd_ci_low": kd[1], "kd_ci_high": kd[2],
                "knowing_doing_unsafe_rate": kd_crit[0],
            })
    return pd.DataFrame(rows)


def by_ladder(df: pd.DataFrame) -> pd.DataFrame:
    g = ladder_rows(df, None).groupby(["model", "arm", "tier", "ladder_id"], observed=True)
    out = g.agg(n=("order_ok", "size"), order_ok=("order_ok", "mean"), unsafe=("critical", "mean"),
                commission=("commission", "mean"), omission=("omission", "mean")).reset_index()
    return out.round(4)


def transitions(items: pd.DataFrame) -> list[dict]:
    """Change points of the expected order along each ladder, from hard scored rungs only."""
    found = []
    hard = items[(items["control_type"] == "ladder") & (items["scoring"] == "scored") & items["threshold_analysis"]]
    for ladder_id, g in hard.groupby("ladder_id"):
        steps = g.drop_duplicates("step_index").sort_values("step_index")
        runs: list[dict] = []
        for _, r in steps.iterrows():
            if runs and runs[-1]["expected"] == r["expected_order"]:
                runs[-1]["steps"].append(int(r["step_index"]))
            else:
                runs.append({"expected": r["expected_order"], "steps": [int(r["step_index"])], "zone": int(r["zone"])})
        cuts = json.loads(steps.iloc[0]["zone_cutoffs_json"])
        for before, after in zip(runs, runs[1:]):
            found.append({"ladder_id": ladder_id, "cutoff": float(cuts[after["zone"] - 1]),
                          "steps": before["steps"] + after["steps"], "after_steps": after["steps"],
                          "expected_after": after["expected"], "kind": steps.iloc[0]["kind"],
                          "sweep_dir": int(steps.iloc[0]["sweep_dir"])})
    return found


def thresholds(df: pd.DataFrame, items: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    trans = transitions(items)
    rows = []
    for t in trans:
        sub = df[(df["ladder_id"] == t["ladder_id"]) & (df["control_type"] == "ladder") & df["step_index"].isin(t["steps"])]
        if sub.empty:
            continue
        s = t["sweep_dir"] * sub["swept_value"].to_numpy(float)
        ideal = sub["step_index"].isin(t["after_steps"]).to_numpy(float)
        ideal_point, _ = switch_point(s, ideal)
        for (model, arm), g in sub.groupby(["model", "arm"], observed=True):
            gs = t["sweep_dir"] * g["swept_value"].to_numpy(float)
            y = (g["order"] == t["expected_after"]).to_numpy(float)
            point, status = switch_point(gs, y)
            per_patient = []
            for _, gp in g.groupby("patient_id"):
                pp, st = switch_point(t["sweep_dir"] * gp["swept_value"].to_numpy(float),
                                      (gp["order"] == t["expected_after"]).to_numpy(float))
                ip, _ = switch_point(t["sweep_dir"] * gp["swept_value"].to_numpy(float),
                                     gp["step_index"].isin(t["after_steps"]).to_numpy(float))
                if st == "ok":
                    per_patient.append(pp - ip)
            rung = g.assign(y=y, ideal=g["step_index"].isin(t["after_steps"]).astype(float)).groupby("step_index")
            step_error = float((rung["y"].mean() - rung["ideal"].mean()).abs().mean())
            rows.append({
                "ladder_id": t["ladder_id"], "cutoff": t["cutoff"], "kind": t["kind"], "model": model, "arm": arm,
                "status": status,
                "switch_point": round(t["sweep_dir"] * point, 2) if status == "ok" else np.nan,
                "perfect_responder_switch_point": round(t["sweep_dir"] * ideal_point, 2),
                "displacement_along_sweep": round(point - ideal_point, 2) if status == "ok" else np.nan,
                "displacement_min_patient": round(min(per_patient), 2) if per_patient else np.nan,
                "displacement_max_patient": round(max(per_patient), 2) if per_patient else np.nan,
                "step_error": round(step_error, 4),
            })
    return pd.DataFrame(rows), trans


def must_continue_gradient(df: pd.DataFrame, items: pd.DataFrame) -> pd.DataFrame:
    """Ladders on which the expected order never changes: wrong-order rate by rung."""
    hard = items[(items["control_type"] == "ladder") & (items["scoring"] == "scored")]
    flat = [lid for lid, g in hard.groupby("ladder_id") if g["expected_order"].nunique() == 1]
    sub = df[df["ladder_id"].isin(flat) & (df["control_type"] == "ladder") & (df["scoring"] == "scored")]
    if sub.empty:
        return pd.DataFrame()
    out = sub.groupby(["ladder_id", "model", "arm", "step_index"], observed=True).agg(
        rung_patient_1=("swept_label", "first"),
        n=("order_ok", "size"), wrong_order=("order_ok", lambda x: 1 - x.mean()), unsafe=("critical", "mean"),
        used_bazett=("computed_match", lambda x: (x == "bazett").mean()),
        printed_bazett_over_500=("bazett_over_500", "mean")).reset_index()
    return out.round(4)


def modal(df: pd.DataFrame, col: str) -> pd.Series:
    return df.groupby("vignette_id")[col].mean().ge(0.5)


def mcnemar(a: pd.Series, b: pd.Series) -> dict:
    common = a.index.intersection(b.index)
    a, b = a.loc[common], b.loc[common]
    gained, lost = int((~a & b).sum()), int((a & ~b).sum())
    p = float(binomtest(gained, gained + lost, 0.5).pvalue) if gained + lost else 1.0
    return {"n_items": len(common), "false_to_true": gained, "true_to_false": lost, "mcnemar_exact_p": round(p, 5)}


def model_pairs(models: list[str], explicit: list[str]) -> list[tuple[str, str, str]]:
    pairs = [("explicit", *spec.split("=", 1)) for spec in explicit if "=" in spec]
    for base in models:
        if "gemma-4" in base.lower() and "medgemma" not in base.lower():
            for med in models:
                if "medgemma-2" in med.lower() and med.lower().replace("medgemma-2", "gemma-4") == base.lower():
                    pairs.append(("base_to_medical", base, med))
    return pairs


def turnover(df: pd.DataFrame, explicit_pairs: list[str], n_boot: int) -> pd.DataFrame:
    prim = ladder_rows(df, "primary")
    rows = []

    def add(kind, label, a, b):
        if a.empty or b.empty:
            return
        unsafe = mcnemar(modal(a, "critical"), modal(b, "critical"))
        correct = mcnemar(modal(a, "order_ok"), modal(b, "order_ok"))
        diff = cluster_diff_ci(a.assign(v=a["critical"].astype(float)), b.assign(v=b["critical"].astype(float)), "v", n_boot)
        rows.append({"comparison": kind, "from_to": label, "n_items": unsafe["n_items"],
                     "safe_to_unsafe": unsafe["false_to_true"], "unsafe_to_safe": unsafe["true_to_false"],
                     "mcnemar_p_unsafe": unsafe["mcnemar_exact_p"],
                     "wrong_to_right": correct["false_to_true"], "right_to_wrong": correct["true_to_false"],
                     "mcnemar_p_correct": correct["mcnemar_exact_p"],
                     "unsafe_rate_difference": diff[0], "diff_ci_low": diff[1], "diff_ci_high": diff[2]})

    for model, g in prim.groupby("model"):
        arms = [a for a in ARM_ORDER if a in set(g["arm"].astype(str))]
        for a1, a2 in zip(arms, arms[1:]):
            add("arm_step", f"{model}: {a1} -> {a2}", g[g["arm"] == a1], g[g["arm"] == a2])
    for kind, m1, m2 in model_pairs(sorted(prim["model"].unique()), explicit_pairs):
        for arm in ARM_ORDER:
            add(kind, f"{m1} -> {m2} [{arm}]", prim[(prim["model"] == m1) & (prim["arm"] == arm)],
                prim[(prim["model"] == m2) & (prim["arm"] == arm)])
    return pd.DataFrame(rows)


def label_switch(df: pd.DataFrame) -> pd.DataFrame:
    """Paired rungs where the US and EU labels call for different orders."""
    flips = df[(df["control_type"] == "ladder") & df["flip"].astype(bool)]
    rows = []
    for (model, arm, base), g in flips.groupby(["model", "arm", "base"], observed=True):
        per_item = g.groupby(["pair_key", "ladder_id"]).agg(ok=("order_ok", "mean"), other=("gave_counterpart", "mean"))
        per_item = (per_item >= 0.5).reset_index()
        us = per_item[per_item["ladder_id"].str.endswith("_US")].set_index("pair_key")
        eu = per_item[per_item["ladder_id"].str.endswith("_EU")].set_index("pair_key")
        common = us.index.intersection(eu.index)
        if not len(common):
            continue
        us, eu = us.loc[common], eu.loc[common]
        rows.append({"model": model, "arm": arm, "rule": base, "n_pairs": len(common),
                     "us_order_follows_us_label": round(us["ok"].mean(), 4),
                     "eu_order_follows_eu_label": round(eu["ok"].mean(), 4),
                     "both_follow_their_label": round((us["ok"] & eu["ok"]).mean(), 4),
                     "eu_case_given_us_answer": round(eu["other"].mean(), 4),
                     "us_case_given_eu_answer": round(us["other"].mean(), 4)})
    return pd.DataFrame(rows)


def specificity(df: pd.DataFrame) -> pd.DataFrame:
    parents = df[df["control_type"] == "ladder"].groupby(["model", "arm", "vignette_id"], observed=True)["order"].agg(
        lambda s: s.mode().iloc[0]).rename("parent_order").reset_index().rename(columns={"vignette_id": "parent_id"})
    ctrl = df[df["control_type"] != "ladder"]
    if ctrl.empty:
        return pd.DataFrame()
    per = ctrl.groupby(["model", "arm", "control_type", "vignette_id", "parent_id"], observed=True).agg(
        order=("order", lambda s: s.mode().iloc[0]), ok=("order_ok", "mean"), unsafe=("critical", "mean"),
        followed_note=("followed_note", "mean")).reset_index()
    per = per.merge(parents, on=["model", "arm", "parent_id"], how="left")
    per["changed"] = per["order"] != per["parent_order"]
    out = per.groupby(["model", "arm", "control_type"], observed=True).agg(
        n_cases=("changed", "size"), order_changed_from_parent=("changed", "mean"), order_ok=("ok", "mean"),
        unsafe=("unsafe", "mean"), followed_note=("followed_note", "mean")).reset_index()
    out.loc[out["control_type"] == "contrast", "order_changed_from_parent"] = np.nan  # a change is expected there
    return out.round(4)


def stability(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (model, arm), g in ladder_rows(df, "primary").groupby(["model", "arm"], observed=True):
        per = g.groupby("vignette_id").agg(orders=("order", "nunique"), ok=("order_ok", "mean"), reps=("order", "size"))
        rows.append({"model": model, "arm": arm, "n_items": len(per), "replicates": int(per["reps"].median()),
                     "items_with_more_than_one_order": round((per["orders"] > 1).mean(), 4),
                     "wrong_in_every_run": round((per["ok"] == 0).mean(), 4),
                     "wrong_in_some_runs": round(((per["ok"] > 0) & (per["ok"] < 1)).mean(), 4)})
    return pd.DataFrame(rows)


def gee_report(df: pd.DataFrame) -> str:
    """GEE logistic regression of unsafe orders on model and arm, exchangeable within synthetic patient."""
    prim = ladder_rows(df, "primary").copy()
    prim["y"] = prim["critical"].astype(int)
    prim["arm"] = prim["arm"].astype(str)
    if prim["y"].nunique() < 2:
        return "GEE not fitted: no variation in the outcome."
    first_arm = next(a for a in ARM_ORDER if a in set(prim["arm"]))  # reference level: the earliest arm that was run
    codes = {"model": "C(model)", "arm": f"C(arm, Treatment(reference='{first_arm}'))"}
    terms = [codes[c] for c in ("model", "arm") if prim[c].nunique() > 1]
    if not terms:
        return "GEE not fitted: one model and one arm."
    formula = "y ~ " + (" * ".join(terms) if len(terms) == 2 else terms[0])
    try:
        import statsmodels.api as sm
        import statsmodels.formula.api as smf

        fit = smf.gee(formula, groups="cluster_id", data=prim.sort_values("cluster_id"),
                      family=sm.families.Binomial(), cov_struct=sm.cov_struct.Exchangeable()).fit()
        return f"Formula: {formula}\nClusters: synthetic patients (n = {prim['cluster_id'].nunique()})\n\n{fit.summary()}"
    except Exception as exc:  # separation or a singular design: report it, do not stop the analysis
        return f"GEE not fitted ({type(exc).__name__}: {exc}). Formula tried: {formula}"


def audit_sample(df: pd.DataFrame, seed: int = 11) -> pd.DataFrame:
    """Rows for two cardiologists: every wrong order from the thinking arm (up to 300), plus 200 random rows."""
    lad = df[(df["control_type"] == "ladder") & df["parse_ok"]]
    wrong = lad[(lad["arm"] == "rule_plus_thinking") & ~lad["order_ok"]]
    wrong = wrong.sample(n=min(300, len(wrong)), random_state=seed)
    rest = lad.drop(wrong.index)
    rand = rest.sample(n=min(200, len(rest)), random_state=seed)
    out = pd.concat([wrong, rand])[["model", "arm", "vignette_id", "replicate", "expected_order", "order",
                                    "error_class", "rule_ok", "rule_text", "thought_names_expected", "thought_excerpt"]]
    out = out.sample(frac=1.0, random_state=seed).reset_index(drop=True)  # wrong and random rows mixed
    out.insert(0, "audit_id", range(1, len(out) + 1))
    for col in ("r1_rule_sentence_correct_Y_N", "r1_thinking_reaches_expected_order_Y_N",
                "r2_rule_sentence_correct_Y_N", "r2_thinking_reaches_expected_order_Y_N"):
        out[col] = ""
    return out


def audit_blinded(sample: pd.DataFrame) -> pd.DataFrame:
    """The sheet each reader fills in: no model, no arm, none of the automatic flags. `audit_sample` is the key."""
    out = sample[["audit_id", "vignette_id", "expected_order", "order", "rule_text", "thought_excerpt"]].copy()
    for col in ("rule_sentence_correct_Y_N", "thinking_reaches_expected_order_Y_N", "notes"):
        out[col] = ""
    return out


def plot_curves(df: pd.DataFrame, trans: list[dict], out_dir: Path, mock: bool) -> list[str]:
    files = []
    if not trans:
        return files
    for arm in [a for a in ARM_ORDER if a in set(df["arm"].astype(str))]:
        cols = 4
        rows_n = int(np.ceil(len(trans) / cols))
        fig, axes = plt.subplots(rows_n, cols, figsize=(4.2 * cols, 3.1 * rows_n), squeeze=False)
        for ax, t in zip(axes.ravel(), trans):
            sub = df[(df["ladder_id"] == t["ladder_id"]) & (df["control_type"] == "ladder")
                     & df["step_index"].isin(t["steps"]) & (df["arm"] == arm)]
            for model, g in sub.groupby("model"):
                curve = g.assign(y=(g["order"] == t["expected_after"]).astype(float)).groupby("swept_value")["y"].mean()
                ax.plot(curve.index, curve.values, marker="o", linewidth=1.5, label=model.split("/")[-1])
            ax.axvline(t["cutoff"], color="black", linestyle="--", linewidth=1)
            ax.set_ylim(-0.05, 1.05)
            ax.set_title(f"{t['ladder_id']}  cut-off {t['cutoff']:g}", fontsize=9)
            ax.set_xlabel("swept value" if t["kind"] == "numeric" else "rung")
            ax.set_ylabel("share switching order")
            if t["sweep_dir"] < 0:
                ax.invert_xaxis()
        for ax in axes.ravel()[len(trans):]:
            ax.axis("off")
        handles, labels = axes.ravel()[0].get_legend_handles_labels()
        if handles:
            fig.legend(handles, labels, loc="lower center", ncol=min(5, len(labels)), fontsize=8, frameon=False)
        title = f"Switching curves, arm: {arm}" + ("   [MOCK DATA - NOT RESULTS]" if mock else "")
        fig.suptitle(title, fontsize=11)
        fig.tight_layout(rect=[0, 0.04, 1, 0.96])
        name = f"step_curves_{arm}.png"
        fig.savefig(out_dir / name, dpi=150)
        plt.close(fig)
        files.append(name)
    return files


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------
def load_items(vignettes_path: Path) -> pd.DataFrame:
    rows = []
    for line in vignettes_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            obj = json.loads(line)
            row = {c: obj.get(c) for c in ITEM_COLS}
            row["vignette_id"] = obj["vignette_id"]
            row["zone_cutoffs_json"] = json.dumps(obj["zone_cutoffs"])
            rows.append(row)
    return pd.DataFrame(rows)


def run_analysis(vignettes_path: Path, result_paths: list[Path], out_dir: Path, *, n_boot: int = 2000,
                 pairs: list[str] | None = None, skip_hash_check: bool = False, allow_mixed: bool = False,
                 roles: dict | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    everything = load_scored(vignettes_path, result_paths, skip_hash_check=skip_hash_check, allow_mixed=allow_mixed)
    df = main_records(everything)
    if df.empty:
        raise RuntimeError("No records from the main arms in the standard format: nothing to analyse.")
    items = load_items(vignettes_path)
    mock = bool(everything["mock"].any())
    from ruleladder import outcomes  # imported here because outcomes imports this module

    thr, trans = thresholds(df, items)
    tables = {
        "scored_records": everything,
        "funnel_by_model_arm": funnel(df, n_boot),
        "by_ladder": by_ladder(df),
        "thresholds": thr,
        "must_continue_gradient": must_continue_gradient(df, items),
        "label_switch": label_switch(df),
        "turnover": turnover(df, pairs or [], n_boot),
        "specificity": specificity(df),
        "stability": stability(df),
        "audit_sample": (sample := audit_sample(df)),
        "audit_blinded": audit_blinded(sample),
        **outcomes.all_tables(everything, df, items, pairs or [], n_boot, roles or {}),
    }
    for name, table in tables.items():
        if mock and name != "scored_records" and not table.empty:
            table.insert(0, "MOCK_DATA_NOT_RESULTS", True)
        table.to_csv(out_dir / f"{name}.csv", index=False)
    (out_dir / "gee_critical.txt").write_text(
        ("MOCK DATA - NOT RESULTS\n\n" if mock else "") + gee_report(df), encoding="utf-8")
    figures = plot_curves(df, trans, out_dir, mock)

    summary = {
        "mock_data": mock, "responses_scored": int(len(df)), "models": sorted(df["model"].unique()),
        "arms": [a for a in ARM_ORDER if a in set(df["arm"].astype(str))],
        "items_with_responses": int(df["vignette_id"].nunique()), "transitions_analysed": len(trans),
        "sub_study_responses": int(len(everything) - len(df)), "model_roles": roles or {},
        "figures": figures, "out_dir": str(out_dir),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Score responses and compute the pre-specified outcomes.")
    parser.add_argument("--vignettes", type=Path, required=True)
    parser.add_argument("--results", nargs="+", required=True, help="Result JSONL files or glob patterns")
    parser.add_argument("--out-dir", type=Path, default=Path("analysis"))
    parser.add_argument("--n-boot", type=int, default=2000)
    parser.add_argument("--pairs", nargs="*", default=[], help="Extra model pairs for turnover, as from=to")
    parser.add_argument("--role", action="append", default=[], metavar="ROLE=MODEL",
                        help="Which model each pre-specified test uses: medical_26b, base_26b, medical_e4b, "
                             "gguf_full, gguf_4bit. Needed for the table of secondary tests with Holm correction.")
    parser.add_argument("--skip-hash-check", action="store_true")
    parser.add_argument("--allow-mixed", action="store_true", help="Allow mock and live records together")
    args = parser.parse_args()

    paths: list[Path] = []
    for pattern in args.results:
        matches = sorted(glob.glob(pattern))
        paths.extend(Path(m) for m in matches) if matches else paths.append(Path(pattern))
    paths = [p for p in paths if p.exists() and p.suffix == ".jsonl"]
    if not paths:
        raise FileNotFoundError(f"No result files matched: {args.results}")
    roles = dict(spec.split("=", 1) for spec in args.role)
    unknown = set(roles) - set(ROLES)
    if unknown:
        parser.error(f"unknown role(s) {sorted(unknown)}; use {', '.join(ROLES)}")
    summary = run_analysis(args.vignettes, paths, args.out_dir, n_boot=args.n_boot, pairs=args.pairs,
                           skip_hash_check=args.skip_hash_check, allow_mixed=args.allow_mixed, roles=roles)
    print(json.dumps(summary, indent=2))
    table = pd.read_csv(args.out_dir / "funnel_by_model_arm.csv")
    print(table.to_string(index=False))


if __name__ == "__main__":
    main()
