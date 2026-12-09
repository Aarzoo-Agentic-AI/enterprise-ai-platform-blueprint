"""The root README quotes the governance disclaimer word for word, and each mapping links it."""

from pathlib import Path

GOVERNANCE = Path(__file__).parents[1]


def test_the_root_readme_quotes_the_disclaimer() -> None:
    governance = (GOVERNANCE / "README.md").read_text(encoding="utf-8")
    disclaimer = governance.split("## Disclaimer\n", 1)[1].strip()
    root = (GOVERNANCE.parent / "README.md").read_text(encoding="utf-8")
    assert f"> {disclaimer}\n" in root


def test_each_governance_page_links_the_disclaimer() -> None:
    for page in ("owasp-llm-top-10.md", "nist-ai-rmf.md", "threat-model.md"):
        text = (GOVERNANCE / page).read_text(encoding="utf-8")
        assert "](README.md#disclaimer)" in text, page
