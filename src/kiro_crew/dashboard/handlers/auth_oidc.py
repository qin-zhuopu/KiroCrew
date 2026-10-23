"""Sign in with the company IAM over OIDC (implicit flow), exchanged for a Crew session.

The IAM token is never used as the dashboard credential. It is verified ONCE
here (RS256 against the IAM JWKS, ``iss``, ``sub``) and, when its subject is the
owner of this gateway, exchanged for an ordinary Crew sign-in link token, so
every existing session property (cookie TTL, refresh chain, IP binding,
revocation) applies unchanged.

Flow, all unauthenticated routes:

* ``GET /api/auth/oidc/login?return=/path`` -- mints a one-time ``state``
  (server-side, plus an HttpOnly cookie) and 302s to the IAM authorize endpoint
  with ``response_type=token`` and a ``redirect_uri`` rebuilt from the URL the
  browser is actually on (forwarded host/proto first). IAM needs no registered
  callback.
* ``GET /api/auth/oidc/callback`` -- IAM returns the token in the query or in
  the fragment. A fragment never reaches a server, so a tokenless hit answers a
  tiny page that moves the fragment into the query and reloads. With the token
  in hand the state is checked (cookie AND server-side, single use), the token
  verified, the owner checked, and the browser sent on to ``<return>?token=``.

The owner (who may sign in) is ``KIROCREW_OIDC_OWNER``; failing that, the digits
of a ``-<digits>.`` label in the request host, and ONLY when that host is one
this gateway was configured to serve (``KIROCREW_CORS_ORIGINS``), because a
Host header is client-chosen. No owner -> OIDC sign-in is off.

Config (env): ``KIROCREW_OIDC_ISSUER``, ``KIROCREW_OIDC_CLIENT_ID`` (both
required to enable), ``KIROCREW_OIDC_AUTHORIZE_URL``, ``KIROCREW_OIDC_JWKS_URL``,
``KIROCREW_OIDC_SCOPE`` (default ``openid``), ``KIROCREW_OIDC_PUBLIC_KEYS``
(a JWKS JSON for offline verification).
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any

from aiohttp import web

logger = logging.getLogger(__name__)

LOGIN_PATH = "/api/auth/oidc/login"
CALLBACK_PATH = "/api/auth/oidc/callback"
STATUS_PATH = "/api/auth/oidc/status"
#: NOT bypassed: the ordinary token gate validates ``?token=`` here and writes the
#: session cookie, exactly as for a ``kirocrew token`` link, before this redirects
#: on. Going through a backend route (not ``<return>?token=``) is what makes it
#: work behind the Vite dev server too, whose token hand-off covers ``/`` only.
FINISH_PATH = "/api/auth/oidc/finish"
STATE_COOKIE = "mc_oidc_state"
STATE_TTL_S = 600
_MAX_STATES = 256
_OWNER_HOST_RE = re.compile(r"-(\d+)\.")
_JWKS_TTL_S = 600


@dataclass(frozen=True)
class OidcSettings:
    issuer: str
    client_id: str
    authorize_url: str
    jwks_url: str
    scope: str
    public_keys: str

    @property
    def enabled(self) -> bool:
        return bool(self.issuer and self.client_id)

    @property
    def authorize_endpoint(self) -> str:
        return self.authorize_url or f"{self.issuer}/authCenter/authenticate"


def settings_from_env(env: dict[str, str] | None = None) -> OidcSettings:
    e = os.environ if env is None else env
    return OidcSettings(
        issuer=e.get("KIROCREW_OIDC_ISSUER", "").strip().rstrip("/"),
        client_id=e.get("KIROCREW_OIDC_CLIENT_ID", "").strip(),
        authorize_url=e.get("KIROCREW_OIDC_AUTHORIZE_URL", "").strip(),
        jwks_url=e.get("KIROCREW_OIDC_JWKS_URL", "").strip(),
        scope=e.get("KIROCREW_OIDC_SCOPE", "").strip() or "openid",
        public_keys=e.get("KIROCREW_OIDC_PUBLIC_KEYS", "").strip(),
    )


def _configured_hosts(env: dict[str, str]) -> set[str]:
    hosts: set[str] = set()
    for origin in env.get("KIROCREW_CORS_ORIGINS", "").split(","):
        netloc = urllib.parse.urlsplit(origin.strip()).netloc
        if netloc:
            hosts.add(netloc.lower())
    return hosts


def request_host(request: web.Request) -> str:
    fwd = (request.headers.get("X-Forwarded-Host") or "").split(",")[0].strip()
    return (fwd or request.host or "").lower()


def request_origin(request: web.Request) -> str:
    """The origin the BROWSER is on, rebuilt from forwarded headers first."""
    host = request_host(request)
    proto = (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip()
    if not proto:
        loopback = re.match(r"^(localhost|127\.0\.0\.1)(:|$)", host) is not None
        proto = request.scheme if loopback else "https"
    return f"{proto}://{host}"


def resolve_owner(request: web.Request, env: dict[str, str] | None = None) -> str:
    """Who may sign in: env first, else a ``-<digits>.`` label of a configured host."""
    e = dict(os.environ if env is None else env)
    owner = e.get("KIROCREW_OIDC_OWNER", "").strip()
    if owner:
        return owner
    host = request_host(request)
    if host not in _configured_hosts(e):
        return ""
    m = _OWNER_HOST_RE.search(host.split(":")[0] + ".")
    return m.group(1) if m else ""


def safe_return_path(raw: str) -> str:
    """Same-origin path only: ``/x`` yes, ``//evil`` / ``https://evil`` / ``\\`` no."""
    if not raw or not raw.startswith("/") or raw.startswith("//") or "\\" in raw:
        return "/"
    if any(ord(c) < 0x20 for c in raw):
        return "/"
    return raw


