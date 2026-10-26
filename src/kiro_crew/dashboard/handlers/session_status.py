"""Handler for ``GET /api/sessions/status`` — the Session Status page.

One row per LIVE session the gateway holds, with the three facts an operator
needs before rotating the kiro-cli credential (``KIRO_API_KEY``):

* ``backend`` — which harness runs it (``kiro``, ``claude``, ...), because only a
  kiro-family process reads ``KIRO_API_KEY`` at all;
* ``pid`` — whether it has a live process (``null`` = no process right now);
* ``busy`` — whether a turn is in flight, because resetting a busy session would
  lose that turn, so the page only offers the reset on an idle one (the reset
  route refuses a busy one with 409 anyway).

Cheap on purpose: no ``/proc`` sampling, only in-memory reads of the session
registry, so the page can poll it. Sessions with no live provider (closed tabs,
history) are not here; they hold no process and so never carry a stale key.
"""

from __future__ import annotations

import logging
from typing import Any

from aiohttp import web

from kiro_crew.acp.types import ACP_BACKEND_KAS, ACP_BACKEND_KIRO
from kiro_crew.dashboard.session_memory import session_title

logger = logging.getLogger(__name__)

#: Display id for the kiro-cli backend, whose wire id is the EMPTY string
#: (``ACP_BACKEND_KIRO``); an empty field would read as "unknown" on the page.
KIRO_BACKEND_LABEL = "kiro"


def _backend_of(provider: Any) -> str | None:
    """The ACP backend serving *provider* (``"kiro"`` for kiro-cli), or ``None``.

    Identity is positive: the empty string IS kiro's backend id, so it maps to
    ``"kiro"``; only an absent or unreadable attribute is unknown.
    """
    for obj in (provider, getattr(provider, "_client", None)):
        if obj is None:
            continue
        try:
            value = getattr(obj, "backend", None)
        except Exception:  # noqa: BLE001 - a status read must never raise
            value = None
        if isinstance(value, str):
            return KIRO_BACKEND_LABEL if value == ACP_BACKEND_KIRO else value
    return None


def _runtime_of(provider: Any) -> Any:
    """The ACP runtime behind *provider*, the same walk ``runtime_pids`` does."""
    client = getattr(provider, "_client", None) or provider
    return getattr(client, "_runtime", None)


def _uses_api_key(backend: str | None, provider: Any) -> bool | None:
    """Whether this process was handed ``KIRO_API_KEY`` when it was spawned.

    Mirrors the two spawn-env rules (``acp/harness/kiro.py`` / ``kas.py``
    ``apply_spawn_env``): kiro-cli always gets it; a KAS relay gets it only when it
    was spawned cli-owned (``--auth-method cli``, i.e. Crew's vault held no
    identity), which the runtime records per spawn as ``_kas_host_auth``. Any
    other harness never gets it. ``None`` when a KAS runtime cannot be read.
    """
    if backend == KIRO_BACKEND_LABEL:
        return True
    if backend == ACP_BACKEND_KAS:
        host_auth = getattr(_runtime_of(provider), "_kas_host_auth", None)
        return (not host_auth) if isinstance(host_auth, bool) else None
    return False if backend is not None else None


def _busy(provider: Any, slot: Any) -> bool:
    """Whether a turn is in flight on the session or its dashboard slot."""
    try:
        if provider is not None and provider.has_active_turn():
            return True
    except Exception:  # noqa: BLE001
        logger.debug("session status: has_active_turn probe failed", exc_info=True)
    return bool(getattr(slot, "running", False))


def build_session_status(state: Any) -> list[dict[str, object]]:
    """Assemble the status rows from the live registry. Pure in-memory reads."""
    sessions = state.sessions
    out: list[dict[str, object]] = []
    for row in sessions.runtime_pids():
        key = row.get("key")
        if not isinstance(key, str):
            continue
        provider = sessions.get_provider(key)
        if provider is None:
            # A companion runtime row (background / subagent pool): no session
            # behind it to reset, so it is reported but never offered a reset.
            out.append(
                {
                    "key": key,
                    "title": key,
                    "slot_key": "",
                    "agent": row.get("agent"),
                    "backend": None,
                    "uses_api_key": None,
                    "pid": row.get("pid"),
                    "busy": False,
                    "resettable": False,
                }
            )
            continue
        named = session_title(key, state.get_slot)
        slot_key = named.get("slot_key") or ""
        slot = state.get_slot(slot_key) if slot_key else None
        backend = _backend_of(provider)
        out.append(
            {
                "key": key,
                "title": named.get("title") or key,
                "slot_key": slot_key,
                "agent": row.get("agent"),
                "backend": backend,
                "uses_api_key": _uses_api_key(backend, provider),
                "pid": row.get("pid"),
                "busy": _busy(provider, slot),
                # Only a dashboard slot can be reset from the page; a channel
                # session without a slot has no reset route to call.
                "resettable": bool(slot_key),
            }
        )
    return out


async def api_session_status(request: web.Request) -> web.Response:
    """GET /api/sessions/status — live sessions with backend, pid and busy."""
    state = request.app["state"]
    try:
        rows = build_session_status(state)
    except Exception:  # noqa: BLE001
        logger.warning("session status: build failed", exc_info=True)
        return web.json_response({"error": "could not read sessions"}, status=500)
    return web.json_response({"sessions": rows})
