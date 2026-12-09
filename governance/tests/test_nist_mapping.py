"""The NIST mapping lists every AI RMF 1.0 category once, in order, under its function."""

import re
from pathlib import Path

GOVERNANCE = Path(__file__).parents[1]
MAPPING = (GOVERNANCE / "nist-ai-rmf.md").read_text(encoding="utf-8")

# AI RMF 1.0, from https://airc.nist.gov/airmf-resources/airmf/5-sec-core/ (checked 2026-12-08).
CATEGORIES = {"GOVERN": 6, "MAP": 5, "MEASURE": 4, "MANAGE": 4}
COVERAGE = {"Evidence here", "Helps", "Organizational"}
ROW = re.compile(r"^\| ([A-Z]+) (\d) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$", re.MULTILINE)


def test_every_category_is_listed_once_in_order_under_its_function() -> None:
    sections = re.split(r"^## ", MAPPING, flags=re.MULTILINE)
    for function, count in CATEGORIES.items():
        (section,) = [s for s in sections if s.startswith(function.title() + "\n")]
        found = [(name, int(number)) for name, number, *_ in ROW.findall(section)]
        assert found == [(function, n) for n in range(1, count + 1)], function


def test_each_row_has_a_known_coverage_and_says_something() -> None:
    rows = ROW.findall(MAPPING)
    assert len(rows) == sum(CATEGORIES.values())
    for name, number, short, helps, coverage in rows:
        assert coverage.strip() in COVERAGE, (name, number)
        assert short.strip()
        if coverage.strip() == "Evidence here":
            assert "](" in helps, (name, number)  # evidence is something to link to
