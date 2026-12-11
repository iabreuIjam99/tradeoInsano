"""Flatten and index the vendored ml4t/skills repository.

Usage:
    python scripts/install_ml4t_skills.py --source vendor/ml4t-skills --target skills
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import yaml

REQUIRED_FIELDS = ("name", "description", "when_to_use")


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Split a SKILL.md into its YAML frontmatter and body."""
    if not text.startswith("---"):
        raise ValueError("SKILL.md must start with --- frontmatter")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError("SKILL.md frontmatter is not closed")
    data = yaml.safe_load(parts[1]) or {}
    if not isinstance(data, dict):
        raise TypeError("SKILL.md frontmatter must be a mapping")
    return data, parts[2]


def discover_skills(root: Path) -> list[Path]:
    """Find category/skill/SKILL.md files (one level of categories)."""
    return sorted(root.glob("*/*/SKILL.md"))


def _safe_name(name: object) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("skill name is required")
    cleaned = name.strip()
    if "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise ValueError(f"unsafe skill name: {cleaned!r}")
    return cleaned


def install(
    source: Path, target: Path, source_commit: str | None = None
) -> list[dict]:
    source = Path(source)
    target = Path(target)
    if not source.is_dir():
        raise FileNotFoundError(f"source not found: {source}")

    commit = source_commit
    if commit is None:
        commit_file = source / "COMMIT"
        if commit_file.exists():
            commit = commit_file.read_text(encoding="utf-8").strip() or None

    out_root = target / "ml4t"
    if out_root.exists():
        shutil.rmtree(out_root)

    entries: list[dict] = []
    for skill_file in discover_skills(source):
        text = skill_file.read_text(encoding="utf-8")
        meta, _body = parse_frontmatter(text)
        for field in REQUIRED_FIELDS:
            if not meta.get(field):
                raise ValueError(f"{skill_file}: missing frontmatter field {field!r}")
        name = _safe_name(meta.get("name"))
        destination = out_root / name / "SKILL.md"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")
        entries.append(
            {
                "name": name,
                "description": str(meta["description"]).strip(),
                "when_to_use": str(meta["when_to_use"]).strip(),
                "dependencies": meta.get("dependencies") or [],
                "category": skill_file.parent.parent.name,
                "path": f"ml4t/{name}/SKILL.md",
                "source_commit": commit,
            }
        )

    entries.sort(key=lambda entry: (entry["category"], entry["name"]))
    target.mkdir(parents=True, exist_ok=True)
    index = {
        "source": "https://github.com/ml4t/skills",
        "license": "Apache-2.0",
        "source_commit": commit,
        "skills": entries,
    }
    (target / "index.json").write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="vendor/ml4t-skills")
    parser.add_argument("--target", default="skills")
    args = parser.parse_args()
    entries = install(Path(args.source), Path(args.target))
    print(f"installed {len(entries)} skills into {args.target}")


if __name__ == "__main__":
    main()
