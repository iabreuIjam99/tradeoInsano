import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "skills" / "index.json"

REQUIRED = {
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


def load_index() -> dict:
    return json.loads(INDEX.read_text(encoding="utf-8"))


def test_index_shape_and_paths():
    index = load_index()

    assert index["license"] == "Apache-2.0"
    assert index["source_commit"]
    assert len(index["skills"]) >= 60

    for entry in index["skills"]:
        assert entry["name"].startswith("ml4t-")
        assert entry["description"]
        assert entry["when_to_use"]
        assert entry["category"]
        assert (ROOT / "skills" / entry["path"]).exists()


def test_required_skills_are_indexed():
    names = {entry["name"] for entry in load_index()["skills"]}

    assert REQUIRED <= names


def test_notice_and_upstream_license():
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    license_text = (ROOT / "vendor" / "ml4t-skills" / "LICENSE").read_text(
        encoding="utf-8"
    )

    assert "ml4t/skills" in notice
    assert "Apache-2.0" in notice
    assert "Apache License" in license_text
