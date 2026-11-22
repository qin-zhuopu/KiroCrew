"""The chat's background-task read and output-tail routes (``dashboard.background_tasks_api``).

Two things are pinned here:

* the file path is derived, never taken from the caller: a task id this session
  did not register, or one that is not an id at all, is refused before any file
  is opened — so no request can name an arbitrary file;
* the tail read returns the END of a file, bounded, so a long-running command's
  newest output is what the panel shows.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kiro_crew.acp import raw_sdk_tasks
from kiro_crew.dashboard import background_tasks_api as mod


def _state(**tasks: raw_sdk_tasks.TaskRecord) -> raw_sdk_tasks.RawSdkState:
    state = raw_sdk_tasks.RawSdkState()
    state.tasks.update(tasks)
    return state


def _record(
    description: str = "sleep 30", *, ended: str = "", backgrounded: bool = True
) -> raw_sdk_tasks.TaskRecord:
    return raw_sdk_tasks.TaskRecord(
        task_type=raw_sdk_tasks.TASK_TYPE_SHELL,
        description=description,
        backgrounded=backgrounded,
        ended=ended,
    )


class TestTaskRows:
    def test_no_state_lists_nothing(self) -> None:
        assert mod.task_rows(None) == []

    def test_a_task_becomes_a_row(self) -> None:
        rows = mod.task_rows(_state(abc123=_record(ended="completed")))
        assert rows == [
            {
                "task_id": "abc123",
                "description": "sleep 30",
                "task_type": "local_bash",
                "backgrounded": True,
                "ended": "completed",
                "workflow": False,
            }
        ]

    def test_a_workflow_run_is_flagged(self) -> None:
        record = raw_sdk_tasks.TaskRecord(
            task_type=raw_sdk_tasks.TASK_TYPE_WORKFLOW, description="tiny-greet"
        )
        assert mod.task_rows(_state(w1=record))[0]["workflow"] is True

    def test_a_long_description_is_bounded(self) -> None:
        rows = mod.task_rows(_state(t=_record("x" * (mod.DESCRIPTION_MAX + 50))))
        assert len(rows[0]["description"]) == mod.DESCRIPTION_MAX

    def test_descriptions_cannot_carry_a_live_object(self) -> None:
        rows = mod.task_rows(_state(t=_record()))
        assert all(isinstance(value, (str, bool)) for value in rows[0].values())


class TestTaskIdScreen:
    @pytest.mark.parametrize(
        "raw", ["", "a" * (mod.TASK_ID_MAX + 1), "../etc/passwd", "a/b", "a b", "ä", "a\x00b"]
    )
    def test_is_not_a_task_id(self, raw: str) -> None:
        assert mod.is_task_id(raw) is False

    @pytest.mark.parametrize("raw", ["abc123", "a-b_c", "0" * mod.TASK_ID_MAX])
    def test_is_a_task_id(self, raw: str) -> None:
        assert mod.is_task_id(raw) is True


class TestOutputPath:
    def test_spells_the_clis_own_layout(self, tmp_path: Path) -> None:
        leaf = (
            tmp_path
            / f"claude-{mod.uid_text()}"
            / mod.project_segment("/w/x")
            / "sid-1"
            / "tasks"
            / "t1.output"
        )
        leaf.parent.mkdir(parents=True)
        leaf.write_text("hello")
        assert mod.output_path(tmp_path, "/w/x", "sid-1", "t1") == leaf

    def test_finds_the_session_dir_when_the_cwd_spelling_differs(self, tmp_path: Path) -> None:
        leaf = tmp_path / "claude-1000" / "-other-project" / "sid-1" / "tasks" / "t1.output"
        leaf.parent.mkdir(parents=True)
        leaf.write_text("hello")
        assert mod.output_path(tmp_path, "/w/x", "sid-1", "t1") == leaf

    def test_refuses_a_path_shaped_task_id_without_touching_disk(self, tmp_path: Path) -> None:
        assert mod.output_path(tmp_path, "/w", "sid-1", "../../etc/passwd") is None

    def test_refuses_without_a_session_id(self, tmp_path: Path) -> None:
        assert mod.output_path(tmp_path, "/w", "", "t1") is None

    def test_refuses_without_a_scratch_dir(self) -> None:
        assert mod.output_path(None, "/w", "sid-1", "t1") is None

    def test_an_absent_file_names_nothing(self, tmp_path: Path) -> None:
        assert mod.output_path(tmp_path, "/w", "sid-1", "t1") is None

    def test_one_session_cannot_resolve_onto_another(self, tmp_path: Path) -> None:
        other = tmp_path / "claude-1000" / "-w" / "sid-2" / "tasks" / "t1.output"
        other.parent.mkdir(parents=True)
        other.write_text("not yours")
        assert mod.output_path(tmp_path, "/w", "sid-1", "t1") is None


class TestReadTail:
    def test_returns_the_end_of_the_file(self, tmp_path: Path) -> None:
        path = tmp_path / "out.log"
        path.write_text("old\n" + "newest line\n")
        assert mod.read_tail(path, 12) == b"newest line\n"

    def test_a_short_file_comes_back_whole(self, tmp_path: Path) -> None:
        path = tmp_path / "out.log"
        path.write_text("hi")
        assert mod.read_tail(path, 1024) == b"hi"

    def test_an_absent_file_reads_as_none(self, tmp_path: Path) -> None:
        assert mod.read_tail(tmp_path / "missing", 10) is None

    def test_a_directory_reads_as_none(self, tmp_path: Path) -> None:
        assert mod.read_tail(tmp_path, 10) is None

    @pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlinks on this platform")
    def test_a_leaf_symlink_is_refused(self, tmp_path: Path) -> None:
        secret = tmp_path / "secret.txt"
        secret.write_text("do not read")
        link = tmp_path / "leaf.log"
        link.symlink_to(secret)
        assert mod.read_tail(link, 1024) is None


class _FakeProvider:
    """The bit of a live provider these routes read."""

    def __init__(self, state, scratch, cwd, session_id):
        self._raw_sdk = state
        self.work_scratch_dir = scratch
        self.cwd = cwd
        self._session_id = session_id


class _FakeSessions:
    def __init__(self, provider):
        self._provider = provider

    def get_provider(self, key):
        return self._provider


def _app(state, provider):
    from aiohttp import web

    @web.middleware
    async def _claims(request, handler):
        request["app"] = ""
        request["user"] = "local"
        return await handler(request)

    app = web.Application(middlewares=[_claims])
    state.sessions = _FakeSessions(provider)
    app["state"] = state
    mod.register(app)
    return app


def _slot_state(tmp_path):
    class _Slot:
        key = "s1"
        linked_session_key = ""
        _app = ""

    class _State:
        def __init__(self):
            self._slots = {"s1": _Slot()}

    return _State()


@pytest.mark.asyncio
async def test_listing_and_reading_one_tasks_output(tmp_path: Path) -> None:
    from aiohttp.test_utils import TestClient, TestServer

    scratch = tmp_path / "scratch"
    leaf = scratch / "claude-1000" / "-w-x" / "sid-1" / "tasks" / "t1.output"
    leaf.parent.mkdir(parents=True)
    leaf.write_text("first line\nlast line\n")

    session_state = _state(t1=_record(ended="completed"))
    state = _slot_state(tmp_path)
    app = _app(state, _FakeProvider(session_state, scratch, "/w/x", "sid-1"))
    async with TestClient(TestServer(app)) as client:
        listed = await client.get("/api/chat/slots/s1/background-tasks")
        assert listed.status == 200
        body = await listed.json()
        assert body["supported"] is True
        assert body["tasks"][0]["task_id"] == "t1"

        out = await client.get("/api/chat/slots/s1/background-tasks/t1/output")
        assert out.status == 200
        assert (await out.json())["text"] == "first line\nlast line\n"


@pytest.mark.asyncio
async def test_an_unregistered_task_id_is_a_404_on_the_output_route(tmp_path: Path) -> None:
    from aiohttp.test_utils import TestClient, TestServer

    state = _slot_state(tmp_path)
    app = _app(state, _FakeProvider(_state(), tmp_path, "/w", "sid-1"))
    async with TestClient(TestServer(app)) as client:
        resp = await client.get("/api/chat/slots/s1/background-tasks/nope/output")
        assert resp.status == 404
        assert (await resp.json())["code"] == "background_task_not_found"


@pytest.mark.asyncio
async def test_no_live_session_lists_nothing_and_says_unsupported(tmp_path: Path) -> None:
    from aiohttp.test_utils import TestClient, TestServer

    state = _slot_state(tmp_path)
    app = _app(state, None)
    async with TestClient(TestServer(app)) as client:
        resp = await client.get("/api/chat/slots/s1/background-tasks")
        assert resp.status == 200
        assert await resp.json() == {"tasks": [], "supported": False, "live": False}
