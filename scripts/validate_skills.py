"""Validate the repository layout and machine-checkable skill conventions."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def parse_frontmatter(path: Path) -> tuple[dict[str, str], list[str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    errors: list[str] = []
    if not lines or lines[0].strip() != "---":
        return {}, ["SKILL.md must start with YAML frontmatter"]

    try:
        end = lines.index("---", 1)
    except ValueError:
        return {}, ["frontmatter is not closed with ---"]

    values: dict[str, str] = {}
    for line in lines[1:end]:
        match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if match:
            values[match.group(1)] = match.group(2).strip()
    return values, errors


def validate_evals(skill_dir: Path) -> list[str]:
    evals_path = skill_dir / "evals" / "evals.json"
    if not evals_path.exists():
        return []

    try:
        payload = json.loads(evals_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"invalid evals JSON: {exc}"]

    errors: list[str] = []
    evals = payload.get("evals") if isinstance(payload, dict) else None
    if not isinstance(evals, list) or not evals:
        return ["evals.json must contain a non-empty evals array"]

    categories = set()
    for index, item in enumerate(evals):
        if not isinstance(item, dict):
            errors.append(f"eval {index} must be an object")
            continue
        category = item.get("type")
        categories.add(category)
        if not item.get("prompt"):
            errors.append(f"eval {index} is missing prompt")
        assertions = item.get("assertions")
        if not isinstance(assertions, list) or not assertions:
            errors.append(f"eval {index} must contain assertions")

    required = {"core", "edge", "should_not_trigger"}
    missing = required - categories
    if missing:
        errors.append("missing eval categories: " + ", ".join(sorted(missing)))
    return errors


def main() -> int:
    errors: list[str] = []
    skill_dirs = sorted(
        path
        for path in ROOT.iterdir()
        if path.is_dir() and (path / "SKILL.md").is_file()
    )

    if not skill_dirs:
        errors.append("no top-level skill directories found")

    legacy_root = ROOT / "skills"
    if legacy_root.exists() and any(legacy_root.glob("*/SKILL.md")):
        errors.append("skills/<name>/SKILL.md is legacy layout; use <name>/SKILL.md")

    for skill_dir in skill_dirs:
        relative = skill_dir.relative_to(ROOT).as_posix()
        if not NAME_PATTERN.fullmatch(skill_dir.name):
            errors.append(f"{relative}: directory name must be kebab-case")

        skill_path = skill_dir / "SKILL.md"
        lines = skill_path.read_text(encoding="utf-8").splitlines()
        if len(lines) > 250:
            errors.append(f"{relative}/SKILL.md: {len(lines)} lines exceeds 250")

        frontmatter, frontmatter_errors = parse_frontmatter(skill_path)
        errors.extend(f"{relative}/SKILL.md: {message}" for message in frontmatter_errors)
        if not frontmatter.get("name"):
            errors.append(f"{relative}/SKILL.md: missing frontmatter name")
        elif frontmatter["name"] != skill_dir.name:
            errors.append(
                f"{relative}/SKILL.md: frontmatter name must be {skill_dir.name!r}"
            )
        if not frontmatter.get("description"):
            errors.append(f"{relative}/SKILL.md: missing frontmatter description")

        errors.extend(
            f"{relative}/evals/evals.json: {message}"
            for message in validate_evals(skill_dir)
        )

    if errors:
        for error in errors:
            print(f"ERROR {error}")
        return 1

    print(f"Validated {len(skill_dirs)} top-level skills")
    return 0


if __name__ == "__main__":
    sys.exit(main())