class _StateStore:
    """One-time login states: issued at login, consumed (once) at callback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._states: dict[str, tuple[float, str]] = {}

    def issue(self, return_path: str) -> str:
        state = secrets.token_urlsafe(24)
        now = time.time()
        with self._lock:
            for k in [k for k, (exp, _r) in self._states.items() if exp < now]:
                del self._states[k]
            while len(self._states) >= _MAX_STATES:
                del self._states[next(iter(self._states))]
            self._states[state] = (now + STATE_TTL_S, return_path)
        return state

    def consume(self, state: str) -> str | None:
        with self._lock:
            entry = self._states.pop(state, None)
        if entry is None or entry[0] < time.time():
            return None
        return entry[1]


_STATES = _StateStore()


class OidcVerifyError(Exception):
    pass


class _JwksCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._at = 0.0
        self._doc: dict[str, Any] | None = None

    def get(self, settings: OidcSettings, *, force: bool = False) -> dict[str, Any]:
        if settings.public_keys:
            try:
                doc = json.loads(settings.public_keys)
            except ValueError as exc:
                raise OidcVerifyError(f"KIROCREW_OIDC_PUBLIC_KEYS is not JSON: {exc}") from exc
            if not isinstance(doc, dict):
                raise OidcVerifyError("KIROCREW_OIDC_PUBLIC_KEYS is not a JWKS object")
            return doc
        with self._lock:
            if not force and self._doc is not None and time.time() - self._at < _JWKS_TTL_S:
                return self._doc
        doc = _fetch_json(settings.jwks_url or _discover_jwks_uri(settings))
        with self._lock:
            self._doc, self._at = doc, time.time()
        return doc


_JWKS = _JwksCache()


def _fetch_json(url: str) -> dict[str, Any]:
    import urllib.request

    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 - configured IAM URL
        data = json.loads(resp.read().decode("utf-8"))
    if not isinstance(data, dict):
        raise OidcVerifyError(f"{url} did not return a JSON object")
    return data


def _discover_jwks_uri(settings: OidcSettings) -> str:
    doc = _fetch_json(f"{settings.issuer}/.well-known/openid-configuration")
    uri = doc.get("jwks_uri")
    if not isinstance(uri, str) or not uri:
        raise OidcVerifyError("discovery document has no jwks_uri")
    return uri


def _rsa_keys(doc: dict[str, Any]) -> list[dict[str, Any]]:
    keys = doc.get("keys")
    return (
        [k for k in keys if isinstance(k, dict) and k.get("kty") == "RSA"]
        if isinstance(keys, list)
        else []
    )


def _b64url(data: str) -> bytes:
    import base64

    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _rsa_verify(jwk: dict[str, Any], signing_input: bytes, signature: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    try:
        n = int.from_bytes(_b64url(str(jwk["n"])), "big")
        e = int.from_bytes(_b64url(str(jwk["e"])), "big")
        key = rsa.RSAPublicNumbers(e, n).public_key()
        key.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())
        return True
    except (InvalidSignature, KeyError, ValueError, TypeError):
        return False


def verify_id_token(token: str, settings: OidcSettings) -> str:
    """Verify an IAM token (RS256, ``iss``, ``sub``); return its subject.

    Blocking (may fetch JWKS): call through ``asyncio.to_thread``. ``exp`` is
    not enforced, as in the IAM integration this mirrors: the token is only
    exchanged, at the moment it comes back from IAM, under a fresh one-time
    state. Uses ``cryptography`` directly (no JWT library dependency).
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise OidcVerifyError("malformed token")
    try:
        header = json.loads(_b64url(parts[0]))
        claims = json.loads(_b64url(parts[1]))
        signature = _b64url(parts[2])
    except (ValueError, TypeError) as exc:
        raise OidcVerifyError(f"malformed token: {exc}") from exc
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise OidcVerifyError("malformed token")
    if header.get("alg") != "RS256":
        raise OidcVerifyError(f"unsupported alg {header.get('alg')!r}")
    kid = header.get("kid")
    signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")

    def _ok(doc: dict[str, Any]) -> bool:
        keys = _rsa_keys(doc)
        matching = [k for k in keys if kid and k.get("kid") == kid] or keys
        return any(_rsa_verify(k, signing_input, signature) for k in matching)

    verified = _ok(_JWKS.get(settings))
    if not verified and not settings.public_keys:
        verified = _ok(_JWKS.get(settings, force=True))
    if not verified:
        raise OidcVerifyError("signature verification failed")
    if settings.issuer and claims.get("iss") != settings.issuer:
        raise OidcVerifyError("iss mismatch")
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise OidcVerifyError("sub missing")
    return sub.strip()


