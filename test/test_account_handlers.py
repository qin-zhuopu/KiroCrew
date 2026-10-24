"""HTTP contract for the owner's account surface: employee id, IAM password.

Driven through a real aiohttp test client rather than faked request objects,
because two of the three properties here are properties of the ROUTE: the paths
the frontend calls, and the fact that nothing was added to the token gate's
bypass lists to get there. ``jc`` and ``subprocess.run`` are both monkeypatched,
so no test depends on the host having the CLI or on what its env store holds.

The password is only ever written, never read back — every assertion about a
response is also an assertion that the secret is absent from it.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from kiro_crew.dashboard import token_auth
from kiro_crew.dashboard.handlers import account

JC = "/usr/local/bin/jc"
PASSWORD = "s3cr3t-p@ss|with&meta"


def _app() -> web.Application:
    app = web.Application()
    account.setup_routes(app)
    return app


def _completed(*, returncode: int = 0, stdout: str = "") -> Any:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


def _jc_env(monkeypatch, *, which: Any = JC, run: Any = None) -> None:
    """Pin ``jc``'s presence and its subprocess behaviour for one test."""
    monkeypatch.setattr("shutil.which", lambda name, **kw: which)
    if run is not None:
        monkeypatch.setattr(subprocess, "run", run)


# ---------------------------------------------------------------- me


@pytest.mark.asyncio
async def test_me_reports_the_owner_from_the_env(monkeypatch) -> None:
    monkeypatch.setenv("KIROCREW_OIDC_OWNER", "14409")
    async with TestClient(TestServer(_app())) as client:
        resp = await client.get(account.ME_PATH)
        assert resp.status == 200
        assert await resp.json() == {"employee_id": "14409"}


@pytest.mark.asyncio
async def test_me_is_empty_when_this_gateway_has_no_owner(monkeypatch) -> None:
    # An empty string, not a 404 or a guessed id: the header shows no badge.
    monkeypatch.delenv("KIROCREW_OIDC_OWNER", raising=False)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.get(account.ME_PATH, headers={"Host": "kc.example.cn"})
        assert resp.status == 200
        assert await resp.json() == {"employee_id": ""}


@pytest.mark.asyncio
async def test_account_routes_stay_behind_the_token_gate() -> None:
    # The header reads this on every load, so the temptation is to exempt it.
    # An unauthenticated caller learning "14409" has the owner's employee id,
    # which is the username half of the IAM login this very page stores.
    for path in (account.ME_PATH, account.IAM_PASSWORD_PATH):
        assert path not in token_auth._BYPASS_EXACT
        assert path not in token_auth._BYPASS_PREFIXES
        for method in ("GET", "POST"):
            assert token_auth._BYPASS_EXACT_METHODS.get(path) is None, f"{method} {path}"
            assert not token_auth.is_csrf_exempt(path, method)


# ------------------------------------------------------- password read


@pytest.mark.asyncio
async def test_get_password_without_jc_reports_it_unavailable(monkeypatch) -> None:
    # A host without the CLI is a supported state, not a broken page: nothing
    # spawns, and the UI can say so instead of erroring.
    _jc_env(monkeypatch, which=None)

    def _boom(*a: Any, **kw: Any) -> Any:
        raise AssertionError("must not spawn jc when it is not installed")

    monkeypatch.setattr(subprocess, "run", _boom)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.get(account.IAM_PASSWORD_PATH)
        assert resp.status == 200
        assert await resp.json() == {"saved": False, "jc_available": False}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "proc,expected",
    [
        (_completed(stdout=json.dumps({"data": {"value": "hunter2"}})), True),
        # Never-saved and saved-empty answer the same way, and both are the
        # truth the UI needs; the value itself is dropped either way.
        (_completed(stdout=json.dumps({"data": {"value": "   "}})), False),
        (_completed(stdout=json.dumps({"data": {"value": ""}})), False),
        (_completed(stdout=json.dumps({"data": None})), False),
        (_completed(stdout="not json"), False),
        (_completed(returncode=1, stdout=json.dumps({"data": {"value": "x"}})), False),
    ],
)
async def test_get_password_reads_only_whether_a_value_exists(
    monkeypatch, proc: Any, expected: bool
) -> None:
    _jc_env(monkeypatch, run=lambda argv, **kw: proc)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.get(account.IAM_PASSWORD_PATH)
        assert resp.status == 200
        body = await resp.json()
        assert body == {"saved": expected, "jc_available": True}
        # The read path is the one place a value COULD come back, so say plainly
        # that it does not — whatever the CLI returned.
        assert "hunter2" not in json.dumps(body)
        assert "value" not in json.dumps(body)


