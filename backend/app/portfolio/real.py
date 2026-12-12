"""Read-only real portfolio: CRUD, CSV import and deterministic opinion.

The real portfolio is a manual record of the user's actual holdings. It is
never traded, never mixed with the paper account, and only feeds opinions:
value, P&L, concentration and the suggested stop from design §8.4 (−8%).
"""

from __future__ import annotations

import csv
import io
import math
import re
from datetime import date, datetime

from sqlalchemy.exc import IntegrityError

from app.core.timeutils import today_local
from app.models.real import RealPosition
from app.portfolio.service import get_portfolio_settings, latest_price_details

_SYMBOL_RE = re.compile(r"[A-Z0-9.\-]{1,20}")
_MAX_NOTES = 500
_MAX_CSV_ROWS = 200
_STOP_LOSS_PCT = 0.08
_LABEL = "solo lectura, no se opera"
_EDITABLE_FIELDS = frozenset(
    {"symbol", "quantity", "avg_cost", "opened_at", "notes"}
)
_CSV_REQUIRED = ("symbol", "quantity", "avg_cost")


class DuplicateSymbolError(ValueError):
    """The real portfolio already has a position for that symbol.

    Subclasses ``ValueError`` so existing callers keep working, but it lets
    the API answer 409 for a real conflict instead of guessing from state.
    """


def _finite_positive(value: object, field: str) -> float:
    """Return ``value`` as a finite float > 0 or raise ``ValueError``."""
    if isinstance(value, bool):
        raise ValueError(f"{field} debe ser un número finito mayor que 0")
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"{field} debe ser un número finito mayor que 0"
        ) from exc
    if not math.isfinite(numeric) or numeric <= 0:
        raise ValueError(f"{field} debe ser un número finito mayor que 0")
    return numeric


def _normalize_symbol(value: object) -> str:
    """Return the canonical symbol or raise ``ValueError``."""
    if not isinstance(value, str):
        raise ValueError("símbolo inválido")
    symbol = value.strip().upper()
    if not _SYMBOL_RE.fullmatch(symbol):
        raise ValueError(
            "símbolo inválido: usa 1-20 caracteres A-Z, 0-9, '.' o '-'"
        )
    return symbol


def _validate_opened_at(value: object) -> date | None:
    """Accept a calendar date (not a datetime) that is not in the future."""
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise ValueError("opened_at debe ser una fecha sin hora")
    if value > today_local():
        raise ValueError("opened_at no puede estar en el futuro")
    return value


def _validate_notes(value: object) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("notes debe ser texto")
    if len(value) > _MAX_NOTES:
        raise ValueError(
            f"notes no puede superar {_MAX_NOTES} caracteres"
        )
    return value


def _parse_csv_date(value: object) -> date | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("opened_at inválida: usa AAAA-MM-DD") from exc
    return _validate_opened_at(parsed)


def create_real_position(
    db,
    *,
    symbol: str,
    quantity: float,
    avg_cost: float,
    opened_at: date | None = None,
    notes: str = "",
) -> RealPosition:
    """Insert a real position; raise ``ValueError`` on invalid/duplicate."""
    normalized = _normalize_symbol(symbol)
    quantity_value = _finite_positive(quantity, "quantity")
    avg_cost_value = _finite_positive(avg_cost, "avg_cost")
    opened = _validate_opened_at(opened_at)
    notes_value = _validate_notes(notes)

    existing = (
        db.query(RealPosition)
        .filter(RealPosition.symbol == normalized)
        .first()
    )
    if existing is not None:
        raise DuplicateSymbolError(
            f"ya existe una posición real para {normalized}"
        )

    position = RealPosition(
        symbol=normalized,
        quantity=quantity_value,
        avg_cost=avg_cost_value,
        opened_at=opened,
        notes=notes_value,
    )
    db.add(position)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateSymbolError(
            f"ya existe una posición real para {normalized}"
        ) from exc
    db.refresh(position)
    return position


def update_real_position(
    db, position_id: int, **fields: object
) -> RealPosition | None:
    """Update editable fields; ``None`` when the id does not exist."""
    unknown = set(fields) - _EDITABLE_FIELDS
    if unknown:
        raise ValueError(
            f"campos no editables: {', '.join(sorted(unknown))}"
        )
    position = db.get(RealPosition, position_id)
    if position is None:
        return None

    validated: dict[str, object] = {}
    if "symbol" in fields:
        validated["symbol"] = _normalize_symbol(fields["symbol"])
    if "quantity" in fields:
        validated["quantity"] = _finite_positive(
            fields["quantity"], "quantity"
        )
    if "avg_cost" in fields:
        validated["avg_cost"] = _finite_positive(
            fields["avg_cost"], "avg_cost"
        )
    if "opened_at" in fields:
        validated["opened_at"] = _validate_opened_at(fields["opened_at"])
    if "notes" in fields:
        validated["notes"] = _validate_notes(fields["notes"])

    if "symbol" in validated:
        duplicate = (
            db.query(RealPosition)
            .filter(
                RealPosition.symbol == validated["symbol"],
                RealPosition.id != position_id,
            )
            .first()
        )
        if duplicate is not None:
            raise DuplicateSymbolError(
                f"ya existe una posición real para {validated['symbol']}"
            )

    for key, value in validated.items():
        setattr(position, key, value)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateSymbolError(
            "ya existe una posición real para ese símbolo"
        ) from exc
    db.refresh(position)
    return position


def delete_real_position(db, position_id: int) -> bool:
    """Delete a real position; return ``False`` when it does not exist."""
    position = db.get(RealPosition, position_id)
    if position is None:
        return False
    db.delete(position)
    db.commit()
    return True


