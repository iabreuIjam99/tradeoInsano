"""Report and CSV export API."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.core.locks import LockBusy
from app.models.report import Report
from app.models.user import User
from app.reports.csv_export import export_signals_csv, export_trades_csv
from app.reports.engine import generate_report, report_to_dict
from app.services.audit import record_audit

router = APIRouter(
    prefix="/reports",
    tags=["reports"],
    dependencies=[Depends(get_current_user)],
)
export_router = APIRouter(
    prefix="/export",
    tags=["reports"],
    dependencies=[Depends(get_current_user)],
)

_KINDS = {"daily", "weekly"}


class ReportIn(BaseModel):
    send: bool = False


def _csv_response(text: str, filename: str) -> Response:
    return Response(
        content=text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )


def _get_report_or_404(db: Session, report_id: int) -> Report:
    row = db.get(Report, report_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return row


@router.get("")
def list_reports(
    limit: int = Query(default=20, ge=1, le=100),
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = (
        db.query(Report)
        .order_by(Report.created_at.desc(), Report.id.desc())
        .limit(limit)
        .all()
    )
    items = []
    for row in rows:
        detail = report_to_dict(row)
        items.append(
            {
                "id": detail["id"],
                "kind": detail["kind"],
                "period_start": detail["period_start"],
                "period_end": detail["period_end"],
                "summary": detail["summary"],
                "created_at": detail["created_at"],
            }
        )
    return {"reports": items}


@router.get("/{report_id}")
def get_report(
    report_id: int,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return report_to_dict(_get_report_or_404(db, report_id))


@router.post("/{kind}")
def create_report(
    kind: str,
    body: ReportIn | None = None,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    if kind not in _KINDS:
        raise HTTPException(
            status_code=422,
            detail="kind must be 'daily' or 'weekly'",
        )
    send = bool(body.send) if body is not None else False
    try:
        report = generate_report(db, kind, send=send)
    except LockBusy as exc:
        raise HTTPException(
            status_code=409,
            detail="Ya hay una generación de reportes en curso",
        ) from exc
    created = bool(getattr(report, "_was_created", False))
    detail = report_to_dict(report, created=created)
    record_audit(
        db,
        actor=h.username,
        action="report.generated",
        detail={
            "kind": report.kind,
            "period_end": report.period_end.isoformat(),
            "id": report.id,
            "created": created,
        },
    )
    return detail


@router.get("/{report_id}/csv")
def get_report_csv(
    report_id: int,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    report = _get_report_or_404(db, report_id)
    text = export_trades_csv(
        db, start=report.period_start, end=report.period_end
    )
    return _csv_response(text, f"trades_{report.id}.csv")


@export_router.get("/trades.csv")
def export_trades(
    start: date | None = None,
    end: date | None = None,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    return _csv_response(
        export_trades_csv(db, start=start, end=end), "trades.csv"
    )


@export_router.get("/signals.csv")
def export_signals(
    start: date | None = None,
    end: date | None = None,
    h: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    return _csv_response(
        export_signals_csv(db, start=start, end=end), "signals.csv"
    )
