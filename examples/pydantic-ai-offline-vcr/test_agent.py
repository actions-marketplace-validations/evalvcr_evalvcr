# Copyright (c) 2026 evalvcr contributors
# SPDX-License-Identifier: MIT
"""Offline PydanticAI-style structured tool-call VCR recipe with zero external deps."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import pytest

from evalvcr import CassetteDriftError, CassetteVCR

CASSETTES = Path(__file__).resolve().parent / "cassettes"
DEFAULT_PROMPT = "Check the shipping status for order ORD-882."


@dataclass(frozen=True)
class OrderStatusResult:
    order_id: str
    status: str
    summary: str


def get_order_status(order_id: str) -> dict[str, Any]:
    """Deterministic local inventory/order lookup tool."""
    orders = {
        "ORD-882": {"order_id": "ORD-882", "status": "shipped", "eta_days": 2},
    }
    return orders.get(order_id, {"order_id": order_id, "status": "unknown"})


def _synthetic_model_turn(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Called only when recording; never executed in strict replay."""
    last = messages[-1]
    if last["role"] == "user":
        return {
            "response": {
                "status": 200,
                "body": {
                    "tool_calls": [
                        {
                            "id": "call_order_1",
                            "name": "get_order_status",
                            "args": {"order_id": "ORD-882"},
                        }
                    ]
                },
            }
        }
    assert last["role"] == "tool"
    payload = json.loads(last["content"])
    return {
        "response": {
            "status": 200,
            "body": {
                "structured_output": {
                    "order_id": payload["order_id"],
                    "status": payload["status"],
                    "summary": (
                        f"Order {payload['order_id']} has {payload['status']} "
                        f"(ETA: {payload['eta_days']} days)."
                    ),
                }
            },
        }
    }


def _run_offline_pydantic_agent(
    cassette_dir: Path,
    *,
    mode: str = "strict",
    prompt: str = DEFAULT_PROMPT,
    tool_fn: Callable[[str], dict[str, Any]] = get_order_status,
) -> tuple[list[dict[str, Any]], OrderStatusResult]:
    executed_calls: list[dict[str, Any]] = []
    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]

    def step(vcr: CassetteVCR) -> dict[str, Any]:
        turn = vcr.interact(
            kind="llm.responses",
            provider="pydantic-ai",
            request={
                "method": "POST",
                "target": "pydantic-ai://offline/order-status",
                "body": {
                    "messages": messages,
                    "tools": ["get_order_status"],
                    "result_type": "OrderStatusResult",
                },
            },
            execute=lambda: _synthetic_model_turn(messages),
        )
        return dict(turn["response"]["body"])

    with CassetteVCR("order-status", cassette_dir=cassette_dir, mode=mode) as vcr:
        first_body = step(vcr)
        tool_calls = first_body.get("tool_calls") or []
        messages.append({"role": "assistant", "tool_calls": tool_calls})
        for call in tool_calls:
            if call["name"] == "get_order_status":
                tool_result = tool_fn(call["args"]["order_id"])
                executed_calls.append({"name": call["name"], "args": call["args"]})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "name": call["name"],
                        "content": json.dumps(tool_result, sort_keys=True),
                    }
                )

        second_body = step(vcr)
        structured = second_body["structured_output"]
        return executed_calls, OrderStatusResult(
            order_id=structured["order_id"],
            status=structured["status"],
            summary=structured["summary"],
        )


def test_pydantic_ai_strict_replay() -> None:
    tool_calls, result = _run_offline_pydantic_agent(CASSETTES, mode="strict")
    assert tool_calls == [{"name": "get_order_status", "args": {"order_id": "ORD-882"}}]
    assert result == OrderStatusResult(
        order_id="ORD-882",
        status="shipped",
        summary="Order ORD-882 has shipped (ETA: 2 days).",
    )


def test_pydantic_ai_record_and_drift(tmp_path: Path) -> None:
    _, recorded = _run_offline_pydantic_agent(tmp_path, mode="record")
    assert recorded.status == "shipped"

    calls, replayed = _run_offline_pydantic_agent(tmp_path, mode="strict")
    assert calls == [{"name": "get_order_status", "args": {"order_id": "ORD-882"}}]
    assert replayed == recorded

    with pytest.raises(CassetteDriftError):
        _run_offline_pydantic_agent(
            tmp_path,
            mode="strict",
            prompt="Check the shipping status for order ORD-999.",
        )
