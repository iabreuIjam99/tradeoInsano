import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.install_skills import (  # noqa: E402
    discover_skills,
    install_all,
    install_source,
    parse_frontmatter,
)


def write_skill(
    root: Path,
    *parts: str,
    name: str,
    when_to_use: bool = True,
    extra: dict | None = None,
) -> Path:
    folder = root.joinpath(*parts)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "SKILL.md"
    lines = ["---", f"name: {name}", 'description: "Test skill"']
    if when_to_use:
        lines.append('when_to_use: "When testing"')
    if extra:
        for key, value in extra.items():
            lines.append(f"{key}: {value}")
    lines += ["---", "# Body", ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def test_parse_frontmatter():
    meta, body = parse_frontmatter(
        "---\nname: x\ndescription: d\n---\nBody\n"
    )
    assert meta["name"] == "x"
    assert body.strip() == "Body"


def test_install_category_layout(tmp_path):
    source = tmp_path / "src"
    write_skill(source, "backtest", "run-backtest", name="ml4t-run-backtest")

    entries = install_source(
        source,
        tmp_path / "skills",
        source_name="ml4t",
        license_name="Apache-2.0",
        layout="category",
        require_when_to_use=True,
    )

    assert discover_skills(source, "category")[0].name == "SKILL.md"
    assert (tmp_path / "skills" / "ml4t" / "ml4t-run-backtest" / "SKILL.md").exists()
    assert entries[0]["category"] == "backtest"
    assert entries[0]["source"] == "ml4t"
    assert entries[0]["license"] == "Apache-2.0"


def test_install_flat_layout_copies_scripts_and_refs(tmp_path):
    source = tmp_path / "src"
    skill = write_skill(
        source, "position-sizer", name="position-sizer", when_to_use=False
    )
    (skill.parent / "references").mkdir()
    (skill.parent / "references" / "methods.md").write_text("x", encoding="utf-8")
    (skill.parent / "scripts").mkdir()
    (skill.parent / "scripts" / "sizer.py").write_text("x = 1", encoding="utf-8")
    (skill.parent / "scripts" / "tests").mkdir()
    (skill.parent / "scripts" / "tests" / "test_x.py").write_text("", encoding="utf-8")
    (skill.parent / "assets").mkdir()
    (skill.parent / "assets" / "big.png").write_text("x", encoding="utf-8")

    entries = install_source(
        source,
        tmp_path / "skills",
        source_name="monty",
        license_name="MIT",
        layout="flat",
        require_when_to_use=False,
        category="trading-process",
    )

    dest = tmp_path / "skills" / "monty" / "position-sizer"
    assert (dest / "references" / "methods.md").exists()
    assert (dest / "scripts" / "sizer.py").exists()
    assert not (dest / "scripts" / "tests").exists()
    assert not (dest / "assets").exists()
    assert entries[0]["when_to_use"] == "Test skill"
    assert entries[0]["category"] == "trading-process"


def test_install_all_manifest(tmp_path):
    root = tmp_path / "repo"
    ml4t = root / "vendor" / "ml4t"
    write_skill(ml4t, "backtest", "run", name="ml4t-run")
    (ml4t / "COMMIT").write_text("abc\n", encoding="utf-8")
    monty = root / "vendor" / "monty" / "skills"
    write_skill(monty, "position-sizer", name="position-sizer", when_to_use=False)
    (monty.parent / "COMMIT").write_text("def\n", encoding="utf-8")
    manifest = root / "sources.json"
    manifest.write_text(
        json.dumps(
            [
                {
                    "name": "ml4t",
                    "source": str(ml4t),
                    "license": "Apache-2.0",
                    "layout": "category",
                    "require_when_to_use": True,
                },
                {
                    "name": "monty",
                    "source": str(monty),
                    "license": "MIT",
                    "layout": "flat",
                },
            ]
        ),
        encoding="utf-8",
    )

    entries = install_all(manifest, root / "skills")

    assert {entry["source"] for entry in entries} == {"ml4t", "monty"}
    index = json.loads((root / "skills" / "index.json").read_text(encoding="utf-8"))
    assert {source["name"] for source in index["sources"]} == {"ml4t", "monty"}


def test_install_is_idempotent(tmp_path):
    source = tmp_path / "src"
    write_skill(source, "backtest", "skill-a", name="skill-a")
    target = tmp_path / "skills"

    first = install_source(
        source,
        target,
        source_name="ml4t",
        license_name="Apache-2.0",
        layout="category",
        require_when_to_use=True,
    )
    second = install_source(
        source,
        target,
        source_name="ml4t",
        license_name="Apache-2.0",
        layout="category",
        require_when_to_use=True,
    )

    assert first == second
    assert len(list((target / "ml4t").glob("*/SKILL.md"))) == 1


def test_install_rejects_path_traversal(tmp_path):
    source = tmp_path / "src"
    write_skill(source, "cat", "x", name="../evil")

    with pytest.raises(ValueError):
        install_source(
            source,
            tmp_path / "skills",
            source_name="ml4t",
            license_name="Apache-2.0",
            layout="category",
            require_when_to_use=True,
        )


def test_install_requires_when_to_use_only_when_asked(tmp_path):
    source = tmp_path / "src"
    write_skill(source, "cat", "x", name="no-when", when_to_use=False)

    with pytest.raises(ValueError):
        install_source(
            source,
            tmp_path / "skills",
            source_name="ml4t",
            license_name="Apache-2.0",
            layout="category",
            require_when_to_use=True,
        )
