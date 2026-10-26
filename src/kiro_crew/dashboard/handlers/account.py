"""The owner's own account: employee id, and the IAM password kept in `jc`.

Two reads and one write, all behind the ordinary token gate — this is the
dashboard's own header and settings page, so nothing here is reachable without
a session and nothing here is exempted in ``token_auth``.

* ``GET /api/account/me`` — the employee id ``resolve_owner`` derives for this
  gateway (env, else a ``-<digits>.`` label of a configured host). Empty when
  this gateway has no owner; the header then shows no id rather than a guess.
* ``GET /api/account/iam-password`` — WHETHER ``jc`` holds ``ACPS_PASSWORD``.
  Never its value: the answer is two booleans, so the write-only field in the
  UI can say "saved" without ever having received a secret.
* ``POST /api/account/iam-password`` — hand the typed password to
  ``jc env set ACPS_PASSWORD`` and forget it. The gateway never stores it, so
  there is nothing to read back; see ``auth_oidc.store_iam_token`` for the same
  hand-off.

``jc`` is an optional host tool, so its absence is a reported state
(``jc_available: false`` / 503) and not an error: a gateway on a machine
without it still serves the page.
"""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import subprocess
from typing import Any

from aiohttp import web

from kiro_crew.config.loader import (
    CRED_KIRO_API_KEY,
    read_env_file_credential,
    set_env_file_credential,
)
from kiro_crew.dashboard.handlers.auth_oidc import resolve_owner

logger = logging.getLogger(__name__)

ME_PATH = "/api/account/me"
IAM_PASSWORD_PATH = "/api/account/iam-password"
KIRO_API_KEY_PATH = "/api/account/kiro-api-key"

#: The env name ``jc`` stores the IAM password under, and the only name these
#: routes ever touch.
IAM_PASSWORD_ENV_KEY = "ACPS_PASSWORD"
#: Upper bound on a password the CLI will accept as one argument. A document
#: past it is a paste mistake, not a credential; refusing it before spawning
#: ``jc`` keeps a megabyte off the command line.
_MAX_PASSWORD_LEN = 256
#: Upper bound on a model API key. A real key is well under this; past it is a
#: paste mistake, not a credential.
_MAX_API_KEY_LEN = 4096
_JC_TIMEOUT_S = 30


async def api_account_me(request: web.Request) -> web.Response:
    """The signed-in owner's employee id, or "" when this gateway has no owner."""
    return web.json_response({"employee_id": resolve_owner(request)})


def _jc_env_get(jc: str) -> bool:
    """Whether ``jc env get`` reports a non-empty value. Blocking; to_thread only."""
    try:
        proc = subprocess.run(
            [jc, "env", "get", IAM_PASSWORD_ENV_KEY],
            capture_output=True,
            timeout=_JC_TIMEOUT_S,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError):
        logger.warning("could not read the IAM password state from jc env", exc_info=True)
        return False
    if proc.returncode != 0:
        return False
    return _extract_value(proc.stdout)


def _extract_value(stdout: str) -> bool:
    """True when ``jc env get``'s JSON answer carries a non-empty ``data.value``.

    Only the emptiness of the value is read; the parsed document is dropped, so
    no path here can carry the secret into a response.
    """
    try:
        doc: Any = json.loads(stdout)
    except (ValueError, TypeError):
        return False
    if not isinstance(doc, dict):
        return False
    data = doc.get("data")
    if not isinstance(data, dict):
        return False
    value = data.get("value")
    return isinstance(value, str) and value.strip() != ""


async def api_account_iam_password_get(request: web.Request) -> web.Response:
    jc = shutil.which("jc")
    if not jc:
        return web.json_response({"saved": False, "jc_available": False})
    saved = await asyncio.to_thread(_jc_env_get, jc)
    return web.json_response({"saved": saved, "jc_available": True})


