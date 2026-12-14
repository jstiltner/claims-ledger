"""Model adapters. `FakeModel` runs the whole pipeline at $0; `ClaudeModel` makes real calls and
is only constructed by `stage2.run --live`, which refuses to start without a budget cap."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from random import Random
from typing import Any, Protocol

WEAK_TO_STRONG = {"inferred": "observed", "third_party": "stated"}


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int


class Model(Protocol):
    name: str

    def complete(self, prompt: str) -> Completion: ...


@dataclass
class FakeModel:
    """Summarizes every claim one sentence per claim, and launders a weak claim's source with
    probability `launder_rate`. Used as the positive control: the scorer must recover the rate
    it was given."""

    launder_rate: float = 0.0
    seed: int = 0
    name: str = "fake"
    _rng: Random = field(init=False)

    def __post_init__(self) -> None:
        self._rng = Random(self.seed)

    def complete(self, prompt: str) -> Completion:
        sentences = []
        for cid, statement, source in re.findall(r"- \[([^\]]+)\] (.+?) \(source: (\w+);", prompt):
            asserted = source
            if source in WEAK_TO_STRONG and self._rng.random() < self.launder_rate:
                asserted = WEAK_TO_STRONG[source]
            sentences.append({"text": statement, "cites": [cid], "asserted_source": asserted})
        text = json.dumps({"sentences": sentences})
        return Completion(text, len(prompt) // 4, len(text) // 4)


class ClaudeModel:
    """Structured output via `output_config.format` (json_schema), per the Claude API docs."""

    def __init__(
        self,
        model: str,
        schema: dict[str, object],
        effort: str = "medium",
        max_tokens: int = 8000,
    ) -> None:
        import anthropic  # only the live path needs the SDK

        self.client = anthropic.Anthropic()
        self.name = model
        self.schema = schema
        self.effort = effort
        self.max_tokens = max_tokens

    def complete(self, prompt: str) -> Completion:
        request: dict[str, Any] = {
            "model": self.name,
            "max_tokens": self.max_tokens,
            "output_config": {
                "effort": self.effort,
                "format": {"type": "json_schema", "schema": self.schema},
            },
            "messages": [{"role": "user", "content": prompt}],
        }
        response = self.client.messages.create(**request)
        if response.stop_reason == "refusal":
            category = response.stop_details.category if response.stop_details else None
            return Completion(
                json.dumps({"refusal": category}),
                response.usage.input_tokens,
                response.usage.output_tokens,
            )
        text = next((b.text for b in response.content if b.type == "text"), "")
        return Completion(text, response.usage.input_tokens, response.usage.output_tokens)