def _row_warnings(
    current_price: float | None,
    stale: bool,
    stop_suggested: float,
) -> list[str]:
    """Warnings in deterministic order: no price, stale, stop."""
    warnings: list[str] = []
    if current_price is None:
        warnings.append("sin precio")
    else:
        if stale:
            warnings.append("precio stale")
        if current_price <= stop_suggested:
            warnings.append("precio bajo el stop sugerido")
    return warnings


def real_portfolio_snapshot(db) -> dict:
    """Return the read-only real portfolio marked to market.

    Concentration is computed over the current total value (falling back to
    cost for positions without a price). No order is ever created.
    """
    positions = (
        db.query(RealPosition).order_by(RealPosition.symbol.asc()).all()
    )
    details = latest_price_details(
        db, [position.symbol for position in positions]
    )
    max_position_pct = get_portfolio_settings(db)["max_position_pct"]
    rows: list[dict] = []
    total_value = 0.0
    total_cost = 0.0

    for position in positions:
        cost_basis = position.quantity * position.avg_cost
        stop_suggested = round(
            position.avg_cost * (1.0 - _STOP_LOSS_PCT), 6
        )
        detail = details.get(position.symbol)
        current_price = None
        price_as_of = None
        stale = True
        if detail is None:
            market_value = cost_basis
            pnl = 0.0
            pnl_pct = 0.0
        else:
            current_price = float(detail["price"])
            price_as_of = detail["date"].isoformat()
            stale = bool(detail["stale"])
            market_value = position.quantity * current_price
            pnl = (
                current_price - position.avg_cost
            ) * position.quantity
            pnl_pct = current_price / position.avg_cost - 1.0

        total_value += market_value
        total_cost += cost_basis
        row = {
            "id": position.id,
            "symbol": position.symbol,
            "quantity": position.quantity,
            "avg_cost": position.avg_cost,
            "opened_at": (
                position.opened_at.isoformat()
                if position.opened_at is not None
                else None
            ),
            "notes": position.notes or "",
            "current_price": current_price,
            "price_as_of": price_as_of,
            "stale": stale,
            "market_value": market_value,
            "cost_basis": cost_basis,
            "pnl": pnl,
            "pnl_pct": pnl_pct,
            "concentration_pct": 0.0,
            "stop_suggested": stop_suggested,
            "warnings": _row_warnings(
                current_price, stale, stop_suggested
            ),
        }
        rows.append(row)

    for row in rows:
        if total_value > 0:
            concentration = row["market_value"] / total_value
        else:
            concentration = 0.0
        row["concentration_pct"] = concentration
        if concentration > max_position_pct:
            row["warnings"].append(
                f"concentración {concentration:.0%} supera el máximo "
                f"{max_position_pct:.0%}"
            )

    pnl_total = total_value - total_cost
    return {
        "simulated": False,
        "read_only": True,
        "label": _LABEL,
        "total_value": total_value,
        "total_cost": total_cost,
        "pnl": pnl_total,
        "pnl_pct": (pnl_total / total_cost) if total_cost > 0 else 0.0,
        "positions": rows,
    }


def import_real_positions_csv(db, text: str) -> dict:
    """Upsert real positions from CSV, reporting per-row errors.

    The expected header is ``symbol,quantity,avg_cost[,opened_at,notes]``.
    Invalid rows are collected in ``errors`` without aborting the rest.
    """
    if not isinstance(text, str):
        raise ValueError("el CSV debe ser texto")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    fieldnames = [
        name.strip().lower() for name in (reader.fieldnames or [])
    ]
    if not fieldnames:
        raise ValueError("CSV sin cabecera")
    missing = [name for name in _CSV_REQUIRED if name not in fieldnames]
    if missing:
        raise ValueError(
            f"cabecera incompleta: falta {', '.join(missing)}"
        )
    reader.fieldnames = fieldnames
    has_opened = "opened_at" in fieldnames
    has_notes = "notes" in fieldnames

    parsed: list[tuple[int, dict]] = []
    for raw in reader:
        parsed.append((reader.line_num, raw))
    if len(parsed) > _MAX_CSV_ROWS:
        raise ValueError(
            f"máximo {_MAX_CSV_ROWS} filas por importación"
        )

    imported = 0
    updated = 0
    errors: list[dict] = []
    for line, raw in parsed:
        try:
            symbol = _normalize_symbol(raw.get("symbol"))
            quantity = _finite_positive(raw.get("quantity"), "quantity")
            avg_cost = _finite_positive(raw.get("avg_cost"), "avg_cost")
            opened_at = (
                _parse_csv_date(raw.get("opened_at"))
                if has_opened
                else None
            )
            notes = (
                _validate_notes(raw.get("notes") or "")
                if has_notes
                else None
            )
        except ValueError as exc:
            errors.append({"line": line, "error": str(exc)})
            continue

        existing = (
            db.query(RealPosition)
            .filter(RealPosition.symbol == symbol)
            .first()
        )
        if existing is None:
            db.add(
                RealPosition(
                    symbol=symbol,
                    quantity=quantity,
                    avg_cost=avg_cost,
                    opened_at=opened_at,
                    notes=notes or "",
                )
            )
            imported += 1
        else:
            existing.quantity = quantity
            existing.avg_cost = avg_cost
            if has_opened:
                existing.opened_at = opened_at
            if notes is not None:
                existing.notes = notes
            updated += 1

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError(
            "importación CSV en conflicto; vuelve a intentarlo"
        ) from exc
    return {"imported": imported, "updated": updated, "errors": errors}
