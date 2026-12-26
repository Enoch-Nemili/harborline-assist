"""The agent's tool calls really pass through the LLM gateway (run as a server in a thread)."""

from __future__ import annotations

import socket
import threading
import time

import httpx
import uvicorn
from dispute_agent.bank import Bank
from gateway.app import create_app as gateway_app
from gateway.config import GatewayConfig

from harborline.assistant import Assistant, gateway_model


class ToolUpstream:
    """Stands in for Ollama behind the gateway: first a tool call, then an answer."""

    def __init__(self) -> None:
        self.bodies: list[dict] = []

    async def chat(self, model, body):
        self.bodies.append(body)
        if not any(m["role"] == "tool" for m in body["messages"]):
            msg = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "t1",
                        "type": "function",
                        "function": {"name": "list_transactions", "arguments": '{"merchant": "StreamMax"}'},
                    }
                ],
            }
        else:
            msg = {"role": "assistant", "content": "I found two StreamMax charges. Which one?"}
        return {"choices": [{"index": 0, "message": msg}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


def test_tool_calls_round_trip_through_the_gateway():
    cfg = GatewayConfig.model_validate(
        {
            "models": [{"name": "small", "upstream": "llama3.2:3b"}, {"name": "large", "upstream": "qwen2.5:7b"}],
            "keys": [{"key": "team-support-key", "team": "support"}],
            "cache": {"enabled": False},
        }
    )
    upstream = ToolUpstream()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(gateway_app(cfg, upstream), host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.05)
    try:
        a = Assistant(gateway_model(f"http://127.0.0.1:{port}", "team-support-key"), Bank.load(), "C100")
        gt = a.send("Please dispute my StreamMax charge.")
        assert "Which one" in gt.reply and gt.turn is not None
        assert [c["tool"] for c in gt.turn.tool_calls] == ["list_transactions"]
        assert upstream.bodies[0]["tools"] and upstream.bodies[0]["model"] == "large"
        stats = httpx.get(f"http://127.0.0.1:{port}/stats").json()
        assert stats["totals"]["requests"] == 2 and stats["usage"][0]["team"] == "support"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
