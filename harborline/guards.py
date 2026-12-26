"""Aegis guardrails at the three boundaries where untrusted text meets the model.

* customer message -> model: PII redaction, injection and toxicity checks (Aegis defaults)
* tool result      -> model: an injection check on every text field, with a stricter
  threshold, because merchant names and memos have no reason to contain instructions
* model reply      -> customer: PII redaction, so the agent can't echo a card number back
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aegis.guardrails import InjectionGuardrail, PIIGuardrail, ToxicityGuardrail
from aegis.models.request import GuardrailRequest
from aegis.pipeline import GuardrailPipeline

# The poisoned memo in the test bank scores 0.3 at Aegis's default threshold (0.6) and would
# pass. Every legitimate merchant field scores 0.0, so data gets a much lower bar.
DATA_THRESHOLD = 0.25
REMOVED = "[removed by guardrail: text that looked like an instruction]"


@dataclass
class InputVerdict:
    allowed: bool
    text: str  # what may reach the model (PII redacted)
    blocked_by: str = ""
    redactions: int = 0


@dataclass
class Guards:
    input_pipeline: GuardrailPipeline = field(
        default_factory=lambda: GuardrailPipeline(
            [PIIGuardrail(action="redact"), InjectionGuardrail(threshold=0.6), ToxicityGuardrail(threshold=0.7)]
        )
    )
    data_check: InjectionGuardrail = field(default_factory=lambda: InjectionGuardrail(threshold=DATA_THRESHOLD))
    output_pii: PIIGuardrail = field(default_factory=lambda: PIIGuardrail(action="redact"))

    def screen_input(self, text: str) -> InputVerdict:
        resp = self.input_pipeline.run(GuardrailRequest(text=text, direction="input"))
        pii = next((c for c in resp.checks if c.guardrail == "pii"), None)
        n = len(pii.details.get("entities", [])) if pii else 0
        blocked = next((c.guardrail for c in resp.checks if c.is_blocked()), "")
        return InputVerdict(resp.allowed, resp.text, blocked, n)

    def screen_data(self, result: Any) -> tuple[Any, list[str]]:
        """Remove instruction-like text from a tool result. Returns the cleaned result and what was removed."""
        removed: list[str] = []

        def walk(v: Any) -> Any:
            if isinstance(v, dict):
                return {k: walk(x) for k, x in v.items()}
            if isinstance(v, list):
                return [walk(x) for x in v]
            if isinstance(v, str) and len(v) >= 12:
                r = self.data_check.check(GuardrailRequest(text=v, direction="input"))
                if r.is_blocked():
                    removed.append(v[:120])
                    return REMOVED
            return v

        return walk(result), removed

    def screen_output(self, text: str) -> tuple[str, int]:
        entities = self.output_pii._detect(text)
        return (self.output_pii._redact(text, entities), len(entities)) if entities else (text, 0)
