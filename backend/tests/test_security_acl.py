"""Tests for Windows key-permission hardening."""

from __future__ import annotations

from pathlib import Path

import app.core.crypto as crypto
import app.core.security as security


def test_harden_key_permissions_invokes_icacls(monkeypatch, tmp_path):
    calls: list[list[str]] = []

    def fake_run(args, **kwargs):
        calls.append(list(args))
        return None

    monkeypatch.setattr(crypto.os, "name", "nt")
    monkeypatch.setenv("USERNAME", "tester")
    monkeypatch.setattr(crypto.subprocess, "run", fake_run)

    crypto.harden_key_permissions(tmp_path / "keys" / "secret.key")
    crypto.harden_key_permissions(tmp_path / "keys", is_dir=True)

    assert len(calls) == 2
    assert calls[0][0] == "icacls"
    assert "/inheritance:r" in calls[0]
    assert "/grant:r" in calls[0]
    assert calls[0][4] == "tester:(R,W)"
    assert calls[1][4] == "tester:(OI)(CI)(R,W)"


def test_harden_key_permissions_logs_nonzero_icacls(
    monkeypatch, tmp_path, caplog
):
    class Completed:
        returncode = 1

    monkeypatch.setattr(crypto.os, "name", "nt")
    monkeypatch.setenv("USERNAME", "tester")
    monkeypatch.setattr(
        crypto.subprocess,
        "run",
        lambda *args, **kwargs: Completed(),
    )

    with caplog.at_level("WARNING"):
        crypto.harden_key_permissions(tmp_path / "secret.key")

    assert any(
        "icacls could not harden" in record.message
        for record in caplog.records
    )


def test_harden_key_permissions_skips_non_windows(monkeypatch):
    calls: list[object] = []
    monkeypatch.setattr(crypto.os, "name", "posix")
    monkeypatch.setattr(
        crypto.subprocess, "run", lambda *args, **kwargs: calls.append(args)
    )

    crypto.harden_key_permissions(Path("keys"))

    assert calls == []


def test_key_creation_hardens_directory_and_file(monkeypatch, tmp_path):
    calls: list[tuple[Path, bool]] = []

    def fake_harden(path, *, is_dir=False):
        calls.append((Path(path), is_dir))

    keys_dir = tmp_path / "keys"
    monkeypatch.setattr(crypto.settings, "keys_dir", keys_dir)
    monkeypatch.delenv("TRADEO_SECRET_KEY", raising=False)
    monkeypatch.setattr(crypto, "harden_key_permissions", fake_harden)

    key = crypto._get_key()

    assert key
    assert calls[0] == (keys_dir, True)
    assert calls[1] == (keys_dir / "secret.key", False)


def test_existing_key_file_is_hardened(monkeypatch, tmp_path):
    calls: list[tuple[Path, bool]] = []
    keys_dir = tmp_path / "keys"
    keys_dir.mkdir()
    key_path = keys_dir / "secret.key"
    key_path.write_bytes(b"existing-key")

    monkeypatch.setattr(crypto.settings, "keys_dir", keys_dir)
    monkeypatch.delenv("TRADEO_SECRET_KEY", raising=False)
    monkeypatch.setattr(
        crypto,
        "harden_key_permissions",
        lambda path, *, is_dir=False: calls.append((Path(path), is_dir)),
    )

    assert crypto._get_key() == b"existing-key"
    assert calls == [(keys_dir, True), (key_path, False)]


def test_jwt_key_creation_hardens_directory_and_file(monkeypatch, tmp_path):
    calls: list[tuple[Path, bool]] = []
    keys_dir = tmp_path / "keys"

    monkeypatch.setattr(security.settings, "keys_dir", keys_dir)
    monkeypatch.delenv("TRADEO_JWT_KEY", raising=False)
    monkeypatch.setattr(
        security,
        "harden_key_permissions",
        lambda path, *, is_dir=False: calls.append((Path(path), is_dir)),
    )

    key = security._get_jwt_key()

    assert len(key) == 32
    assert calls == [
        (keys_dir, True),
        (keys_dir / "jwt.key", False),
    ]
