"""Tests for idempotent thesis column upgrades."""

from __future__ import annotations

from sqlalchemy import create_engine, inspect, text

from app.core.schema import ensure_schema

_EXPECTED = {
    "backtest_run_id",
    "backtest_metrics_json",
    "as_of",
    "stale",
    "reference_close",
    "atr14",
    "context_hash",
}


def test_ensure_schema_adds_missing_thesis_columns(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE theses ("
                "id INTEGER PRIMARY KEY, symbol VARCHAR(20) NOT NULL)"
            )
        )

    added = ensure_schema(engine)

    assert set(added) == _EXPECTED
    columns = {
        column["name"]
        for column in inspect(engine).get_columns("theses")
    }
    assert columns >= _EXPECTED
    assert ensure_schema(engine) == []


def test_ensure_schema_without_theses_table(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path / 'empty.db').as_posix()}")

    assert ensure_schema(engine) == []
