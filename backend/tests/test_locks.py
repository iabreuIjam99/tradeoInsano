"""Cross-process lock tests: coordination between CLI, API and scheduler."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from threading import Event, Thread

import pytest

from app.core import locks
from app.core.config import settings
from app.core.locks import LockBusy, file_lock
from app.portfolio.service import reset_portfolio
from app.reports.engine import generate_report
from app.services.scheduler import run_daily_cycle

_BACKEND_DIR = Path(__file__).resolve().parents[1]

_HOLDER_SCRIPT = """
import sys
import time

sys.path.insert(0, ".")
from app.core.locks import file_lock

with file_lock(sys.argv[1]):
    print("locked", flush=True)
    time.sleep(2)
"""

_TRY_SCRIPT = """
import sys
import time

sys.path.insert(0, ".")
from app.core.locks import LockBusy, file_lock

name = sys.argv[1]
timeout = float(sys.argv[2])
started = time.monotonic()
try:
    with file_lock(name, timeout=timeout):
        print("acquired", flush=True)
except LockBusy:
    elapsed = time.monotonic() - started
    print(f"busy {elapsed:.3f}", flush=True)
"""


def _env(data_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["TRADEO_DATA_DIR"] = str(data_dir)
    env["TRADEO_KEYS_DIR"] = str(data_dir / "keys")
    return env


def _run_script(
    data_dir: Path, script: str, *args: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", script, *args],
        cwd=str(_BACKEND_DIR),
        env=_env(data_dir),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _spawn_holder(data_dir: Path, name: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-c", _HOLDER_SCRIPT, name],
        cwd=str(_BACKEND_DIR),
        env=_env(data_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _finish(child: subprocess.Popen[str]) -> None:
    try:
        _out, err = child.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        child.kill()
        _out, err = child.communicate(timeout=10)
    assert child.returncode == 0, f"child exited {child.returncode}: {err}"


def _busy_lock(*args, **kwargs):
    raise LockBusy("held by another process")


def _force_busy(monkeypatch) -> None:
    monkeypatch.setattr(locks, "file_lock", _busy_lock)


def _auth(client) -> dict:
    client.post("/api/auth/setup", json={"password": "secreto123"})
    resp = client.post("/api/auth/login", json={"password": "secreto123"})
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# --- primitive -----------------------------------------------------------


def test_file_lock_blocks_second_process(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    child = _spawn_holder(tmp_path, "cycle")
    try:
        assert child.stdout.readline().strip() == "locked"
        started = time.monotonic()
        with pytest.raises(LockBusy):
            with file_lock("cycle", timeout=0.25):
                pass
        elapsed = time.monotonic() - started
        assert elapsed >= 0.2
        assert (tmp_path / "locks" / "cycle.lock").exists()
    finally:
        _finish(child)

    with file_lock("cycle", timeout=0.1):
        pass


def test_file_lock_releases_after_exception(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with pytest.raises(RuntimeError):
        with file_lock("portfolio"):
            inside = _run_script(tmp_path, _TRY_SCRIPT, "portfolio", "0")
            assert inside.stdout.split()[0] == "busy"
            raise RuntimeError("boom")

    after = _run_script(tmp_path, _TRY_SCRIPT, "portfolio", "0")
    assert after.returncode == 0
    assert after.stdout.strip() == "acquired"


def test_timeout_retries_until_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with file_lock("cycle"):
        result = _run_script(tmp_path, _TRY_SCRIPT, "cycle", "0.3")
    assert result.returncode == 0
    parts = result.stdout.split()
    assert parts[0] == "busy"
    assert float(parts[1]) >= 0.25


def test_lock_path_follows_current_data_dir(tmp_path, monkeypatch):
    first = tmp_path / "one"
    second = tmp_path / "two"
    monkeypatch.setattr(settings, "data_dir", first)
    with file_lock("reports"):
        pass
    monkeypatch.setattr(settings, "data_dir", second)
    with file_lock("reports"):
        pass
    assert (first / "locks" / "reports.lock").exists()
    assert (second / "locks" / "reports.lock").exists()


@pytest.mark.parametrize(
    "name", ["", "../escape", "a/b", "a\\b", "a b", "x" * 65]
)
def test_file_lock_rejects_unsafe_names(tmp_path, monkeypatch, name):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with pytest.raises(ValueError):
        with file_lock(name):
            pass


@pytest.mark.parametrize("timeout", [-1.0, float("nan"), float("inf")])
def test_file_lock_rejects_invalid_timeout(tmp_path, monkeypatch, timeout):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with pytest.raises(ValueError):
        with file_lock("cycle", timeout=timeout):
            pass


def test_nested_same_name_lock_is_reentrant(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with file_lock("state"):
        with file_lock("state"):
            inside = _run_script(tmp_path, _TRY_SCRIPT, "state", "0")
            assert inside.stdout.split()[0] == "busy"
        still_busy = _run_script(tmp_path, _TRY_SCRIPT, "state", "0")
        assert still_busy.stdout.split()[0] == "busy"

    after = _run_script(tmp_path, _TRY_SCRIPT, "state", "0")
    assert after.stdout.strip() == "acquired"


def test_nested_different_names_release_independently(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with file_lock("state"):
        with file_lock("reports"):
            inside = _run_script(tmp_path, _TRY_SCRIPT, "reports", "0")
            assert inside.stdout.split()[0] == "busy"
        # ``reports`` is free again while ``state`` stays held.
        reports = _run_script(tmp_path, _TRY_SCRIPT, "reports", "0")
        assert reports.stdout.strip() == "acquired"
        state = _run_script(tmp_path, _TRY_SCRIPT, "state", "0")
        assert state.stdout.split()[0] == "busy"


def test_process_lock_serialises_names_across_threads(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    held = Event()
    started = Event()
    acquired = Event()
    release = Event()
    order: list[str] = []

    def holder() -> None:
        with file_lock("state"):
            order.append("holder")
            held.set()
            release.wait(timeout=10)

    def waiter() -> None:
        started.set()
        with file_lock("reports"):
            acquired.set()
            order.append("waiter")

    first = Thread(target=holder)
    second = Thread(target=waiter)
    first.start()
    assert held.wait(timeout=5)
    second.start()
    assert started.wait(timeout=5)
    # The other thread must wait even for a *different* name.
    assert acquired.wait(timeout=0.2) is False
    release.set()
    first.join(timeout=10)
    second.join(timeout=10)

    assert not first.is_alive()
    assert not second.is_alive()
    assert order == ["holder", "waiter"]


# --- services ------------------------------------------------------------


def test_cycle_lock_held_by_another_process(tmp_path, monkeypatch, db_session):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    child = _spawn_holder(tmp_path, "cycle")
    try:
        assert child.stdout.readline().strip() == "locked"
        with pytest.raises(LockBusy):
            run_daily_cycle(db_session)
    finally:
        _finish(child)


def test_state_lock_blocks_reset_report_and_cycle(
    tmp_path, monkeypatch, db_session
):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    child = _spawn_holder(tmp_path, "state")
    try:
        assert child.stdout.readline().strip() == "locked"
        with pytest.raises(LockBusy):
            reset_portfolio(db_session, 1_000.0)
        with pytest.raises(LockBusy):
            generate_report(db_session, "daily")
        with pytest.raises(LockBusy):
            run_daily_cycle(db_session)
    finally:
        _finish(child)


def test_run_daily_cycle_maps_busy_lock(db_session, monkeypatch):
    _force_busy(monkeypatch)
    with pytest.raises(LockBusy):
        run_daily_cycle(db_session)


def test_reset_portfolio_maps_busy_lock(db_session, monkeypatch):
    _force_busy(monkeypatch)
    with pytest.raises(LockBusy):
        reset_portfolio(db_session, 1_000.0)


def test_generate_report_maps_busy_lock(db_session, monkeypatch):
    _force_busy(monkeypatch)
    with pytest.raises(LockBusy):
        generate_report(db_session, "daily")


def test_reset_portfolio_still_validates_input(db_session, monkeypatch):
    _force_busy(monkeypatch)
    with pytest.raises(ValueError):
        reset_portfolio(db_session, 0.0)


def test_scheduled_cycle_skips_when_lock_busy(monkeypatch, caplog):
    from app.services import scheduler

    monkeypatch.setattr(scheduler, "run_daily_cycle", _busy_lock)
    caplog.set_level(logging.WARNING, logger=scheduler.__name__)

    scheduler._scheduled_cycle()

    assert "cycle" in caplog.text.lower()


def test_cli_exits_1_when_reports_locked(monkeypatch, capsys):
    from app.reports.cli import main

    _force_busy(monkeypatch)

    assert main(["report", "--kind", "daily"]) == 1
    captured = capsys.readouterr()
    assert "en curso" in captured.err


# --- API mapping ---------------------------------------------------------


def test_run_now_maps_busy_lock_to_409(client, monkeypatch):
    auth = _auth(client)
    _force_busy(monkeypatch)

    response = client.post("/api/scheduler/run-now", headers=auth)

    assert response.status_code == 409


def test_reset_portfolio_maps_busy_lock_to_409(client, monkeypatch):
    auth = _auth(client)
    _force_busy(monkeypatch)

    response = client.post(
        "/api/portfolio/reset",
        headers=auth,
        json={"initial_cash": 10_000.0},
    )

    assert response.status_code == 409
    assert "cartera" in response.json()["detail"].lower()


def test_create_report_maps_busy_lock_to_409(client, monkeypatch):
    auth = _auth(client)
    _force_busy(monkeypatch)

    response = client.post("/api/reports/daily", headers=auth)

    assert response.status_code == 409
    assert "reporte" in response.json()["detail"].lower()
