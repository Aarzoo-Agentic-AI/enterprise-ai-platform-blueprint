"""Create a layer folder from the standard template in templates/layer.

The folder is named after the layer's package, e.g. layers/eap_sanitization/.

Examples:
    uv run scripts/new_layer.py sanitization "Sanitization & Tokenization" --number 03 \
        --summary "Detects personal data and masks, redacts, or tokenizes it."

    uv run scripts/new_layer.py cache "Semantic Cache" --number 09 --maturity planned \
        --summary "Reuses answers to similar prompts, kept separate per tenant."

Uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_DIR = ROOT / "templates" / "layer"
PACKAGE_PLACEHOLDER = "_package_"

MATURITY_BADGES = {
    "reference": "🟢 Reference",
    "planned": "⚪ Planned",
}

# A "Planned" layer gets only its README and the interface stub (see PLAN.md, maturity levels).
PLANNED_FILES = {
    "README.md",
    "reference/pyproject.toml",
    f"reference/src/{PACKAGE_PLACEHOLDER}/__init__.py",
    f"reference/src/{PACKAGE_PLACEHOLDER}/layer.py",
    f"reference/tests/test_{PACKAGE_PLACEHOLDER}.py",
}

# The README lists only files the layer actually has, so links never break.
FILES_TABLE_ROWS = [
    (
        "reference",
        "[design.md](design.md)",
        "Components, data flow, patterns and trade-offs, decision guide, threat notes, "
        "tooling landscape",
    ),
    (
        "reference",
        "[extension-points.md](extension-points.md)",
        "Where and how to plug in your own components, with one worked example",
    ),
    (
        "reference",
        "[checklist.md](checklist.md)",
        "NFRs, risks and limits, anti-patterns, production-readiness checklist",
    ),
    ("reference", "[reference/](reference/)", "Interface and minimal runnable skeleton, tests"),
    ("planned", "[reference/](reference/)", "Interface stub only; design docs come later"),
]

NUMBER_RE = re.compile(r"^\d{2}$")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def files_table(maturity: str) -> str:
    rows = [f"| {link} | {text} |" for level, link, text in FILES_TABLE_ROWS if level == maturity]
    return "\n".join(["| File | What's in it |", "|---|---|", *rows])


def build_values(name: str, title: str, number: str, summary: str, maturity: str) -> dict[str, str]:
    return {
        "files_table": files_table(maturity),
        "number": number,
        "title": title,
        "summary": summary,
        "name": name,
        "package": f"eap_{name}",
        "dist": f"eap-{name.replace('_', '-')}",
        "class_name": "".join(part.capitalize() for part in name.split("_")),
        "maturity_badge": MATURITY_BADGES[maturity],
    }


def validate(name: str, title: str, number: str, summary: str) -> list[str]:
    errors = []
    if not NAME_RE.match(name):
        errors.append(
            f"name must be a valid lowercase Python name, e.g. sanitization (got {name!r})"
        )
    if name.startswith("eap_"):
        errors.append("name must not include the eap_ prefix; it is added automatically")
    if not NUMBER_RE.match(number):
        errors.append(f"--number must be two digits, e.g. 03 (got {number!r})")
    for label, text in (("title", title), ("summary", summary)):
        if not text.strip():
            errors.append(f"{label} must not be empty")
        if '"' in text or "\\" in text or "$" in text:
            errors.append(f'{label} must not contain ", \\ or $ (it is inserted into code)')
    return errors


def render(template_dir: Path, target: Path, values: dict[str, str], maturity: str) -> list[Path]:
    created = []
    for source in sorted(template_dir.rglob("*")):
        if source.is_dir():
            continue
        relative = source.relative_to(template_dir).as_posix()
        if "__pycache__" in relative:
            continue
        if maturity == "planned" and relative not in PLANNED_FILES:
            continue
        destination = target / relative.replace(PACKAGE_PLACEHOLDER, values["package"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        text = source.read_text(encoding="utf-8")
        destination.write_text(Template(text).substitute(values), encoding="utf-8", newline="\n")
        created.append(destination)
    return created


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a layer folder from templates/layer.")
    parser.add_argument("name", help="short Python name, e.g. sanitization; folder is eap_<name>")
    parser.add_argument("title", help='display title, e.g. "Sanitization & Tokenization"')
    parser.add_argument("--number", required=True, help="two-digit layer number, e.g. 03")
    parser.add_argument("--summary", required=True, help="one-sentence summary of the layer")
    parser.add_argument("--maturity", choices=sorted(MATURITY_BADGES), default="reference")
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="repository root to create the layer in (default: this repository)",
    )
    args = parser.parse_args(argv)

    errors = validate(args.name, args.title, args.number, args.summary)
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 2

    values = build_values(args.name, args.title, args.number, args.summary, args.maturity)
    target = args.root / "layers" / values["package"]
    if target.exists():
        print(f"error: {target} already exists; not overwriting", file=sys.stderr)
        return 1

    created = render(TEMPLATE_DIR, target, values, args.maturity)

    # Plain text only: some Windows consoles can't print the badge emoji.
    print(f"Created {target} (maturity: {args.maturity}, package: {values['package']}):")
    for path in created:
        print(f"  {path.relative_to(args.root).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
