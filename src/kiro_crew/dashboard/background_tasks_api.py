"""A chat's background tool calls: the list, and one call's output file.

``GET /api/chat/slots/{slot}/background-tasks`` lists the shell and Workflow
tasks the session registered with its harness (``acp.raw_sdk_tasks``), and
``GET /api/chat/slots/{slot}/background-tasks/{task_id}/output`` returns the
tail of one task's output file so the side panel can show it live.

A task id is never turned into a path on its own: the caller must first be a
task THIS session registered, and the directory is derived from the session's
own scratch tree, so no request names an arbitrary file.

The reader is the chat's own slot, not an app: a slot an app owns is refused by
the same ownership gate every slot-scoped route uses.

A plain route module, like ``milestones_api``: the dashboard's token and CSRF
middleware guard every ``/api/*`` route, so this adds no gate of its own.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from aiohttp import web

from kiro_crew import platform_compat
from kiro_crew.acp import raw_sdk_tasks
from kiro_crew.dashboard.chat_utils_slots import effective_session_key
from kiro_crew.dashboard.slot_ownership import (
    deny_app_slot_access,
    slot_not_found,
)

if TYPE_CHECKING:
    from kiro_crew.dashboard.chat_handlers import DashboardState, _ChatSlot

#: Longest task id accepted. Claude Code's ids are short; the bound keeps a caller
#: from sending a long segment that only exists to be refused later.
TASK_ID_MAX = 128

#: Most bytes of an output file one read returns: the tail, so a long-running
#: command's early output is dropped rather than its newest.
OUTPUT_TAIL_BYTES = 64 * 1024

#: The longest task description the list returns.
DESCRIPTION_MAX = 300

#: How many ``claude-<uid>`` roots a lookup walks when the spelled path is absent.
_MAX_SCRATCH_ROOTS = 8


def _session_state(provider: Any) -> raw_sdk_tasks.RawSdkState | None:
    """The ``_raw_sdk`` state of *provider*'s session, or None.

    Read off whichever object serves the slot: the provider wrapper exposes the
    state beside the client it wraps, and a session on a shared runtime keeps its
    own state on its handle (``acp.raw_sdk_tasks``).
    """
    if provider is None:
        return None
    state = getattr(provider, "_raw_sdk", None)
    if isinstance(state, raw_sdk_tasks.RawSdkState):
        return state
    client = getattr(provider, "client", None)
    state = getattr(client, "_raw_sdk", None)
    return state if isinstance(state, raw_sdk_tasks.RawSdkState) else None


def task_rows(state: raw_sdk_tasks.RawSdkState | None) -> list[dict[str, Any]]:
    """Every task the session registered, oldest first, as plain JSON rows.

    An absent state lists nothing: a session on a harness that reports no
    background tasks has none to show, and that is a fact about the harness
    rather than a failed read.
    """
    if state is None:
        return []
    return [
        {
            "task_id": task_id,
            "description": record.description[:DESCRIPTION_MAX],
            "task_type": record.task_type,
            "backgrounded": record.backgrounded,
            "ended": record.ended,
            "workflow": record.task_type == raw_sdk_tasks.TASK_TYPE_WORKFLOW,
        }
        for task_id, record in state.tasks.items()
    ]


def uid_text() -> str:
    """The uid Claude Code names its per-user temp root with, as text.

    ``0`` on a platform with no uid, which is the value the CLI itself falls back
    to there.
    """
    read = getattr(os, "getuid", None)
    return str(read()) if callable(read) else "0"


def project_segment(cwd: str) -> str:
    """Claude Code's directory segment for a working directory.

    Every character that is not an ASCII letter or digit becomes ``-``, which is
    the rule the CLI applies to the path it runs in.
    """
    return "".join(char if char.isascii() and char.isalnum() else "-" for char in cwd)


def is_task_id(raw: str) -> bool:
    """Whether *raw* can be a task id: a short ASCII token of letters, digits, ``-``
    and ``_``. Anything else could climb out of the tasks directory, so it is not
    a task id this route will spell a path from."""
    return (
        bool(raw)
        and len(raw) <= TASK_ID_MAX
        and raw.isascii()
        and all(char.isalnum() or char in "-_" for char in raw)
    )


def output_path(scratch: Path | None, cwd: str, session_id: str, task_id: str) -> Path | None:
    """The file Claude Code writes *task_id*'s output to, or None when it cannot be named.

    The layout is Claude Code's own: ``<tmp>/claude-<uid>/<project>/<sid>/tasks/
    <task id>.output``, where the child's ``TMPDIR`` is the session's scratch
    directory (``agent_scratch.scratch_env``). The spelled path is used when it
    exists; otherwise the session's directory is looked for under the scratch
    root, because the cwd a session records can differ in spelling from the one
    the CLI named the project after.
    """
    if scratch is None or not session_id or not is_task_id(task_id):
        return None
    leaf = Path("tasks") / f"{task_id}.output"
    spelled = scratch / f"claude-{uid_text()}" / project_segment(cwd) / session_id / leaf
    try:
        if spelled.is_file():
            return spelled
    except OSError:
        return None
    return _search_session_dir(scratch, session_id, leaf)


def _search_session_dir(scratch: Path, session_id: str, leaf: Path) -> Path | None:
    """*leaf* under any ``claude-<uid>/.../<session id>/`` in *scratch*, or None.

    Bounded: a fixed number of user roots are listed, each a fixed number of
    levels deep, and the first existing candidate wins. A session id is a UUID
    and is compared as a whole path segment, so one session can never resolve
    onto another's directory.
    """
    try:
        roots = sorted(scratch.glob("claude-*"))[:_MAX_SCRATCH_ROOTS]
    except OSError:
        return None
    for root in roots:
        try:
            if not root.is_dir():
                continue
            candidates = list(root.glob(f"*/{session_id}"))
        except OSError:
            continue
        for candidate in candidates:
            path = candidate / leaf
            try:
                if path.is_file():
                    return path
            except OSError:
                continue
    return None


def read_tail(path: Path, limit: int) -> bytes | None:
    """The last *limit* bytes of *path*, or None when it cannot be read.

    Read through ``platform_compat.open_file_no_reparse`` so a link planted at the
    leaf is refused rather than followed, and bounded so a huge file costs one
    seek and one read.
    """
    try:
        fd = platform_compat.open_file_no_reparse(str(path), nonblocking=True)
    except OSError:
        return None
    try:
        size = os.fstat(fd).st_size
        os.lseek(fd, max(0, size - limit), os.SEEK_SET)
        chunks: list[bytes] = []
        remaining = limit
        while remaining > 0:
            chunk = os.read(fd, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        return b"".join(chunks)
    except OSError:
        return None
    finally:
        os.close(fd)


def scratch_for(state: DashboardState, slot: _ChatSlot) -> Path | None:
    """The scratch directory the slot's session exposes, or None."""
    provider = state.sessions.get_provider(effective_session_key(slot))
    scratch = getattr(provider, "work_scratch_dir", None)
    return scratch if isinstance(scratch, Path) else None