@pytest.mark.asyncio
async def test_get_password_survives_a_failing_probe(monkeypatch) -> None:
    # jc installed but refusing to answer is "not saved", never a 500: the page
    # still renders, and a probe is not worth an error state.
    def _run(argv, **kw):
        raise OSError("jc is not executable")

    _jc_env(monkeypatch, run=_run)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.get(account.IAM_PASSWORD_PATH)
        assert resp.status == 200
        assert await resp.json() == {"saved": False, "jc_available": True}


# ------------------------------------------------------ password write


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    [
        {},
        {"password": ""},
        {"password": None},
        {"password": 1234},
        {"password": ["a"]},
        {"not_password": "x"},
        None,
    ],
)
async def test_post_refuses_a_missing_or_non_string_password(monkeypatch, body: Any) -> None:
    # 400 BEFORE resolving jc, so a malformed body cannot be masked by a 503 and
    # so nothing spawns for a request that was never a save.
    _jc_env(monkeypatch, which=None)

    def _boom(*a: Any, **kw: Any) -> Any:
        raise AssertionError("must not spawn jc for a refused body")

    monkeypatch.setattr(subprocess, "run", _boom)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.post(
            account.IAM_PASSWORD_PATH,
            data="" if body is None else json.dumps(body),
            headers={"Content-Type": "application/json"},
        )
        assert resp.status == 400
        assert await resp.json() == {"error": "password required"}


@pytest.mark.asyncio
async def test_post_refuses_an_oversized_password(monkeypatch) -> None:
    def _boom(*a: Any, **kw: Any) -> Any:
        raise AssertionError("must not spawn jc for an oversized password")

    _jc_env(monkeypatch, run=_boom)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.post(
            account.IAM_PASSWORD_PATH, json={"password": "x" * (account._MAX_PASSWORD_LEN + 1)}
        )
        assert resp.status == 400


@pytest.mark.asyncio
async def test_post_without_jc_says_so(monkeypatch) -> None:
    _jc_env(monkeypatch, which=None)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.post(account.IAM_PASSWORD_PATH, json={"password": PASSWORD})
        assert resp.status == 503
        assert await resp.json() == {"error": "jc not installed"}


@pytest.mark.asyncio
async def test_post_hands_the_password_to_jc_as_one_argument(monkeypatch) -> None:
    seen: list[tuple[list[str], dict[str, Any]]] = []

    def _run(argv, **kw):
        seen.append((list(argv), dict(kw)))
        return _completed(stdout="ok")

    _jc_env(monkeypatch, run=_run)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.post(account.IAM_PASSWORD_PATH, json={"password": PASSWORD})
        assert resp.status == 200
        assert await resp.json() == {"saved": True}
    assert len(seen) == 1
    argv, kw = seen[0]
    assert argv == [JC, "env", "set", "ACPS_PASSWORD", PASSWORD]
    assert kw.get("check") is True
    # A shell would re-tokenise every metacharacter inside the password.
    assert not kw.get("shell")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "boom",
    [
        subprocess.CalledProcessError(returncode=1, cmd=[JC, "env", "set", "ACPS_PASSWORD"]),
        subprocess.TimeoutExpired(cmd=[JC, "env", "set"], timeout=30),
        OSError("no such file"),
    ],
)
async def test_post_reports_a_failed_save(monkeypatch, boom: Exception, caplog) -> None:
    # CalledProcessError's str() QUOTES the command line, whose last argument is
    # the password — which is why the handler logs the exception type instead of
    # the traceback. caplog is how that choice is pinned.
    def _run(argv, **kw):
        raise boom

    _jc_env(monkeypatch, run=_run)
    with caplog.at_level("DEBUG", logger="kiro_crew.dashboard.handlers.account"):
        async with TestClient(TestServer(_app())) as client:
            resp = await client.post(account.IAM_PASSWORD_PATH, json={"password": PASSWORD})
            assert resp.status == 500
            assert await resp.json() == {"error": "could not save"}
    assert PASSWORD not in caplog.text


@pytest.mark.asyncio
async def test_no_response_body_ever_carries_the_password(monkeypatch) -> None:
    # The one invariant the endpoint exists to hold, asserted across every
    # status it can answer with, including the 200 that follows a successful
    # write of this exact string.
    _jc_env(monkeypatch, run=lambda argv, **kw: _completed(stdout="ok"))
    bodies: list[str] = []
    async with TestClient(TestServer(_app())) as client:
        for call in (
            lambda: client.get(account.ME_PATH),
            lambda: client.get(account.IAM_PASSWORD_PATH),
            lambda: client.post(account.IAM_PASSWORD_PATH, json={"password": PASSWORD}),
            lambda: client.post(account.IAM_PASSWORD_PATH, json={}),
            lambda: client.post(account.IAM_PASSWORD_PATH, json={"password": "x" * 300}),
        ):
            resp = await call()
            bodies.append(await resp.text())
    joined = "\n".join(bodies)
    assert PASSWORD not in joined
    # Positive control: one of those bodies IS the successful save, so the
    # assertion above is reading a response that really did receive the secret.
    assert '"saved": true' in joined
