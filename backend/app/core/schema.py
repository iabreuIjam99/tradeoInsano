"""Small, idempotent schema upgrades for SQLite/PostgreSQL deployments.

``Base.metadata.create_all`` never adds columns to an existing table, so a
long-lived database would miss the F3 thesis context columns. This module adds
only the missing columns, leaving existing data untouched.
"""

from __future__ import annotations

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

# Column name -> SQL type. Keep this in sync with ``app.models.thesis.Thesis``.
_THESIS_COLUMNS: dict[str, str] = {
    "backtest_run_id": "INTEGER",
    "backtest_metrics_json": "TEXT",
    "as_of": "VARCHAR(20)",
    "stale": "BOOLEAN",
    "reference_close": "FLOAT",
    "atr14": "FLOAT",
    "context_hash": "VARCHAR(64)",
}


def ensure_schema(engine: Engine) -> list[str]:
    """Add any missing thesis columns and return the names that were added."""
    inspector = inspect(engine)
    if not inspector.has_table("theses"):
        return []

    existing = {column["name"] for column in inspector.get_columns("theses")}
    added: list[str] = []
    missing = [
        (name, ddl)
        for name, ddl in _THESIS_COLUMNS.items()
        if name not in existing
    ]
    if not missing:
        return added

    with engine.begin() as connection:
        for name, ddl in missing:
            connection.execute(
                text(f"ALTER TABLE theses ADD COLUMN {name} {ddl}")
            )
            added.append(name)
    return added
