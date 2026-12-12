"""Command-line report generation against the local database."""

# ruff: noqa: T201

from __future__ import annotations

import argparse
import json
import sys
from contextlib import ExitStack
from datetime import date

from app.alerts.telegram import TelegramNotifier
from app.core.db import SessionLocal, init_db
from app.core.locks import LockBusy
from app.core.timeutils import today_local
from app.reports.engine import generate_report
from app.services.audit import record_audit

_KINDS = ("daily", "weekly")


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "expected YYYY-MM-DD"
        ) from exc


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.reports.cli"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    report = subparsers.add_parser("report")
    report.add_argument("--kind", required=True, choices=_KINDS)
    report.add_argument("--send", action="store_true")
    report.add_argument("--as-of", type=_parse_date, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.as_of is not None and args.as_of > today_local():
        print(
            "Error: --as-of no puede ser una fecha futura",
            file=sys.stderr,
        )
        return 1
    db = None
    with ExitStack() as stack:
        try:
            init_db()
            db = SessionLocal()
            if db is None:
                raise RuntimeError("database session unavailable")
            stack.callback(db.close)
            notifier = None
            if args.send:
                notifier = TelegramNotifier.from_settings(db)
                if notifier is not None:
                    stack.callback(notifier.close)
            report = generate_report(
                db,
                args.kind,
                as_of=args.as_of,
                send=args.send,
                notifier=notifier,
            )
            record_audit(
                db,
                actor="cli",
                action="report.generated",
                detail={
                    "kind": report.kind,
                    "period_end": report.period_end.isoformat(),
                    "id": report.id,
                },
            )
            try:
                summary = json.loads(report.summary_json)
            except (TypeError, ValueError):
                summary = {}
            ret = summary.get("return_pct")
            ret_text = (
                f"{ret * 100:.2f}%"
                if isinstance(ret, (int, float))
                else "n/d"
            )
            print(
                f"Reporte {report.kind} "
                f"{report.period_end.isoformat()} | retorno {ret_text} "
                f"| id {report.id}"
            )
            return 0
        except LockBusy:
            print(
                "Error: ya hay una generación de reportes en curso "
                "(otro proceso tiene el lock); intenta de nuevo.",
                file=sys.stderr,
            )
            return 1
        except Exception as exc:  # noqa: BLE001 - CLI boundary
            print(
                f"Error generando el reporte: {exc}", file=sys.stderr
            )
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
