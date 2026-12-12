"""Read-only Mesa projections: agents, last cycle and recent runs."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.llm.usage import (
    get_llm_cost_settings,
    usage_cost,
    usage_totals,
)
from app.models.audit import AuditEvent
from app.models.chart_observation import ChartObservation
from app.models.thesis import Thesis
from app.models.watchlist import WatchlistItem
from app.services.scheduler import _analysis_symbols
from app.services.secrets_store import SecretsStore
from app.services.settings_status import llm_configured
from app.vision.service import get_vision_settings

_USAGE_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")
_AGENT_LABELS = {
    "technical": "Técnico",
    "news": "Noticias",
    "vision": "Visión",
}
# Legacy cycle.run rows carry no cycle marker; consecutive audits less than
# this apart are treated as one cycle (one audit per analyzed symbol).
_LEGACY_GROUP_WINDOW = timedelta(minutes=2)


def _as_utc_iso(value: datetime | None) -> str | None:
    """Serialize a datetime, assuming UTC when SQLite drops the timezone."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.isoformat()


def _naive_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _parse_detail(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _as_float(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _as_int(value: object, default: int = 0) -> int:
    number = _as_float(value)
    return default if number is None else int(number)


def _usage_dict(value: object) -> dict:
    source = value if isinstance(value, dict) else {}
    usage = {key: 0 for key in _USAGE_KEYS}
    for key in _USAGE_KEYS:
        number = _as_float(source.get(key))
        if number is not None and number >= 0:
            usage[key] = int(number)
    return usage


def _cost(value: object, usage: dict, settings: dict) -> float:
    number = _as_float(value)
    if number is not None and number >= 0:
        return round(number, 6)
    return usage_cost(
        usage,
        settings.get("price_input_per_1k", 0.0),
        settings.get("price_output_per_1k", 0.0),
    )


def _normalized_iso(value: object, fallback: datetime | None) -> str | None:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            parsed = None
        if parsed is not None:
            return _as_utc_iso(parsed)
    return _as_utc_iso(fallback)


def _cycle_detail(row: AuditEvent) -> dict:
    detail = _parse_detail(row.detail_json)
    detail["ran_at"] = _normalized_iso(detail.get("ran_at"), row.created_at)
    return detail


def _llm_is_configured(db: Session) -> bool:
    store = SecretsStore(db)
    return llm_configured(
        store.get("llm.provider"),
        store.get("llm.base_url"),
        store.get("llm.model"),
        store.get("llm.api_key"),
    )


def _agent_snapshot(db: Session, role: str, configured: bool) -> dict:
    """Latest thesis that carries this agent's output, if any."""
    rows = (
        db.query(Thesis)
        .order_by(Thesis.created_at.desc(), Thesis.id.desc())
        .limit(20)
        .all()
    )
    for row in rows:
        outputs = _parse_detail(row.agent_outputs_json)
        item = outputs.get(role)
        if not isinstance(item, dict):
            continue
        stance = item.get("stance")
        confidence = _as_float(item.get("confidence"))
        return {
            "key": role,
            "label": _AGENT_LABELS[role],
            "configured": configured,
            "last_run_at": _as_utc_iso(row.created_at),
            "stance": stance if isinstance(stance, str) else None,
            "confidence": confidence,
        }
    return {
        "key": role,
        "label": _AGENT_LABELS[role],
        "configured": configured,
        "last_run_at": None,
        "stance": None,
        "confidence": None,
    }


def _vision_snapshot(db: Session) -> dict:
    vision = get_vision_settings(db)
    configured = bool(vision["configured"])
    row = (
        db.query(ChartObservation)
        .order_by(
            ChartObservation.created_at.desc(), ChartObservation.id.desc()
        )
        .first()
    )
    model = None
    summary = None
    if row is not None:
        model = row.model or None
        summary = row.summary or None
    if not model:
        model = vision.get("model") or None
    return {
        "key": "vision",
        "label": _AGENT_LABELS["vision"],
        "configured": configured,
        "last_run_at": (
            _as_utc_iso(row.created_at) if row is not None else None
        ),
        "stance": None,
        "confidence": None,
        "model": model,
        "summary": summary,
    }


def _last_cycle(db: Session) -> dict | None:
    row = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.finished")
        .order_by(AuditEvent.id.desc())
        .first()
    )
    if row is None:
        row = (
            db.query(AuditEvent)
            .filter(AuditEvent.action == "cycle.run")
            .order_by(AuditEvent.id.desc())
            .first()
        )
    if row is None:
        return None
    return _cycle_detail(row)


def mesa_status(db: Session) -> dict:
    """Agents, last cycle, today's usage/cost and configured limits."""
    cost_settings = get_llm_cost_settings(db)
    configured = _llm_is_configured(db)
    usage = usage_totals(db)
    return {
        "agents": [
            _agent_snapshot(db, "technical", configured),
            _agent_snapshot(db, "news", configured),
            _vision_snapshot(db),
        ],
        "last_cycle": _last_cycle(db),
        "usage_today": {
            **usage,
            "cost": usage_cost(
                usage,
                cost_settings["price_input_per_1k"],
                cost_settings["price_output_per_1k"],
            ),
        },
        "limits": {
            "daily_token_limit": cost_settings["daily_token_limit"],
            "price_input_per_1k": cost_settings["price_input_per_1k"],
            "price_output_per_1k": cost_settings["price_output_per_1k"],
        },
    }


def _run_from_finished(
    row: AuditEvent, cost_settings: dict
) -> dict:
    detail = _parse_detail(row.detail_json)
    usage = _usage_dict(detail.get("usage"))
    symbols = detail.get("symbols")
    return {
        "cycle_id": (
            detail.get("cycle_id")
            if isinstance(detail.get("cycle_id"), str)
            else None
        ),
        "ran_at": _normalized_iso(detail.get("ran_at"), row.created_at),
        "duration_ms": max(0, _as_int(detail.get("duration_ms"))),
        "trigger": (
            detail.get("trigger")
            if isinstance(detail.get("trigger"), str)
            else None
        ),
        "status": (
            detail.get("status")
            if isinstance(detail.get("status"), str)
            else "completed"
        ),
        "analyzed": max(0, _as_int(detail.get("analyzed"))),
        "errors": max(0, _as_int(detail.get("errors"))),
        "symbols": [
            str(item) for item in symbols if isinstance(item, str)
        ]
        if isinstance(symbols, list)
        else [],
        "usage": usage,
        "cost": _cost(detail.get("cost"), usage, cost_settings),
        "vision": (
            detail.get("vision")
            if isinstance(detail.get("vision"), dict)
            else None
        ),
    }


def _legacy_usage(db: Session, thesis_ids: set[int]) -> dict:
    usage = {key: 0 for key in _USAGE_KEYS}
    if not thesis_ids:
        return usage
    rows = (
        db.query(Thesis.usage_json)
        .filter(Thesis.id.in_(sorted(thesis_ids)))
        .all()
    )
    for (raw,) in rows:
        item = _usage_dict(_parse_detail(raw))
        for key in _USAGE_KEYS:
            usage[key] += item[key]
    return usage


def _legacy_duration_ms(entries: list[AuditEvent]) -> int:
    """Elapsed time between the first and last audit of one legacy cycle."""
    newest = _naive_utc(entries[0].created_at)
    oldest = _naive_utc(entries[-1].created_at)
    if newest is None or oldest is None:
        return 0
    return max(0, int(abs((newest - oldest).total_seconds()) * 1000))


def _runs_from_legacy(
    db: Session, limit: int, cost_settings: dict
) -> list[dict]:
    rows = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.run")
        .order_by(AuditEvent.id.desc())
        .limit(max(limit * 100, 100))
        .all()
    )

    # Newest first: a legacy cycle is a run of consecutive audits whose
    # created_at gaps stay inside _LEGACY_GROUP_WINDOW. A bigger gap starts a
    # new cycle.
    groups: list[list[AuditEvent]] = []
    current: list[AuditEvent] = []
    window = _LEGACY_GROUP_WINDOW.total_seconds()
    for row in rows:
        if not current:
            current = [row]
            continue
        previous = _naive_utc(current[-1].created_at)
        moment = _naive_utc(row.created_at)
        if (
            previous is not None
            and moment is not None
            and abs((previous - moment).total_seconds()) <= window
        ):
            current.append(row)
            continue
        groups.append(current)
        current = [row]
        if len(groups) >= limit:
            break
    if current and len(groups) < limit:
        groups.append(current)

    runs: list[dict] = []
    for entries in groups[:limit]:
        # Chronological details keep symbols in analysis order.
        details = [
            _parse_detail(item.detail_json)
            for item in reversed(entries)
        ]
        symbols = [
            str(item.get("symbol"))
            for item in details
            if isinstance(item.get("symbol"), str)
        ]
        thesis_ids = {
            int(item["thesis_id"])
            for item in details
            if isinstance(item.get("thesis_id"), int)
            and not isinstance(item.get("thesis_id"), bool)
        }
        usage = _legacy_usage(db, thesis_ids)
        runs.append(
            {
                "cycle_id": None,
                "ran_at": _normalized_iso(
                    details[-1].get("ran_at"), entries[0].created_at
                ),
                "duration_ms": _legacy_duration_ms(entries),
                "trigger": None,
                "status": "completed",
                "analyzed": sum(
                    1 for item in details if item.get("thesis_id")
                ),
                "errors": sum(
                    1 for item in details if item.get("error")
                ),
                "symbols": symbols,
                "usage": usage,
                "cost": usage_cost(
                    usage,
                    cost_settings["price_input_per_1k"],
                    cost_settings["price_output_per_1k"],
                ),
                "vision": None,
            }
        )
    return runs


