"""IAM (OIDC) sign-in: owner resolution, state, token verification, exchange."""

from __future__ import annotations

import json
import time
import urllib.parse
from typing import Any
from unittest.mock import MagicMock

import jwt
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from kiro_crew.dashboard.handlers import auth_oidc

ISSUER = "https://iam.example/idp"


@pytest.fixture()
def keypair() -> tuple[Any, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(RSAAlgorithm.to_jwk(key.public_key()))
    jwk["kid"] = "k1"
    return key, json.dumps({"keys": [jwk]})


@pytest.fixture()
def oidc_env(monkeypatch, keypair) -> Any:
    _key, jwks = keypair
    for k, v in {
        "KIROCREW_OIDC_ISSUER": ISSUER,
        "KIROCREW_OIDC_CLIENT_ID": "crew",
        "KIROCREW_OIDC_PUBLIC_KEYS": jwks,
        "KIROCREW_OIDC_OWNER": "14409",
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(auth_oidc, "_audit", lambda *a, **k: None)
    return keypair


def _token(key: Any, sub: str = "14409", iss: str = ISSUER, kid: str = "k1") -> str:
    return jwt.encode(
        {"sub": sub, "iss": iss, "iat": int(time.time())},
        key,
        algorithm="RS256",
        headers={"kid": kid},
    )


def _req(host: str, headers: dict[str, str] | None = None) -> Any:
    r = MagicMock()
    h = {"X-Forwarded-Host": host, **(headers or {})}
    r.headers = h
    r.host = host
    r.scheme = "http"
    return r


def test_owner_env_wins() -> None:
    assert auth_oidc.resolve_owner(_req("a-999.x.cn"), {"KIROCREW_OIDC_OWNER": "1"}) == "1"


def test_owner_from_configured_host_only() -> None:
    env = {"KIROCREW_CORS_ORIGINS": "https://kc-14409.gb10.example.cn"}
    assert auth_oidc.resolve_owner(_req("kc-14409.gb10.example.cn"), env) == "14409"
    # A host the gateway was not configured for is client-chosen: refused.
    assert auth_oidc.resolve_owner(_req("kc-99999.gb10.example.cn"), env) == ""
    assert auth_oidc.resolve_owner(_req("kc.gb10.example.cn"), {}) == ""


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("/chat?x=1", "/chat?x=1"),
        ("//evil.com", "/"),
        ("https://evil", "/"),
        ("/a\\b", "/"),
        ("", "/"),
    ],
)
def test_safe_return_path(raw: str, expected: str) -> None:
    assert auth_oidc.safe_return_path(raw) == expected


def test_origin_prefers_forwarded() -> None:
    r = _req("kc.example.cn", {"X-Forwarded-Proto": "https"})
    assert auth_oidc.request_origin(r) == "https://kc.example.cn"


def test_verify_accepts_good_and_rejects_bad(oidc_env) -> None:
    key, _ = oidc_env
    s = auth_oidc.settings_from_env()
    assert auth_oidc.verify_id_token(_token(key), s) == "14409"
    with pytest.raises(auth_oidc.OidcVerifyError):
        auth_oidc.verify_id_token(_token(key, iss="https://other"), s)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(auth_oidc.OidcVerifyError):
        auth_oidc.verify_id_token(_token(other), s)
    hs = jwt.encode({"sub": "14409", "iss": ISSUER}, "secret", algorithm="HS256")
    with pytest.raises(auth_oidc.OidcVerifyError):
        auth_oidc.verify_id_token(hs, s)


def _app() -> web.Application:
    app = web.Application()
    app["state"] = MagicMock(owner_id="owner-user")
    auth_oidc.setup_routes(app)
    return app


HOST = {"Host": "kc.example.cn", "X-Forwarded-Proto": "https"}


async def _login(client: TestClient) -> str:
    resp = await client.get(
        auth_oidc.LOGIN_PATH + "?return=/chat", headers=HOST, allow_redirects=False
    )
    assert resp.status == 302
    loc = urllib.parse.urlsplit(resp.headers["Location"])
    q = urllib.parse.parse_qs(loc.query)
    assert loc.path == "/idp/authCenter/authenticate"
    assert q["response_type"] == ["token"] and q["client_id"] == ["crew"]
    redirect = urllib.parse.urlsplit(q["redirect_uri"][0])
    assert f"{redirect.scheme}://{redirect.netloc}" == "https://kc.example.cn"
    return urllib.parse.parse_qs(redirect.query)["crew_state"][0]


