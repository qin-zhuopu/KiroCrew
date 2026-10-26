"""Handler for ``GET /api/versions`` — the Assets-panel version footer.

A read-only JSON endpoint returning the versions of the four components that
make up a running KiroCrew image (kirocrew, jc, aidlc, kiro-cli), each ``null``
when it cannot be established. Consumed only by the dashboard SPA's Assets
panel, so it is a plain authenticated API route and needs no companion MCP tool
(the MCP-parity rule covers a new LLM-facing CLI command, not a dashboard GET).
"""

from __future__ import annotations

import asyncio

from aiohttp import web

from kiro_crew.component_versions import collect_component_versions


async def api_component_versions(request: web.Request) -> web.Response:
    """GET /api/versions — component versions for the Assets-panel footer.

    The collection spawns ``jc --version`` (and, on the first call per image,
    ``kiro-cli --version``), so it runs on a worker thread to keep the event
    loop free. Each field is independently ``null`` on failure; the read never
    raises.
    """
    versions = await asyncio.to_thread(collect_component_versions)
    return web.json_response(versions)