async def api_chat_slot_background_tasks(request: web.Request) -> web.Response:
    """GET /api/chat/slots/{slot}/background-tasks — the session's background tasks.

    A read with no side effects. ``supported`` is false on a harness that reports
    no background tasks, so the panel can say that instead of drawing an empty
    list that reads as "nothing is running".
    """
    state: DashboardState = request.app["state"]
    name = request.match_info["slot"]
    slot = state._slots.get(name)
    if not slot:
        return slot_not_found()
    denied = deny_app_slot_access(request.get("app", ""), slot, name, "slot_background_tasks")
    if denied is not None:
        return denied
    provider = state.sessions.get_provider(effective_session_key(slot))
    session_state = _session_state(provider)
    return web.json_response(
        {
            "tasks": task_rows(session_state),
            "supported": session_state is not None,
            "live": provider is not None,
        }
    )


async def api_chat_slot_background_task_output(request: web.Request) -> web.Response:
    """GET /api/chat/slots/{slot}/background-tasks/{task_id}/output — one task's tail.

    The path is derived here from the task id and the session's own scratch tree,
    and a task id this session did not register is refused before any file is
    opened, so a caller cannot probe for a file it did not run.
    """
    state: DashboardState = request.app["state"]
    name = request.match_info["slot"]
    slot = state._slots.get(name)
    if not slot:
        return slot_not_found()
    denied = deny_app_slot_access(request.get("app", ""), slot, name, "slot_background_task_output")
    if denied is not None:
        return denied
    task_id = request.match_info["task_id"]
    provider = state.sessions.get_provider(effective_session_key(slot))
    session_state = _session_state(provider)
    if session_state is None or task_id not in session_state.tasks:
        return web.json_response(
            {"error": "no such background task", "code": "background_task_not_found"},
            status=404,
        )
    cwd = str(getattr(provider, "cwd", "") or "")
    session_id = str(getattr(provider, "_session_id", "") or "")
    path = output_path(scratch_for(state, slot), cwd, session_id, task_id)
    if path is None:
        return web.json_response(
            {
                "error": "this task's output has no known location",
                "code": "background_output_unknown",
            },
            status=404,
        )
    # Off the event loop: a seek plus a bounded read of a file another process holds open.
    data = await asyncio.to_thread(read_tail, path, OUTPUT_TAIL_BYTES)
    if data is None:
        return web.json_response(
            {"error": "the output file is not readable", "code": "background_output_unreadable"},
            status=404,
        )
    # The tail is WIRE text, not a credential sink: a shell's stdout is the very
    # thing the user opened this pane to read, so it is handed over as written.
    # The panel renders it as text, never as markup.
    return web.json_response({"task_id": task_id, "text": data.decode("utf-8", "replace")})


def register(app: web.Application) -> None:
    """Register this module's routes on *app*.

    The static ``background-tasks`` segment is registered before the
    ``{task_id}`` pattern below it, which aiohttp's registration-order
    resolution needs: a later wildcard would otherwise swallow the list path.
    """
    app.router.add_get("/api/chat/slots/{slot}/background-tasks", api_chat_slot_background_tasks)
    app.router.add_get(
        "/api/chat/slots/{slot}/background-tasks/{task_id}/output",
        api_chat_slot_background_task_output,
    )
