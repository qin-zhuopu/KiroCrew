"""Tests for the Session Status rows and the KIRO_API_KEY account routes."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from kiro_crew.config import loader
from kiro_crew.dashboard.handlers import account
from kiro_crew.dashboard.handlers import session_status as ss


class _Provider:
    def __init__(self, backend: str, busy: bool) -> None:
        self.backend = backend
        self._busy = busy

    def has_active_turn(self) -> bool:
        return self._busy


def _state(rows, providers, slots):
    sessions = SimpleNamespace(
        runtime_pids=lambda: rows,
        get_provider=lambda k: providers.get(k),
    )
    return SimpleNamespace(sessions=sessions, get_slot=lambda name: slots.get(name))


def test_status_rows_report_backend_pid_busy(monkeypatch):
    monkeypatch.setattr(
        ss, "session_title", lambda key, _g: {"title": f"T-{key}", "slot_key": f"s-{key}"}
    )
    rows = [
        {"key": "a", "agent": "kirocrew", "pid": 11},
        {"key": "b", "agent": "kirocrew", "pid": 12},
        {"key": "Background runtime", "agent": "x", "pid": 13},
    ]
    providers = {"a": _Provider("", False), "b": _Provider("claude", True)}
    slots = {"s-a": SimpleNamespace(running=False), "s-b": SimpleNamespace(running=False)}
    out = ss.build_session_status(_state(rows, providers, slots))
    by = {r["key"]: r for r in out}
    assert by["a"]["backend"] == "kiro" and by["a"]["busy"] is False and by["a"]["pid"] == 11
    assert by["b"]["backend"] == "claude" and by["b"]["busy"] is True
    assert by["a"]["resettable"] is True
    # A companion runtime has no session to reset.
    assert by["Background runtime"]["resettable"] is False


def test_slot_running_counts_as_busy(monkeypatch):
    monkeypatch.setattr(ss, "session_title", lambda key, _g: {"title": key, "slot_key": "s"})
    out = ss.build_session_status(
        _state(
            [{"key": "a", "pid": 1}],
            {"a": _Provider("kiro", False)},
            {"s": SimpleNamespace(running=True)},
        )
    )
    assert out[0]["busy"] is True


class _Req:
    def __init__(self, body):
        self._body = body

    async def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


def _run(coro):
    return asyncio.run(coro)


def test_kiro_key_post_writes_env_and_get_reports_set(tmp_path, monkeypatch):
    ep = tmp_path / ".env"
    ep.write_text("OTHER=1\n", encoding="utf-8")
    monkeypatch.setattr(loader, "env_path", lambda: ep)
    monkeypatch.setattr(
        account, "read_env_file_credential", lambda k: loader.read_env_file_credential(k, ep)
    )
    monkeypatch.setattr(
        account, "set_env_file_credential", lambda k, v: loader.set_env_file_credential(k, v, ep)
    )

    resp = _run(account.api_account_kiro_api_key_post(_Req({"api_key": "  ksk-new  "})))
    assert resp.status == 200
    text = ep.read_text(encoding="utf-8")
    assert "KIRO_API_KEY=ksk-new" in text and "OTHER=1" in text
    # The response never repeats the secret.
    assert b"ksk-new" not in resp.body

    got = _run(account.api_account_kiro_api_key_get(_Req(None)))
    assert b'"set": true' in got.body


def test_kiro_key_post_rejects_empty_and_multiline(tmp_path, monkeypatch):
    monkeypatch.setattr(
        account, "set_env_file_credential", lambda k, v: (_ for _ in ()).throw(AssertionError)
    )
    assert _run(account.api_account_kiro_api_key_post(_Req({"api_key": ""}))).status == 400
    assert _run(account.api_account_kiro_api_key_post(_Req({"api_key": "a\nB=1"}))).status == 400
    assert _run(account.api_account_kiro_api_key_post(_Req(ValueError()))).status == 400


def _kas(host_auth):
    p = _Provider("kas", False)
    p._client = SimpleNamespace(_runtime=SimpleNamespace(_kas_host_auth=host_auth))
    return p


def test_uses_api_key_follows_spawn_env_rules():
    # kiro-cli always gets the key; a foreign harness never does.
    assert ss._uses_api_key("kiro", _Provider("", False)) is True
    assert ss._uses_api_key("claude", _Provider("claude", False)) is False
    # KAS: cli-owned relay (vault held no identity) gets it; Crew-owned does not.
    assert ss._uses_api_key("kas", _kas(False)) is True
    assert ss._uses_api_key("kas", _kas(True)) is False
    # A KAS runtime that cannot be read is unknown, not a guess.
    assert ss._uses_api_key("kas", _Provider("kas", False)) is None
