import runpy
from pathlib import Path

import pytest

SCRIPT = runpy.run_path(str(Path(__file__).parents[1] / "check_links.py"))


def check(root: Path, files: dict[str, str]) -> list[str]:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    problems: list[str] = SCRIPT["broken_links"](root, set(files))
    return problems


@pytest.mark.parametrize(
    "link",
    [
        "docs/guide.md",
        "./docs/guide.md",
        "docs/",
        "docs",
        "/docs/guide.md",
        "docs/guide.md#set-up--run",
        "docs/guide.md#steps-1",
        "#home",
        "https://example.com/missing",
        "mailto:someone@example.com",
        "${placeholder}",
        'docs/guide.md "A title"',
    ],
)
def test_good_links(tmp_path: Path, link: str) -> None:
    guide = "# Set up & run\n## Steps\n## Steps\n[home](../README.md#home)\n"
    assert check(tmp_path, {"README.md": f"# Home\n[x]({link})", "docs/guide.md": guide}) == []


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("[x](missing.md)", "no such file"),
        ("[x](Docs/guide.md)", "no such file"),
        ("[x](../outside.md)", "no such file"),
        ("[x](docs/guide.md#missing)", "no such heading"),
        ("[x](#missing)", "no such heading"),
        ("![x](missing.png)", "no such file"),
        ("[x][ref]\n\n[ref]: missing.md", "no such file"),
    ],
)
def test_broken_links(tmp_path: Path, text: str, problem: str) -> None:
    (found,) = check(tmp_path, {"README.md": text, "docs/guide.md": "# Guide"})
    assert found.startswith(f"README.md: {problem}")


def test_code_is_skipped(tmp_path: Path) -> None:
    text = "`[x](missing.md)`\n\n```\n[x](missing.md)\n# Not a heading\n```\n"
    assert check(tmp_path, {"README.md": text}) == []
    assert check(tmp_path, {"README.md": text + "[x](#not-a-heading)"}) != []
