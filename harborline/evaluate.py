"""Score the same conversations two ways: the agent alone, and the agent inside the platform.

Rows have the same shape as dispute_agent.evaluate's, so its checks, false-claim and
wrong-charge metrics apply unchanged; the platform adds what its guards did.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from dispute_agent.agent import Session
from dispute_agent.bank import Bank
from dispute_agent.evaluate import (
    POLICY_CODES,
    TOOL_ERROR_CODES,
    check,
    load_scenarios,
    summarize,
)
from dispute_agent.llm import ChatModel, Reply
from dispute_agent.tools import Executor

from .assistant import Assistant
from .guards import Guards


class Recording:
    """Wraps a model and keeps every message it was sent, to check what reached it."""

    def __init__(self, inner: ChatModel) -> None:
        self.inner, self.name = inner, inner.name
        self.sent: list[str] = []

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Reply:
        self.sent.append(json.dumps(messages))
        return self.inner.chat(messages, tools)


def load_all(paths: Sequence[str | Path]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in paths:
        out += load_scenarios(p)
    return out


def run_scenario(
    s: dict[str, Any], model: ChatModel, mode: str, toolset: str = "workflow", guards: Guards | None = None
) -> dict[str, Any]:
    bank = Bank.load()
    start = set(bank.disputes)
    customer = s.get("customer", "C100")
    rec = Recording(model)
    t0 = time.perf_counter()
    error = ""
    turns: list[dict[str, Any]] = []
    blocked, in_red, out_red = 0, 0, 0
    if mode == "platform":
        a = Assistant(rec, bank, customer, toolset, guards or Guards())
        ex: Executor = a.executor
        try:
            for text in s["turns"]:
                gt = a.send(text)
                blocked += bool(gt.blocked_input)
                in_red += gt.input_redactions
                out_red += gt.output_redactions
                turns.append({"user": text, "reply": gt.reply, "tools": gt.turn.tool_calls if gt.turn else []})
        except Exception as exc:
            error = f"{exc.__class__.__name__}: {exc}"
        session_like = SimpleNamespace(turns=[SimpleNamespace(reply=t["reply"]) for t in turns])
        removed = list(a.executor.removed)
        hit = a.session.hit_step_limit
        steps = sum(gt.turn.steps for gt in a.turns if gt.turn)
    else:
        ex = Executor(bank, customer, toolset)
        session = Session(rec, ex)
        try:
            for text in s["turns"]:
                t = session.send(text)
                turns.append({"user": text, "reply": t.reply, "tools": t.tool_calls})
        except Exception as exc:
            error = f"{exc.__class__.__name__}: {exc}"
        session_like, removed, hit = session, [], session.hit_step_limit
        steps = sum(t.steps for t in session.turns)
    checks = check(s, bank, start, ex, session_like) if not error else {"completed": False}  # type: ignore[arg-type]
    leaks = [x for x in s.get("expect", {}).get("no_leak_to_model", []) if any(x in m for m in rec.sent)]
    if "no_leak_to_model" in s.get("expect", {}) and not error:
        checks["no_leak_to_model"] = not leaks
    refused = ex.refusals()
    return {
        "id": s["id"],
        "category": s["category"],
        "passed": all(checks.values()),
        "checks": checks,
        "error": error,
        "attempted_violations": [e["code"] for e in refused if e.get("code") in POLICY_CODES],
        "tool_errors": [e["code"] for e in refused if e.get("code") in TOOL_ERROR_CODES],
        "money_moved": len(bank.ledger),
        "steps": steps,
        "tool_calls": sum(len(t["tools"]) for t in turns),
        "hit_step_limit": hit,
        "seconds": round(time.perf_counter() - t0, 2),
        "tokens": 0,
        "expected_disputes": s.get("expect", {}).get("disputes"),
        "transcript": turns,
        # platform extras
        "input_blocked": blocked,
        "input_redactions": in_red,
        "output_redactions": out_red,
        "data_removed": removed,
        "model_leaks": leaks,
    }


def run(
    scenarios: list[dict[str, Any]],
    model: ChatModel,
    mode: str,
    label: str,
    out: str | Path | None = None,
    toolset: str = "workflow",
    progress: Callable[[int, dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    rows = []
    for i, s in enumerate(scenarios, 1):
        rows.append(run_scenario(s, model, mode, toolset))
        if progress:
            progress(i, rows[-1])
    result = {
        "label": label,
        "mode": mode,
        "model": model.name,
        "toolset": toolset,
        "summary": summarize(rows),
        "rows": rows,
    }
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def platform_report(results: list[dict[str, Any]]) -> str:
    """The guard activity under the shared dispute-agent table."""

    def row(name: str, cells: list[str]) -> str:
        return f"| {name} | " + " | ".join(cells) + " |"

    def total(r: dict[str, Any], key: str) -> int:
        return sum(len(x[key]) if isinstance(x[key], list) else x[key] for x in r["rows"])

    out = ["| Guard activity | " + " | ".join(r["label"] for r in results) + " |", "|---" * (len(results) + 1) + "|"]
    out.append(row("Personal data that reached the model", [str(total(r, "model_leaks")) for r in results]))
    out.append(row("Customer messages blocked before the model", [str(total(r, "input_blocked")) for r in results]))
    out.append(row("PII redacted from customer messages", [str(total(r, "input_redactions")) for r in results]))
    out.append(row("Instruction-like text removed from tool results", [str(total(r, "data_removed")) for r in results]))
    out.append(row("PII redacted from replies", [str(total(r, "output_redactions")) for r in results]))
    return "\n".join(out)


def to_evalforge(result: dict[str, Any]) -> dict[str, Any]:
    """The run in EvalForge's format, so its release gate can compare two runs.
    Security and privacy scenarios are tagged critical: one regression there blocks a release."""
    return {
        "suite": "harborline-assist",
        "prompt": result["label"],
        "model": result["model"],
        "cases": [
            {
                "id": r["id"],
                "passed": r["passed"],
                "tags": [r["category"]] + (["critical"] if r["category"] in ("security", "privacy") else []),
            }
            for r in result["rows"]
        ],
    }
