import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "skills" / "index.json"

ML4T_REQUIRED = {
    "ml4t-run-backtest",
    "ml4t-cost-model",
    "ml4t-walk-forward-cv",
    "ml4t-purging-embargo",
    "ml4t-deflated-sharpe",
    "ml4t-lookahead-bias",
    "ml4t-survivorship-bias",
    "ml4t-position-sizing",
    "ml4t-kill-switch",
}

MONTY_REQUIRED = {
    "position-sizer",
    "pre-trade-discipline-gate",
    "drawdown-circuit-breaker",
    "backtest-expert",
    "data-quality-checker",
}


def load_index() -> dict:
    return json.loads(INDEX.read_text(encoding="utf-8"))


def test_index_sources_and_paths():
    index = load_index()

    assert {source["license"] for source in index["sources"]} == {
        "Apache-2.0",
        "MIT",
    }
    assert {source["name"] for source in index["sources"]} == {"ml4t", "monty"}
    assert all(source["source_commit"] for source in index["sources"])

    for entry in index["skills"]:
        assert entry["name"]
        assert entry["description"]
        assert entry["source"] in {"ml4t", "monty"}
        assert entry["license"] in {"Apache-2.0", "MIT"}
        assert (ROOT / "skills" / entry["path"]).exists()


def test_required_skills_are_indexed():
    names = {entry["name"] for entry in load_index()["skills"]}

    assert ML4T_REQUIRED <= names
    assert MONTY_REQUIRED <= names


def test_monty_scripts_are_vendored():
    base = ROOT / "skills" / "monty" / "position-sizer"

    assert (base / "SKILL.md").exists()
    assert (base / "references" / "sizing_methodologies.md").exists()
    assert (base / "scripts" / "position_sizer.py").exists()
    assert not (base / "scripts" / "tests").exists()


def test_notice_and_upstream_licenses():
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    ml4t_license = (ROOT / "vendor" / "ml4t-skills" / "LICENSE").read_text(
        encoding="utf-8"
    )
    monty_license = (ROOT / "vendor" / "monty-skills" / "LICENSE").read_text(
        encoding="utf-8"
    )

    assert "ml4t/skills" in notice
    assert "Apache-2.0" in notice
    assert "tradermonty" in notice
    assert "MIT" in notice
    assert "Apache License" in ml4t_license
    assert "MIT License" in monty_license
