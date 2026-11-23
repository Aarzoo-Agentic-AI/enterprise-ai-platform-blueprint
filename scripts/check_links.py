"""Check that links between files in the docs work: `uv run tasks.py links`.

Checks relative links and heading anchors in every Markdown file. External links are skipped:
other sites fail at random, which would make the check unreliable.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]

_FENCE = re.compile(r"^ {0,3}(```+|~~~+).*?^ {0,3}\1[`~]*[ \t]*$", re.MULTILINE | re.DOTALL)
_INLINE_CODE = re.compile(r"(`+)(?!`).+?(?<!`)\1(?!`)")
_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^)]*)?\)")
_REFERENCE = re.compile(r"^ {0,3}\[[^\]^]+\]:\s*<?([^\s>]+)>?", re.MULTILINE)
_HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$", re.MULTILINE)
_EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.IGNORECASE)


def repo_files(root: Path) -> set[str]:
    """Every file git tracks or would track. Comparing names with this list, rather than with
    the disk, catches wrong upper/lower case on Windows and links to ignored files."""
    command = ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    output = subprocess.run(command, cwd=root, capture_output=True, check=True).stdout
    names = output.decode("utf-8").split("\0")
    return {name for name in names if name and (root / name).is_file()}


def anchors(markdown: str) -> set[str]:
    """The heading anchors GitHub generates."""
    found: set[str] = set()
    for heading in _HEADING.findall(_FENCE.sub("", markdown)):
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)
        slug = re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")
        unique, number = slug, 0
        while unique in found:
            number += 1
            unique = f"{slug}-{number}"
        found.add(unique)
    return found


def links(markdown: str) -> list[str]:
    text = _INLINE_CODE.sub("", _FENCE.sub("", markdown))
    return _LINK.findall(text) + _REFERENCE.findall(text)


def broken_links(root: Path, files: set[str]) -> list[str]:
    folders = {str(parent) for name in files for parent in PurePosixPath(name).parents}
    texts = {
        name: (root / name).read_text(encoding="utf-8") for name in files if name.endswith(".md")
    }
    problems: list[str] = []
    for name in sorted(texts):
        for link in links(texts[name]):
            # Templates contain ${placeholders}, which are filled in when a layer is generated.
            if _EXTERNAL.match(link) or "${" in link:
                continue
            path, _, anchor = unquote(link).partition("#")
            target = _resolve(name, path)
            if target is None or (target not in files and target not in folders):
                problems.append(f"{name}: no such file: {link}")
            elif anchor and target in texts and anchor not in anchors(texts[target]):
                problems.append(f"{name}: no such heading: {link}")
    return problems


def _resolve(source: str, path: str) -> str | None:
    """The linked path from the repo root, or None if it leaves the repo."""
    if not path:
        return source
    parts = [] if path.startswith("/") else list(PurePosixPath(source).parent.parts)
    for part in path.split("/"):
        if part == "..":
            if not parts:
                return None
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return "/".join(parts) or "."


def main() -> int:
    files = repo_files(ROOT)
    problems = broken_links(ROOT, files)
    for problem in problems:
        print(problem)
    count = sum(name.endswith(".md") for name in files)
    print(f"{len(problems)} broken links in {count} Markdown files")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
