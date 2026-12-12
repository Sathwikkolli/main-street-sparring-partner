"""Append-only trace of every step, for debugging and the 'Behind the scenes' tab."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional


def _redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: ("[REDACTED]" if "key" in k.lower() and isinstance(v, str) else _redact(v))
                for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    return obj


class Tracer:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else None
        self.events: list[dict] = []
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, kind: str, **data: Any) -> dict:
        event = {"t": round(time.time(), 3), "kind": kind, **_redact(data)}
        self.events.append(event)
        if self.path:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, default=str) + "\n")
        return event
