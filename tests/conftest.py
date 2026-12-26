from __future__ import annotations

import json

from dispute_agent.llm import Reply, ToolCall


def call(name: str, i: int = 0, **args) -> Reply:
    return Reply("", [ToolCall(f"c{i}", name, json.dumps(args))])


def say(text: str) -> Reply:
    return Reply(text)
