"""Approval by a person: the call waits for an `Approver` the application gives.

The approver sees the call itself, never a summary by the model. Real values are shown only
to the user the call is for; anyone else sees placeholders. An answer is for one pending call,
by its ID, and the call that runs is the one that was shown. No answer in time is no, and so is
an approver that fails or isn't there.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, NamedTuple, Protocol

from eap_tool_gateway.config import RiskClass


@dataclass(frozen=True)
class PendingCall:
    approval_id: str
    tenant_id: str
    requester: str
    """The principal the call is for: the user, who may see the real values."""
    request_id: str
    run_id: str
    tool: str
    server: str
    risk: RiskClass
    second_person: bool
    """True if the requester can't approve this call themself."""
    _shown: dict[str, Any] = field(repr=False)
    _received: dict[str, Any] = field(repr=False)

    def arguments_for(self, person_id: str) -> dict[str, Any]:
        """The arguments to show this person: as the tool will receive them for the user
        the call is for, and with placeholders for anyone else."""
        chosen = self._received if person_id == self.requester else self._shown
        return copy.deepcopy(chosen)


class Answer(NamedTuple):
    approval_id: str
    approved: bool
    approver_id: str


class Approver(Protocol):
    async def ask(self, pending: PendingCall) -> Answer:
        """Ask a person, through the application, and return their answer. The gateway stops
        waiting after `timeout_s`; answer no when there's no one to ask."""
        ...