async def api_account_iam_password_post(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        body = None
    password = body.get("password") if isinstance(body, dict) else None
    if not isinstance(password, str) or not password:
        return web.json_response({"error": "password required"}, status=400)
    if len(password) > _MAX_PASSWORD_LEN:
        return web.json_response({"error": "password too long"}, status=400)
    jc = shutil.which("jc")
    if not jc:
        return web.json_response({"error": "jc not installed"}, status=503)
    try:
        # The password is one ARGUMENT of an argument list, never a shell string:
        # a shell would treat every metacharacter in it as syntax.
        await asyncio.to_thread(
            subprocess.run,
            [jc, "env", "set", IAM_PASSWORD_ENV_KEY, password],
            capture_output=True,
            timeout=_JC_TIMEOUT_S,
            check=True,
            encoding="utf-8",
            errors="replace",
        )
    except (OSError, subprocess.SubprocessError) as exc:
        # Deliberately NOT ``exc_info``: ``check=True`` raises ``CalledProcessError``,
        # whose message quotes the command line — whose last argument IS the
        # password. Logging its type names the failure without echoing the secret.
        logger.warning(
            "could not store the IAM password in jc env: %s",
            type(exc).__name__,
        )
        return web.json_response({"error": "could not save"}, status=500)
    return web.json_response({"saved": True})


async def api_account_kiro_api_key_get(request: web.Request) -> web.Response:
    """GET /api/account/kiro-api-key — WHETHER the data-home ``.env`` holds a key.

    Never its value: the answer is one boolean, so the write-only field in the
    UI can say "set" without the secret ever leaving the host. Mirrors the IAM
    password GET exactly.
    """
    value = await asyncio.to_thread(read_env_file_credential, CRED_KIRO_API_KEY)
    return web.json_response({"set": bool(value and value.strip())})


async def api_account_kiro_api_key_post(request: web.Request) -> web.Response:
    """POST /api/account/kiro-api-key — write ``KIRO_API_KEY`` to the data-home ``.env``.

    Upserts the one line and forgets it; the gateway never returns it. The new
    value does NOT reach already-running kiro-cli processes — the credential is
    read only when a child is spawned — so the response says so with
    ``takes_effect: "next_spawn"``, which the UI turns into the "restart the
    session / container for it to take effect" note. The caller (the session
    status page) pairs this with a per-session reset for a live rotation.
    """
    try:
        body = await request.json()
    except Exception:
        body = None
    api_key = body.get("api_key") if isinstance(body, dict) else None
    if not isinstance(api_key, str) or not api_key.strip():
        return web.json_response({"error": "api_key required"}, status=400)
    api_key = api_key.strip()
    if len(api_key) > _MAX_API_KEY_LEN:
        return web.json_response({"error": "api_key too long"}, status=400)
    # A newline would corrupt the one-line-per-entry .env, letting a pasted value
    # forge a second KEY=VALUE. Reject rather than silently truncate.
    if "\n" in api_key or "\r" in api_key:
        return web.json_response({"error": "api_key must be a single line"}, status=400)
    try:
        await asyncio.to_thread(set_env_file_credential, CRED_KIRO_API_KEY, api_key)
    except OSError as exc:
        # Never ``exc_info`` / the value: a traceback or lock message must not
        # risk echoing the secret. Name the failure type only.
        logger.warning("could not store KIRO_API_KEY in .env: %s", type(exc).__name__)
        return web.json_response({"error": "could not save"}, status=500)
    return web.json_response({"set": True, "takes_effect": "next_spawn"})


def setup_routes(app: web.Application) -> None:
    app.router.add_get(ME_PATH, api_account_me)
    app.router.add_get(IAM_PASSWORD_PATH, api_account_iam_password_get)
    app.router.add_post(IAM_PASSWORD_PATH, api_account_iam_password_post)
    app.router.add_get(KIRO_API_KEY_PATH, api_account_kiro_api_key_get)
    app.router.add_post(KIRO_API_KEY_PATH, api_account_kiro_api_key_post)
