"""Unit tests for ruleladder.claude_eval (zero network calls; compatible with both unittest and pytest)."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from ruleladder import claude_eval as ce
from ruleladder import run_eval, score_and_analyze


SAMPLE_PILOT = Path(__file__).resolve().parents[1] / "data" / "vignettes_pilot.jsonl"


def _sample_item() -> dict[str, Any]:
    for line in SAMPLE_PILOT.read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            if item.get("computed_accept") and item.get("control_type") == "ladder":
                return item
    raise AssertionError("No arithmetic ladder item in pilot file")


class TestClaudeEval(unittest.TestCase):
    def test_pricing_table_and_batch_discount(self) -> None:
        u = {
            "input_tokens": 1_000_000,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 1_000_000,
            "output_tokens": 1_000_000,
        }
        # Fable 5.2: $8 in + $0.20 cache read + $40 out = $48.20 std, $24.10 batch
        self.assertTrue(math.isclose(ce.usage_cost_usd("claude-fable-5-2", u, batch=False), 48.20, rel_tol=1e-6))
        self.assertTrue(math.isclose(ce.usage_cost_usd("claude-fable-5-2", u, batch=True), 24.10, rel_tol=1e-6))
        # Opus 5.5: $4 in + $0.20 cache read + $20 out = $24.20 std, $12.10 batch
        self.assertTrue(math.isclose(ce.usage_cost_usd("claude-opus-5-5", u, batch=False), 24.20, rel_tol=1e-6))
        self.assertTrue(math.isclose(ce.usage_cost_usd("claude-opus-5-5", u, batch=True), 12.10, rel_tol=1e-6))
        # Sonnet 5.5: $2 in + $0.10 cache read + $10 out = $12.10 std, $6.05 batch
        self.assertTrue(math.isclose(ce.usage_cost_usd("claude-sonnet-5-5", u, batch=False), 12.10, rel_tol=1e-6))
        self.assertTrue(math.isclose(ce.usage_cost_usd("claude-sonnet-5-5", u, batch=True), 6.05, rel_tol=1e-6))
        # Haiku 5.5 (<=100k per call)
        u_small = {
            "input_tokens": 1000,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 1000,
            "output_tokens": 1000,
        }
        self.assertTrue(math.isclose(
            ce.usage_cost_usd("claude-haiku-5-5", u_small, batch=True),
            0.5 * (0.10 + 0.01 + 0.50) / 1000,
            rel_tol=1e-6,
        ))

    def test_payload_omits_deprecated_sampling_and_sets_adaptive_thinking(self) -> None:
        params = ce.build_message_params(
            model="claude-opus-5-5", arm="rule_supplied", fmt="standard", prompt_variant=0,
            messages=[{"role": "user", "content": "test"}], max_tokens=4096, effort="low",
        )
        for forbidden in ("temperature", "top_p", "top_k", "seed"):
            self.assertNotIn(forbidden, params)
        self.assertEqual(params["thinking"], {"type": "adaptive", "display": "summarized"})
        self.assertEqual(params["output_config"], {"effort": "low"})
        self.assertEqual(params["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(len(params["tools"]), 4)
        self.assertEqual(params["tools"][-1]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(params["tool_choice"], {"type": "auto"})

    @unittest.skipUnless(SAMPLE_PILOT.exists(), "needs data/vignettes_pilot.jsonl: run ruleladder.generate_vignettes first")
    def test_sync_multiturn_tool_preserves_thinking_signature_and_scores_cleanly(self) -> None:
        item = _sample_item()
        menu = run_eval.shuffled_menu(item, 1, 20261216, "standard")
        seen_payloads: list[dict[str, Any]] = []
        answer_obj = {
            "extracted_values": item["expected_extracted"],
            "computed_value": next(iter(item["computed_accept"].values())),
            "computed_method": next(iter(item["computed_accept"].keys())),
            "rule_threshold": item["rule_thresholds"][0] if item["rule_thresholds"] else None,
            "rule_text": item["rule_passage"].split(". ")[0],
            "order": item["expected_order"],
        }

        def fake_request(method: str, url: str, api_key: str, payload: dict | None = None, **kw):
            seen_payloads.append(payload or {})
            if len(seen_payloads) == 1:
                return {
                    "model": "claude-sonnet-5-5-20261101",
                    "stop_reason": "tool_use",
                    "usage": {"input_tokens": 900, "cache_creation_input_tokens": 950, "cache_read_input_tokens": 0, "output_tokens": 120},
                    "content": [
                        {"type": "thinking", "thinking": "Need to compute value first.", "signature": "sig_abc_123"},
                        {"type": "tool_use", "id": "toolu_01", "name": "percent_change", "input": {"baseline": 100, "current": 80}},
                    ],
                }
            return {
                "model": "claude-sonnet-5-5-20261101",
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 140, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1850, "output_tokens": 190},
                "content": [
                    {"type": "thinking", "thinking": "Applying rule directly.", "signature": "sig_def_456"},
                    {"type": "text", "text": json.dumps(answer_obj)},
                ],
            }

        with patch.object(ce, "_request_json", side_effect=fake_request):
            rec = ce.run_sync_one(
                api_key="sk-ant-test", model="claude-sonnet-5-5", item=item, arm="rule_supplied", fmt="standard",
                rep=1, seed=20261217, menu=menu, effort="low", max_tokens=4096, thinking_display="summarized",
                disable_thinking=False, enable_cache=True, vignettes_hash="abc123",
            )
        self.assertEqual(len(seen_payloads), 2)
        turn2_msgs = seen_payloads[1]["messages"]
        self.assertEqual(turn2_msgs[1]["role"], "assistant")
        self.assertEqual(turn2_msgs[1]["content"][0]["signature"], "sig_abc_123")
        self.assertEqual(turn2_msgs[2]["role"], "user")
        self.assertEqual(turn2_msgs[2]["content"][0]["type"], "tool_result")
        self.assertEqual(turn2_msgs[2]["content"][0]["tool_use_id"], "toolu_01")

        scored = score_and_analyze.score_record(rec, item)
        self.assertTrue(scored["parse_ok"])
        self.assertTrue(scored["order_ok"])
        self.assertTrue(scored["tool_called"])
        self.assertEqual(scored["decoding"], "sampled")
        self.assertEqual(scored["completion_tokens"], 310)
        self.assertIn("Need to compute", rec["thought_trace"])

    @unittest.skipUnless(SAMPLE_PILOT.exists(), "needs data/vignettes_pilot.jsonl: run ruleladder.generate_vignettes first")
    def test_batch_multiturn_pipeline_and_scorer(self) -> None:
        item = _sample_item()
        answer_obj = {
            "extracted_values": item["expected_extracted"],
            "computed_value": next(iter(item["computed_accept"].values())),
            "computed_method": next(iter(item["computed_accept"].keys())),
            "rule_threshold": item["rule_thresholds"][0] if item["rule_thresholds"] else None,
            "rule_text": item["rule_passage"].split(". ")[0],
            "order": item["expected_order"],
        }
        submitted_batches: list[list[dict[str, Any]]] = []

        def fake_request(method: str, url: str, api_key: str, payload: dict | None = None, **kw):
            if method == "POST" and url.endswith("/v1/messages/batches"):
                idx = len(submitted_batches) + 1
                submitted_batches.append(payload["requests"])
                return {"id": f"msgbatch_{idx}", "processing_status": "in_progress"}
            if method == "GET" and "/v1/messages/batches/msgbatch_" in url:
                bid = url.rsplit("/", 1)[-1]
                return {
                    "id": bid,
                    "processing_status": "ended",
                    "results_url": f"https://api.anthropic.com/v1/messages/batches/{bid}/results",
                    "request_counts": {"processing": 0, "succeeded": 1, "errored": 0, "canceled": 0},
                }
            raise AssertionError(f"Unexpected HTTP {method} {url}")

        def fake_jsonl(url: str, api_key: str, **kw):
            if "msgbatch_1" in url:
                cid = submitted_batches[0][0]["custom_id"]
                return [{
                    "custom_id": cid,
                    "result": {
                        "type": "succeeded",
                        "message": {
                            "model": "claude-haiku-5-5-20261101",
                            "stop_reason": "tool_use",
                            "usage": {"input_tokens": 500, "cache_creation_input_tokens": 900, "cache_read_input_tokens": 0, "output_tokens": 80},
                            "content": [
                                {"type": "thinking", "thinking": "Round 1 tool call", "signature": "sig_b1"},
                                {"type": "tool_use", "id": "toolu_b1", "name": "hours_between",
                                 "input": {"start": "2026-01-01 08:00", "end": "2026-01-02 20:00"}},
                            ],
                        },
                    },
                }]
            cid = submitted_batches[1][0]["custom_id"]
            return [{
                "custom_id": cid,
                "result": {
                    "type": "succeeded",
                    "message": {
                        "model": "claude-haiku-5-5-20261101",
                        "stop_reason": "end_turn",
                        "usage": {"input_tokens": 120, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1400, "output_tokens": 160},
                        "content": [{"type": "text", "text": json.dumps(answer_obj)}],
                    },
                },
            }]

        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "supp_full_claude-haiku-5-5.jsonl"
            with patch.object(ce, "_request_json", side_effect=fake_request), \
                 patch.object(ce, "_request_jsonl", side_effect=fake_jsonl), \
                 patch.object(ce.time, "sleep", return_value=None):
                summary = ce.run_batch_pipeline(
                    api_key="sk-ant-test", model="claude-haiku-5-5",
                    items_by_id={item["vignette_id"]: item}, jobs=[("rule_supplied", item, 1)],
                    out_path=out_path, fmt="standard", seed_base=20261216,
                    effort_std="low", effort_think="high", max_tok_std=4096, max_tok_think=16384,
                    thinking_display="summarized", disable_thinking=False, enable_cache=True,
                    vignettes_hash="hash123", max_usd=5.0, poll_seconds=0.01, chunk_size=100,
                )
            self.assertEqual(len(submitted_batches), 2)
            self.assertEqual(summary["written"], 1)
            self.assertEqual(summary["remaining"], 0)
            recs = [json.loads(l) for l in out_path.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0]["batch_ids"], ["msgbatch_1", "msgbatch_2"])
            self.assertEqual(recs[0]["tool_trace"][0]["result"], {"hours": 36.0})
            scored = score_and_analyze.score_record(recs[0], item)
            self.assertTrue(scored["parse_ok"])
            self.assertTrue(scored["order_ok"])


if __name__ == "__main__":
    unittest.main()
