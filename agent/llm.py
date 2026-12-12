"""Structured Claude calls: force a single tool whose schema is a Pydantic model."""
from __future__ import annotations

import time
from typing import Type, TypeVar

from pydantic import BaseModel, ValidationError

from .trace import Tracer

T = TypeVar("T", bound=BaseModel)


class LLM:
    def __init__(self, client, tracer: Tracer) -> None:
        self.client, self.tracer = client, tracer

    def structured(self, model: str, system: str, user: str, schema: Type[T],
                   phase: str = "", max_tokens: int = 3000) -> T:
        tool = {"name": "respond", "description": f"Return the {schema.__name__}.",
                "input_schema": schema.model_json_schema()}
        prompt = user
        last_err = None
        for attempt in (1, 2):
            t0 = time.monotonic()
            # Forced tool_choice isn't supported on every model, so we instruct + validate instead.
            resp = self.client.messages.create(
                model=model, max_tokens=max_tokens,
                system=f"{system}\n\nAlways reply by calling the `respond` tool exactly once. Do not reply in text.",
                messages=[{"role": "user", "content": prompt}],
                tools=[tool], tool_choice={"type": "auto"})
            block = next((b for b in resp.content if getattr(b, "type", "") == "tool_use"), None)
            usage = getattr(resp, "usage", None)
            self.tracer.log("llm_call", phase=phase, model=model, attempt=attempt,
                            ms=int((time.monotonic() - t0) * 1000),
                            in_tokens=getattr(usage, "input_tokens", None),
                            out_tokens=getattr(usage, "output_tokens", None),
                            output=block.input if block else None)
            try:
                if block is None:
                    raise ValueError("no tool_use block in response")
                return schema.model_validate(block.input)
            except (ValidationError, ValueError) as e:
                last_err = e
                self.tracer.log("validation_error", phase=phase, attempt=attempt, error=str(e)[:500])
                prompt = f"{user}\n\nYour previous output was invalid:\n{e}\nReturn valid output."
        raise RuntimeError(f"{phase}: invalid structured output after retry: {last_err}")
