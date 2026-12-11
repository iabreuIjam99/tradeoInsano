"""Install and index vendored trading skills from one or more sources.

Usage:
    python scripts/install_skills.py [--manifest skills/sources.json] [--target skills]
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import yaml

REQUIRED_FIELDS = ("name", "description")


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


def discover_skills(root: Path, layout: str) -> list[Path]:
    """Find SKILL.md files for `category` (x/y/SKILL.md) or `flat` (x/SKILL.md)."""
    if layout == "category":
        return sorted(root.glob("*/*/SKILL.md"))
    if layout == "flat":
        return sorted(root.glob("*/SKILL.md"))
    raise ValueError(f"unknown layout: {layout}")


def _safe_name(name: object) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("skill name is required")
    cleaned = name.strip()
    if "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise ValueError(f"unsafe skill name: {cleaned!r}")
    return cleaned


def _copy_skill_tree(skill_file: Path, destination: Path) -> None:
    """Copy SKILL.md plus references/ and scripts/ (without scripts/tests)."""
    skill_dir = skill_file.parent
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copy2(skill_file, destination / "SKILL.md")

    references = skill_dir / "references"
    if references.is_dir():
        shutil.copytree(references, destination / "references")

    scripts = skill_dir / "scripts"
    if scripts.is_dir():
        shutil.copytree(
            scripts,
            destination / "scripts",
            ignore=shutil.ignore_patterns("tests", "__pycache__"),
        )


def install_source(
    source: Path,
    target: Path,
    *,
    source_name: str,
    license_name: str,
    layout: str,
    require_when_to_use: bool = False,
    category: str | None = None,
    commit: str | None = None,
) -> list[dict]:
    source = Path(source)
    target = Path(target)
    if not source.is_dir():
        raise FileNotFoundError(f"source not found: {source}")

    if commit is None:
        commit_file = source / "COMMIT"
        if commit_file.exists():
            commit = commit_file.read_text(encoding="utf-8").strip() or None

    out_root = target / source_name
    if out_root.exists():
        shutil.rmtree(out_root)

    entries: list[dict] = []
    for skill_file in discover_skills(source, layout):
        text = skill_file.read_text(encoding="utf-8")
        meta, _body = parse_frontmatter(text)
        for field in REQUIRED_FIELDS:
            if not meta.get(field):
                raise ValueError(f"{skill_file}: missing frontmatter field {field!r}")
        if require_when_to_use and not meta.get("when_to_use"):
            raise ValueError(f"{skill_file}: missing frontmatter field 'when_to_use'")

        name = _safe_name(meta.get("name"))
        destination = out_root / name
        if not str(destination.resolve()).startswith(str(out_root.resolve())):
            raise ValueError(f"unsafe destination for {name!r}")
        _copy_skill_tree(skill_file, destination)

        inferred_category = (
            category
            or (skill_file.parent.parent.name if layout == "category" else "general")
        )
        description = str(meta["description"]).strip()
        entries.append(
            {
                "name": name,
                "description": description,
                "when_to_use": str(meta.get("when_to_use") or description).strip(),
                "dependencies": meta.get("dependencies") or [],
                "category": inferred_category,
                "path": f"{source_name}/{name}/SKILL.md",
                "source": source_name,
                "license": license_name,
                "source_commit": commit,
            }
        )

    entries.sort(key=lambda entry: (entry["source"], entry["category"], entry["name"]))
    return entries


def install_all(manifest_path: Path, target: Path) -> list[dict]:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    target = Path(target)
    sources: list[dict] = []
    skills: list[dict] = []

    for source in manifest:
        commit = None
        commit_path = source.get("commit_file")
        if commit_path:
            commit = (
                Path(commit_path).read_text(encoding="utf-8").strip()
                if Path(commit_path).exists()
                else None
            )
        if commit is None:
            default_commit = Path(source["source"]) / "COMMIT"
            if default_commit.exists():
                commit = default_commit.read_text(encoding="utf-8").strip() or None
        entries = install_source(
            Path(source["source"]),
            target,
            source_name=source["name"],
            license_name=source["license"],
            layout=source.get("layout", "category"),
            require_when_to_use=source.get("require_when_to_use", False),
            category=source.get("category"),
            commit=commit,
        )
        skills.extend(entries)
        sources.append(
            {
                "name": source["name"],
                "source": source["source"],
                "license": source["license"],
                "source_commit": commit,
            }
        )

    target.mkdir(parents=True, exist_ok=True)
    index = {
        "sources": sources,
        "skills": skills,
    }
    (target / "index.json").write_text(
        json.dumps(index, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return skills


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default="skills/sources.json")
    parser.add_argument("--target", default="skills")
    args = parser.parse_args()
    skills = install_all(Path(args.manifest), Path(args.target))
    print(f"installed {len(skills)} skills into {args.target}")


if __name__ == "__main__":
    main()