def mesa_runs(db: Session, limit: int = 20) -> dict:
    """Recent cycles, preferring cycle.finished and falling back to cycle.run."""
    resolved = max(1, min(100, int(limit)))
    cost_settings = get_llm_cost_settings(db)
    rows = (
        db.query(AuditEvent)
        .filter(AuditEvent.action == "cycle.finished")
        .order_by(AuditEvent.id.desc())
        .limit(resolved)
        .all()
    )
    if rows:
        return {
            "runs": [
                _run_from_finished(row, cost_settings) for row in rows
            ]
        }
    return {"runs": _runs_from_legacy(db, resolved, cost_settings)}


def analysis_coverage(db: Session) -> dict:
    """Watchlist coverage by thesis plus the next rotation candidates.

    ``coverage_pct`` is a 0..1 fraction (0 when the watchlist is empty).
    Symbols are matched case-insensitively because legacy rows and the mission
    normalize to upper-case while old watchlist rows may not.
    """
    symbols = [
        str(row[0])
        for row in db.query(WatchlistItem.symbol)
        .order_by(WatchlistItem.symbol.asc())
        .all()
    ]
    last_seen = func.max(Thesis.created_at)
    rows = (
        db.query(Thesis.symbol, last_seen, func.count(Thesis.id))
        .group_by(Thesis.symbol)
        .all()
    )
    stats: dict[str, tuple[datetime | None, int]] = {}
    for symbol, latest, count in rows:
        key = str(symbol).strip().upper()
        previous_at, previous_count = stats.get(key, (None, 0))
        if latest is not None and (
            previous_at is None or latest > previous_at
        ):
            previous_at = latest
        stats[key] = (previous_at, previous_count + int(count))

    per_symbol: list[dict] = []
    covered = 0
    for symbol in symbols:
        entry = stats.get(symbol.strip().upper())
        thesis_count = entry[1] if entry is not None else 0
        if thesis_count > 0:
            covered += 1
        per_symbol.append(
            {
                "symbol": symbol,
                "last_thesis_at": (
                    _as_utc_iso(entry[0]) if entry is not None else None
                ),
                "thesis_count": thesis_count,
            }
        )

    total = len(symbols)
    return {
        "total": total,
        "covered": covered,
        "coverage_pct": (covered / total) if total else 0.0,
        "next_symbols": _analysis_symbols(db),
        "per_symbol": per_symbol,
    }
