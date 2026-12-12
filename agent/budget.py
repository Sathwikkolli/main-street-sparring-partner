"""Hard limits on the research agent, enforced by code."""
from __future__ import annotations

import threading
import time
from typing import Callable


class Budget:
    def __init__(self, max_tavily: int = 10, max_seconds: float = 75, max_turns: int = 12,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.max_tavily, self.max_seconds, self.max_turns = max_tavily, max_seconds, max_turns
        self.clock = clock
        self.start = clock()
        self.tavily_used = 0
        self.turns = 0
        self._lock = threading.Lock()

    def elapsed(self) -> float:
        return self.clock() - self.start

    def try_tavily(self) -> bool:
        """Reserve one Tavily call. False means the budget refused it. Thread-safe."""
        with self._lock:
            if self.tavily_used >= self.max_tavily or self.elapsed() >= self.max_seconds:
                return False
            self.tavily_used += 1
            return True

    def tick_turn(self) -> None:
        self.turns += 1

    def exhausted(self) -> bool:
        return (self.tavily_used >= self.max_tavily or self.elapsed() >= self.max_seconds
                or self.turns >= self.max_turns)

    def status(self) -> dict:
        return {"tavily_used": self.tavily_used, "max_tavily": self.max_tavily,
                "seconds": round(self.elapsed(), 1), "max_seconds": self.max_seconds,
                "turns": self.turns, "max_turns": self.max_turns}