IAM_TOKEN_FILE = "iam_id_token"
JC_ENV_KEY = "IAM_ID_TOKEN"


def store_iam_token(token: str) -> None:
    """Keep the owner's latest IAM id token: ``<data home>/iam_id_token`` (0600)
    and, when ``jc`` is installed, its encrypted env store as ``IAM_ID_TOKEN``.

    Refreshed on every IAM sign-in, so tools reading it get a current token.
    Best-effort: a failure is logged and never fails the sign-in.
    """
    import shutil
    import subprocess

    from kiro_crew.config.paths import config_dir

    try:
        path = config_dir() / IAM_TOKEN_FILE
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(token)
        os.chmod(path, 0o600)
    except OSError:
        logger.warning("could not store the IAM id token", exc_info=True)
    jc = shutil.which("jc")
    if not jc:
        return
    try:
        subprocess.run(
            [jc, "env", "set", JC_ENV_KEY, token],
            capture_output=True,
            timeout=30,
            check=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        logger.warning("could not store the IAM id token in jc env", exc_info=True)


def oidc_login_available(request: web.Request) -> bool:
    return settings_from_env().enabled and bool(resolve_owner(request))


#: ``0`` keeps the sign-in page / banner on screen; anything else (the default)
#: sends a browser with no session straight to IAM when IAM sign-in is usable.
AUTO_REDIRECT_ENV = "KIROCREW_OIDC_AUTO_REDIRECT"


def oidc_auto_redirect(request: web.Request) -> bool:
    if os.environ.get(AUTO_REDIRECT_ENV, "").strip() == "0":
        return False
    return oidc_login_available(request)


def login_url_for(return_path: str) -> str:
    return f"{LOGIN_PATH}?return={urllib.parse.quote(safe_return_path(return_path), safe='')}"


def _audit(request: web.Request, outcome: str, error: str = "") -> None:
    try:
        from kiro_crew.sel import sel

        sel().log_api_access(
            caller=request.remote or "unknown",
            operation="dashboard.oidc_login",
            outcome=outcome,
            source="oidc",
            resources=request.path,
            error=error,
        )
    except Exception:
        logger.warning("could not audit OIDC sign-in", exc_info=True)


def _fail(
    request: web.Request, reason: str, public: str = "Sign-in with IAM failed"
) -> web.Response:
    logger.warning("OIDC sign-in refused: %s", reason)
    _audit(request, "denied", reason)
    body = (
        "<!DOCTYPE html><html><head><meta charset='UTF-8'><title>Sign-in failed</title></head>"
        "<body style='font-family:system-ui;padding:40px'>"
        f"<h1 style='font-size:18px'>{html.escape(public)}</h1>"
        f"<p><a href='{LOGIN_PATH}'>Try again</a></p></body></html>"
    )
    return web.Response(text=body, status=403, content_type="text/html")


async def api_oidc_login(request: web.Request) -> web.StreamResponse:
    settings = settings_from_env()
    if not settings.enabled:
        return _fail(request, "OIDC not configured", "IAM sign-in is not configured")
    if not resolve_owner(request):
        return _fail(request, "no owner for this gateway", "IAM sign-in has no owner configured")
    return_path = safe_return_path(request.query.get("return", "/"))
    state = _STATES.issue(return_path)
    redirect_uri = (
        f"{request_origin(request)}{CALLBACK_PATH}?crew_state={urllib.parse.quote(state)}"
    )
    url = (
        f"{settings.authorize_endpoint}?response_type=token"
        f"&client_id={urllib.parse.quote(settings.client_id)}"
        f"&redirect_uri={urllib.parse.quote(redirect_uri, safe='')}"
        f"&scope={urllib.parse.quote(settings.scope)}"
    )
    resp = web.HTTPFound(url)
    resp.set_cookie(
        STATE_COOKIE,
        state,
        max_age=STATE_TTL_S,
        path=CALLBACK_PATH,
        httponly=True,
        samesite="Lax",
        secure=request_origin(request).startswith("https://"),
    )
    raise resp


# A fragment (#id_token=...) never reaches the server: move it into the query.
_FRAGMENT_PAGE = (
    "<!DOCTYPE html><html><head><meta charset='UTF-8'><title>Signing in…</title></head><body>"
    "<script>(function(){var h=location.hash.slice(1);if(!h){location.replace('"
    + LOGIN_PATH
    + "');return}var q=location.search?location.search+'&'+h:'?'+h;"
    "location.replace(location.pathname+q)})()</script></body></html>"
)


async def api_oidc_callback(request: web.Request) -> web.StreamResponse:
    settings = settings_from_env()
    if not settings.enabled:
        return _fail(request, "OIDC not configured", "IAM sign-in is not configured")
    token = request.query.get("id_token", "")
    if not token:
        return web.Response(
            text=_FRAGMENT_PAGE,
            content_type="text/html",
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    state = request.query.get("crew_state", "")
    if not state or not secrets.compare_digest(state, request.cookies.get(STATE_COOKIE, "") or "-"):
        return _fail(request, "state missing or not bound to this browser")
    return_path = _STATES.consume(state)
    if return_path is None:
        return _fail(request, "state unknown, used or expired")
    try:
        sub = await asyncio.to_thread(verify_id_token, token, settings)
    except Exception as exc:  # verification of any kind failed
        return _fail(request, f"token verification failed: {exc}")
    owner = resolve_owner(request)
    if not owner or sub != owner:
        return _fail(
            request,
            f"subject {sub!r} is not this gateway's owner",
            "This account may not sign in here",
        )

    await asyncio.to_thread(store_iam_token, token)
    from kiro_crew.dashboard.token_auth import MAX_SESSION_TTL_SECS, generate_token

    app_state = request.app.get("state")
    user_id = str(getattr(app_state, "owner_id", "") or "") or "local-app"
    crew_token = generate_token(user_id, ttl_seconds=MAX_SESSION_TTL_SECS, extra={"oidc_sub": sub})
    _audit(request, "success")
    resp = web.HTTPFound(
        f"{FINISH_PATH}?token={urllib.parse.quote(crew_token)}"
        f"&return={urllib.parse.quote(return_path, safe='')}"
    )
    resp.del_cookie(STATE_COOKIE, path=CALLBACK_PATH)
    resp.headers["Referrer-Policy"] = "no-referrer"
    raise resp


async def api_oidc_status(request: web.Request) -> web.Response:
    """Whether the sign-in banner should offer IAM sign-in (no secrets, no owner id)."""
    return web.json_response(
        {
            "available": oidc_login_available(request),
            "auto_redirect": oidc_auto_redirect(request),
            "login_path": LOGIN_PATH,
        }
    )


async def api_oidc_finish(request: web.Request) -> web.StreamResponse:
    """Reached only through the token gate, which has just set the session cookie."""
    # RETURNED, never raised: the gate sets the cookie on the response object
    # the handler hands back, and an exception would skip that.
    resp = web.HTTPFound(safe_return_path(request.query.get("return", "/")))
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


def setup_routes(app: web.Application) -> None:
    app.router.add_get(FINISH_PATH, api_oidc_finish)
    app.router.add_get(STATUS_PATH, api_oidc_status)
    app.router.add_get(LOGIN_PATH, api_oidc_login)
    app.router.add_get(CALLBACK_PATH, api_oidc_callback)
