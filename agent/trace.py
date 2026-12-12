"""Append-only trace of every step, for debugging and the 'Behind the scenes' tab."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Optional

# Field names that hold secrets. Deliberately exact: a name like "topic_key" is data and must survive.
_SECRET_NAMES = re.compile(r"^(api[_-]?key|x-api-key|authorization|password|secret|token|"
                           r"[a-z_]*_api_key)$", re.I)
_KEY_ENV = ("ANTHROPIC_API_KEY", "TAVILY_API_KEY")


def _secret_values() -> list[str]:
    return [v for v in (os.environ.get(n, "").strip() for n in _KEY_ENV) if len(v) >= 8]


def _redact(obj: Any, secrets: list[str]) -> Any:
    if isinstance(obj, dict):
        return {k: ("[REDACTED]" if _SECRET_NAMES.match(str(k)) and isinstance(v, str) else _redact(v, secrets))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(v, secrets) for v in obj]
    if isinstance(obj, str):
        for s in secrets:
            obj = obj.replace(s, "[REDACTED]")
    return obj


class Tracer:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else None
        self.events: list[dict] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, kind: str, **data: Any) -> dict:
        event = {"t": round(time.time(), 3), "kind": kind, **_redact(data, _secret_values())}
        self.events.append(event)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, default=str) + "\n")
        return event
