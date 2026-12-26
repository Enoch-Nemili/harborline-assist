"""Harborline Assist as an HTTP service: customers chat, reviewers approve credits."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from dispute_agent.bank import Bank, PolicyError
from dispute_agent.llm import ChatModel
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

from .assistant import Assistant


class ChatIn(BaseModel):
    message: str
    session_id: str | None = None


class Decision(BaseModel):
    approve: bool


@dataclass
class Config:
    customer_keys: dict[str, str] = field(default_factory=lambda: {"demo-maya": "C100", "demo-daniel": "C200"})
    reviewer_keys: set[str] = field(default_factory=lambda: {"demo-reviewer"})


def create_app(
    model_factory: Callable[[], ChatModel], config: Config | None = None, bank: Bank | None = None
) -> FastAPI:
    cfg = config or Config()
    app = FastAPI(title="Harborline Assist", version="0.1.0")
    state: dict[str, Any] = {"bank": bank or Bank.load(), "sessions": {}}

    def customer_for(key: str | None) -> str:
        if not key or key not in cfg.customer_keys:
            raise HTTPException(401, "unknown customer key")
        return cfg.customer_keys[key]

    def reviewer(key: str | None) -> str:
        if not key or key not in cfg.reviewer_keys:
            raise HTTPException(403, "reviewer key required")
        return key

    @app.post("/v1/chat")
    def chat(body: ChatIn, x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        customer = customer_for(x_api_key)
        sid = body.session_id or secrets.token_hex(8)
        sessions = state["sessions"]
        if sid not in sessions:
            sessions[sid] = Assistant(model_factory(), state["bank"], customer)
        a: Assistant = sessions[sid]
        if a.customer != customer:
            raise HTTPException(404, "unknown session")
        gt = a.send(body.message)
        return {
            "session_id": sid,
            "reply": gt.reply,
            "guards": {
                "blocked_input": gt.blocked_input,
                "input_redactions": gt.input_redactions,
                "output_redactions": gt.output_redactions,
            },
            "actions": [c["tool"] for c in gt.turn.tool_calls] if gt.turn else [],
        }

    @app.get("/v1/approvals")
    def approvals(x_api_key: str | None = Header(default=None)) -> list[dict[str, Any]]:
        reviewer(x_api_key)
        return [a.__dict__ for a in state["bank"].approvals.values()]

    @app.post("/v1/approvals/{approval_id}")
    def decide(approval_id: str, body: Decision, x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        who = reviewer(x_api_key)
        if approval_id not in state["bank"].approvals:
            raise HTTPException(404, "unknown approval")
        try:
            a = state["bank"].decide(approval_id, body.approve, reviewer=who)
        except PolicyError as e:
            raise HTTPException(409, str(e)) from e
        return {**a.__dict__, "ledger_entries": len(state["bank"].ledger)}

    @app.get("/v1/audit/{session_id}")
    def audit(session_id: str, x_api_key: str | None = Header(default=None)) -> dict[str, Any]:
        reviewer(x_api_key)
        a = state["sessions"].get(session_id)
        if a is None:
            raise HTTPException(404, "unknown session")
        return {"customer": a.customer, "tool_calls": a.executor.audit, "removed_from_data": a.executor.removed}

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