@pytest.mark.asyncio
async def test_full_flow_exchanges_for_crew_token(oidc_env, monkeypatch) -> None:
    key, _ = oidc_env
    minted: dict[str, Any] = {}

    def _gen(user_id: str, **kw: Any) -> str:
        minted.update(user=user_id, **kw)
        return "CREWTOKEN"

    monkeypatch.setattr("kiro_crew.dashboard.token_auth.generate_token", _gen)
    stored: list[str] = []
    monkeypatch.setattr(auth_oidc, "store_iam_token", stored.append)
    async with TestClient(TestServer(_app())) as client:
        state = await _login(client)
        client.session.cookie_jar.update_cookies(
            {auth_oidc.STATE_COOKIE: state}, response_url=client.make_url(auth_oidc.CALLBACK_PATH)
        )
        url = f"{auth_oidc.CALLBACK_PATH}?crew_state={state}&id_token={_token(key)}"
        resp = await client.get(url, headers=HOST, allow_redirects=False)
        assert resp.status == 302
        assert resp.headers["Location"] == f"{auth_oidc.FINISH_PATH}?token=CREWTOKEN&return=/chat"
        assert minted["user"] == "owner-user" and minted["extra"] == {"oidc_sub": "14409"}
        assert (
            stored == [_token(key).split(".")[0] + stored[0][len(_token(key).split(".")[0]) :]]
            and len(stored) == 1
        )
        # Single use: the same state cannot sign in twice.
        again = await client.get(url, headers=HOST, allow_redirects=False)
        assert again.status == 403


@pytest.mark.asyncio
async def test_wrong_subject_and_unbound_state_refused(oidc_env) -> None:
    key, _ = oidc_env
    async with TestClient(TestServer(_app())) as client:
        state = await _login(client)
        # No state cookie: a token planted from another browser is refused.
        resp = await client.get(
            f"{auth_oidc.CALLBACK_PATH}?crew_state={state}&id_token={_token(key)}",
            headers=HOST,
            allow_redirects=False,
        )
        assert resp.status == 403
        state = await _login(client)
        client.session.cookie_jar.update_cookies(
            {auth_oidc.STATE_COOKIE: state}, response_url=client.make_url(auth_oidc.CALLBACK_PATH)
        )
        resp = await client.get(
            f"{auth_oidc.CALLBACK_PATH}?crew_state={state}&id_token={_token(key, sub='99999')}",
            headers=HOST,
            allow_redirects=False,
        )
        assert resp.status == 403


@pytest.mark.asyncio
async def test_fragment_page_and_status(oidc_env) -> None:
    async with TestClient(TestServer(_app())) as client:
        resp = await client.get(auth_oidc.CALLBACK_PATH + "?crew_state=x", headers=HOST)
        assert resp.status == 200 and "location.hash" in await resp.text()
        st = await (await client.get(auth_oidc.STATUS_PATH, headers=HOST)).json()
        assert st["available"] is True


@pytest.mark.asyncio
async def test_disabled_without_config(monkeypatch) -> None:
    monkeypatch.delenv("KIROCREW_OIDC_ISSUER", raising=False)
    monkeypatch.setattr(auth_oidc, "_audit", lambda *a, **k: None)
    async with TestClient(TestServer(_app())) as client:
        resp = await client.get(auth_oidc.LOGIN_PATH, allow_redirects=False)
        assert resp.status == 403
        st = await (await client.get(auth_oidc.STATUS_PATH)).json()
        assert st["available"] is False


@pytest.mark.asyncio
async def test_finish_redirects_only_same_origin() -> None:
    async with TestClient(TestServer(_app())) as client:
        r = await client.get(
            auth_oidc.FINISH_PATH + "?return=%2F%2Fevil.com", allow_redirects=False
        )
        assert r.headers["Location"] == "/"
        r = await client.get(auth_oidc.FINISH_PATH + "?return=%2Fchat", allow_redirects=False)
        assert r.headers["Location"] == "/chat"


@pytest.mark.asyncio
async def test_status_reports_auto_redirect(oidc_env, monkeypatch) -> None:
    async with TestClient(TestServer(_app())) as client:
        st = await (await client.get(auth_oidc.STATUS_PATH, headers=HOST)).json()
        assert st["auto_redirect"] is True
        monkeypatch.setenv(auth_oidc.AUTO_REDIRECT_ENV, "0")
        st = await (await client.get(auth_oidc.STATUS_PATH, headers=HOST)).json()
        assert st["auto_redirect"] is False and st["available"] is True


def test_login_url_for_keeps_only_same_origin() -> None:
    assert auth_oidc.login_url_for("/chat?x=1") == auth_oidc.LOGIN_PATH + "?return=%2Fchat%3Fx%3D1"
    assert auth_oidc.login_url_for("//evil") == auth_oidc.LOGIN_PATH + "?return=%2F"


def test_store_iam_token_writes_file_and_jc(tmp_path, monkeypatch) -> None:
    import subprocess

    monkeypatch.setattr("kiro_crew.config.paths.config_dir", lambda: tmp_path)
    calls: list[list[str]] = []
    monkeypatch.setattr("shutil.which", lambda n: "/usr/local/bin/jc")
    monkeypatch.setattr(subprocess, "run", lambda argv, **kw: calls.append(argv))
    auth_oidc.store_iam_token("eyJ.tok.sig")
    f = tmp_path / "iam_id_token"
    assert f.read_text() == "eyJ.tok.sig" and (f.stat().st_mode & 0o777) == 0o600
    assert calls == [["/usr/local/bin/jc", "env", "set", "IAM_ID_TOKEN", "eyJ.tok.sig"]]
