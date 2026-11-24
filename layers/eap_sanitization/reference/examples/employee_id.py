"""Worked example: a custom detector for your own identifiers. See extension-points.md."""

from __future__ import annotations

import re

from eap_sanitization import Span


class EmployeeIdDetector:
    pattern = re.compile(r"\bEMP-[0-9]{6}\b")

    async def detect(self, text: str) -> list[Span]:
        return [
            Span(start=m.start(), end=m.end(), label="EMPLOYEE_ID")
            for m in self.pattern.finditer(text)
        ]
