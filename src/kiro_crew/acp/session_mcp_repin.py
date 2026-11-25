"""Re-pin a MANAGED server's spec entry to the gateway spawning the session.

The agent specs under ``~/.kiro/agents/`` are shared by every gateway the user
runs, and each managed entry carries the ``KIROCREW_HOME`` of the instance that
wrote it. A second instance started under another data home REFUSES to rewrite
them (``agent_parts/shared_home.py``), so it reads entries that pin the first
instance's home. A harness in ``ACP_BACKENDS_SESSION_MCP_ARRAY`` launches the
entry as written: the shim reads the OTHER home's credential and presents it to
this gateway's port, which answers ``internal_auth_mismatch``.

kiro-cli sessions never had this failure: the runtime hands them a per-session
element whose env is pinned last from the managed source
(:func:`kiro_crew.acp.session_mcp._managed_element_env`). This module gives the
array backends the same pin, at the one place they translate a spec entry.

Only a Crew-OWNED server name is touched, by the managed list
(:func:`kiro_crew.agent.crew_owned_mcp_servers`). A server the user wrote is
launched exactly as declared, whatever its ``env`` says: the gateway has no
better answer than the user for where THEIR server's data lives.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from kiro_crew import agent as _agent_mod
from kiro_crew.agent import crew_owned_mcp_servers
from kiro_crew.port_resolution import resolve_client_port_src, resolve_serving_port

logger = logging.getLogger(__name__)

#: The data home a managed shim reads its credential from.
HOME_KEY = "KIROCREW_HOME"
#: The gateway port a shim dials; first in the client resolver's chain, so it
#: names this gateway over any port the child inherited.
PORT_KEY = "KIROCREW_PORT"


def _serving_port() -> int | None:
    """The port THIS gateway serves, or ``None`` when nothing evidences one.

    ``resolve_serving_port`` is the in-gateway resolver (the bound port is ground
    truth there). A fall-through to the default port proves only that nothing was
    discoverable at this instant, so it is NOT pinned: a child would otherwise
    keep dialling the default port after this gateway is found on another.
    """
    try:
        bound = os.environ.get("KIROCREW_BOUND_PORT")
        _port, source = resolve_client_port_src(None)
        if bound or source != "default":
            return resolve_serving_port()
    except Exception:
        logger.debug("session MCP: serving port unresolved; not pinning it", exc_info=True)
    return None


def repinned_managed_entry(name: str, entry: Any) -> Any:
    """*entry* for the managed server *name*, pinned to this gateway's home and port.

    ``entry`` itself when *name* is not a Crew-owned server, or when it declares
    no stdio command (a remote declaration has no shim to pin). Never raises: a
    caller is on the ``session/new`` path, where a bad entry must cost only its
    own element. The caller's dict is never mutated; a changed entry is a copy.
    """
    if name not in crew_owned_mcp_servers() or not isinstance(entry, dict):
        return entry
    command = entry.get("command")
    if not isinstance(command, str) or not command:
        return entry
    declared = entry.get("env")
    env = dict(declared) if isinstance(declared, dict) else {}
    # The spec's pin is another instance's, or absent because its writer ran on
    # the default home. Out first, then this gateway's own: ``_managed_mcp_env``
    # emits nothing on a default home, which is then the right answer too.
    env.pop(HOME_KEY, None)
    home = _agent_mod._managed_mcp_env().get(HOME_KEY)
    if home:
        env[HOME_KEY] = home
    port = _serving_port()
    if port is not None:
        env[PORT_KEY] = str(port)
    if env == declared:
        return entry
    if env or isinstance(declared, dict):
        return {**entry, "env": env}
    return entry
