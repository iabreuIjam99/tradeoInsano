import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.install_ml4t_skills import (  # noqa: E402
    discover_skills,
    install,
    parse_frontmatter,
)


def write_skill(root: Path, category: str, name: str, body: str = "# Body\n") -> Path:
    folder = root / category / name
    folder.mkdir(parents=True)
    path = folder / "SKILL.md"
    path.write_text(
        "---\n"
        f"name: {name}\n"
        'description: "Event-driven backtests"\n'
        'when_to_use: "When simulating fills"\n'
        "dependencies: [cost-model]\n"
        "---\n" + body,
        encoding="utf-8",
    )
    return path


def test_parse_frontmatter():
    meta, body = parse_frontmatter(
        "---\nname: x\ndescription: \"d\"\nwhen_to_use: \"w\"\n---\nBody\n"
    )
    assert meta["name"] == "x"
    assert body.strip() == "Body"


def test_discover_and_install(tmp_path):
    source = tmp_path / "src"
    write_skill(source, "backtest", "ml4t-run-backtest")

    entries = install(source, tmp_path / "skills")

    assert discover_skills(source)[0].name == "SKILL.md"
    assert (tmp_path / "skills" / "ml4t" / "ml4t-run-backtest" / "SKILL.md").exists()
    assert entries[0]["category"] == "backtest"
    assert entries[0]["dependencies"] == ["cost-model"]
    index = (tmp_path / "skills" / "index.json").read_text(encoding="utf-8")
    assert "ml4t-run-backtest" in index


def test_install_is_idempotent(tmp_path):
    source = tmp_path / "src"
    write_skill(source, "backtest", "skill-a")
    target = tmp_path / "skills"

    first = install(source, target)
    second = install(source, target)

    assert first == second
    assert len(list((target / "ml4t").glob("*/SKILL.md"))) == 1


def test_install_rejects_path_traversal(tmp_path):
    source = tmp_path / "src"
    folder = source / "x" / "bad"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(
        "---\nname: ../evil\ndescription: d\nwhen_to_use: w\n---\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError):
        install(source, tmp_path / "skills")


def test_install_rejects_missing_fields(tmp_path):
    source = tmp_path / "src"
    folder = source / "x" / "bad"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: bad\n---\n", encoding="utf-8")

    with pytest.raises(ValueError):
        install(source, tmp_path / "skills")
