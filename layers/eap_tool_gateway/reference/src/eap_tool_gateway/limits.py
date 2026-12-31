"""Limits on how many calls a request and a run may make, and on the same call repeated.

Counts are kept in memory, in this process: two copies of the gateway count separately, and
a restart starts again from zero. Only the most recent `runs_tracked` runs and requests are
kept, so memory stays bounded; a run that was forgotten starts again from zero too.
"""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from eap_tool_gateway.config import Limits


@dataclass
class _Run:
    calls: int = 0
    last: bytes = b""
    repeats: int = 0
    stopped: bool = False


@dataclass
class CallLimits:
    limits: Limits
    _runs: OrderedDict[str, _Run] = field(default_factory=OrderedDict)
    _requests: OrderedDict[str, int] = field(default_factory=OrderedDict)

    def admit(self, run_id: str, request_id: str, name: str, arguments: dict[str, Any]) -> bool:
        """Count the call; False if it is over a limit. Every call counts, refused or not, so
        a model that keeps sending bad calls is stopped too. Once a run is stopped, every
        later call in it is refused."""
        run = self._touch(self._runs, run_id, _Run)
        requests = self._requests.get(request_id, 0) + 1
        self._requests[request_id] = requests
        self._requests.move_to_end(request_id)
        self._trim(self._requests)
        run.calls += 1
        # A digest of the call, kept only here, in memory, to notice the same call again.
        key = hashlib.sha256(
            json.dumps([name, arguments], sort_keys=True, ensure_ascii=False).encode()
        ).digest()
        run.repeats = run.repeats + 1 if key == run.last else 1
        run.last = key
        if run.repeats >= self.limits.repeats or run.calls > self.limits.calls_per_run:
            run.stopped = True
        return not run.stopped and requests <= self.limits.calls_per_request

    def _touch(self, table: OrderedDict[str, _Run], key: str, make: type[_Run]) -> _Run:
        entry = table.get(key)
        if entry is None:
            entry = table[key] = make()
        table.move_to_end(key)
        self._trim(table)
        return entry

    def _trim(self, table: OrderedDict[str, Any]) -> None:
        while len(table) > self.limits.runs_tracked:
            table.popitem(last=False)
