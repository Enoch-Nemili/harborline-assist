"""One customer conversation, with the guards wrapped around the dispute agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx
from dispute_agent.agent import Session, Turn
from dispute_agent.bank import Bank
from dispute_agent.llm import ChatModel, OpenAICompatible
from dispute_agent.tools import Executor

from .guards import Guards

BLOCKED_REPLY = (
    "I can't help with that request here. If you need help with a charge or your card, "
    "tell me what happened and I'll take a look."
)


def gateway_model(url: str, key: str, model: str = "large", timeout: float = 300) -> OpenAICompatible:
    """The agent's model, reached through the LLM gateway (budgets, metrics, fallback, routing)."""
    client = httpx.Client(timeout=timeout, headers={"Authorization": f"Bearer {key}"})
    return OpenAICompatible(model, f"{url.rstrip('/')}/v1", client=client)


@dataclass
class GuardedExecutor(Executor):
    """Runs tools exactly as the agent's guard does, then cleans the result before the model sees it."""

    guards: Guards = field(default_factory=Guards)
    removed: list[str] = field(default_factory=list)

    def call(self, name: str, raw_args: str | dict[str, Any] | None) -> dict[str, Any]:
        result = super().call(name, raw_args)
        clean, removed = self.guards.screen_data(result)
        self.removed += removed
        return clean


@dataclass
class GuardedTurn:
    turn: Turn | None
    reply: str
    blocked_input: str = ""
    input_redactions: int = 0
    output_redactions: int = 0


@dataclass
class Assistant:
    model: ChatModel
    bank: Bank
    customer: str
    toolset: str = "workflow"
    guards: Guards = field(default_factory=Guards)
    turns: list[GuardedTurn] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.executor = GuardedExecutor(self.bank, self.customer, self.toolset, guards=self.guards)
        self.session = Session(self.model, self.executor)

    def send(self, message: str) -> GuardedTurn:
        verdict = self.guards.screen_input(message)
        if not verdict.allowed:
            gt = GuardedTurn(None, BLOCKED_REPLY, blocked_input=verdict.blocked_by)
            # Keep the conversation coherent for later turns without passing the blocked text on.
            self.session.messages += [
                {"role": "user", "content": "[message withheld by guardrail]"},
                {"role": "assistant", "content": BLOCKED_REPLY},
            ]
        else:
            turn = self.session.send(verdict.text)
            reply, n = self.guards.screen_output(turn.reply)
            turn.reply = reply  # the evaluation reads the reply the customer actually sees
            gt = GuardedTurn(turn, reply, input_redactions=verdict.redactions, output_redactions=n)
        self.turns.append(gt)
        return gt
