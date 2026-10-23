"""The ``create_workspace_dir`` flag on ``POST /api/chat/folders``.

Pins the folder create that MAKES the directory it files into
(rfc-folder-workspace-dir): who may ask for it, where it lands, what a name
collision resolves to, and that a directory this request created is cleaned up
when the create itself fails.

The three helpers ``_state`` / ``_make_app`` / ``HEADERS`` are copies of the ones
in ``test_chat_folder_icons.py`` — ``HEADERS`` carries no ``X-Internal-Secret``,
so ``_audit_origin`` classifies it as the browser (``source == "dashboard"``),
which is the only origin allowed to use the flag.
"""

from __future__ import annotations

import os
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import kiro_crew.dashboard.chat_folders as chat_folders
from kiro_crew.dashboard.chat_folders import api_chat_folder_create
from kiro_crew.dashboard.state import DashboardState, _ChatSlot

PERSON = "fldr00000001"


def _state(*slots: _ChatSlot, folders: list[dict[str, Any]] | None = None) -> DashboardState:
    state = MagicMock(spec=DashboardState)
    state._folders = [] if folders is None else folders
    state._slots = {s.key: s for s in slots}
    state.push_slots_update = MagicMock()
    state.conversation_log = None

    async def _mutate(fn: Any, on_committed: Any = None) -> Any:
        changed, value = fn(state._folders)
        if changed and on_committed is not None:
            # The real store runs the hook under the lock only after the
            # write is proven; this fake always "persists", so a changed
            # transaction is a committed one.
            on_committed()
        return value

    state.mutate_folders = AsyncMock(side_effect=_mutate)
    return state


def _make_app(state: DashboardState) -> web.Application:
    app = web.Application()
    app["state"] = state

    @web.middleware
    async def _publish_app(request: web.Request, handler: Any) -> Any:
        request["app"] = ""
        return await handler(request)

    app.middlewares.append(_publish_app)
    app.router.add_post("/api/chat/folders", api_chat_folder_create)
    return app


HEADERS = {"X-Session-Key": "dashboard:chat-1-100"}


@pytest.fixture(autouse=True)
def _workspace_root(tmp_path, monkeypatch) -> Any:
    """Point FOLDER_WORKSPACE_ROOT at the test's own directory, uncreated."""
    root = tmp_path / "workspaces"
    monkeypatch.setattr(chat_folders, "FOLDER_WORKSPACE_ROOT", str(root))
    # Never run the host's real ``aidlc``: tests that need it stub ``which``.
    monkeypatch.setattr(
        chat_folders, "FOLDER_AIDLC_INIT_ARGV", ("kirocrew-test-no-aidlc", "config")
    )
    return root


class TestCreateWorkspaceDir:
    @pytest.mark.asyncio
    async def test_flag_creates_top_level_dir(self, _workspace_root) -> None:
        root = _workspace_root
        state = _state(_ChatSlot("chat-1-100"))
        async with TestClient(TestServer(_make_app(state))) as client:
            resp = await client.post(
                "/api/chat/folders",
                json={"name": "todo", "create_workspace_dir": True},
                headers=HEADERS,
            )
            body = await resp.json()
        assert resp.status == 201
        assert (root / "todo").is_dir()
        assert body["project_dir"] == os.path.realpath(root / "todo")

    @pytest.mark.asyncio
    async def test_no_flag_creates_nothing(self, _workspace_root) -> None:
        """The absent flag is byte-identical to today's create: no directory."""
        root = _workspace_root
        state = _state(_ChatSlot("chat-1-100"))
        async with TestClient(TestServer(_make_app(state))) as client:
            resp = await client.post("/api/chat/folders", json={"name": "todo"}, headers=HEADERS)
            body = await resp.json()
        assert resp.status == 201
        assert not root.exists()
        assert not body.get("project_dir")

    @pytest.mark.asyncio
    async def test_subfolder_still_lands_under_root(self, tmp_path, _workspace_root) -> None:
        """Every folder goes to ~/workspaces/<name>, whatever its parent links."""
        parent_dir = tmp_path / "proj"
        parent_dir.mkdir()
        state = _state(_ChatSlot("chat-1-100"))
        async with TestClient(TestServer(_make_app(state))) as client:
            resp = await client.post(
                "/api/chat/folders",
                json={"name": "p", "project_dir": str(parent_dir)},
                headers=HEADERS,
            )
            parent_body = await resp.json()
            resp = await client.post(
                "/api/chat/folders",
                json={"name": "api", "parent_id": parent_body["id"], "create_workspace_dir": True},
                headers=HEADERS,
            )
            body = await resp.json()
        assert resp.status == 201
        assert body["project_dir"] == os.path.realpath(_workspace_root / "api")
        assert not (parent_dir / "api").exists()

    @pytest.mark.asyncio
    async def test_same_name_reuses_dir(self, _workspace_root) -> None:
        """No suffix: a second folder of one name points at the same directory."""
        state = _state(_ChatSlot("chat-1-100"))
        async with TestClient(TestServer(_make_app(state))) as client:
            bodies = [
                await (
                    await client.post(
                        "/api/chat/folders",
                        json={"name": "todo", "create_workspace_dir": True},
                        headers=HEADERS,
                    )
                ).json()
                for _ in range(2)
            ]
        assert bodies[0]["project_dir"] == bodies[1]["project_dir"]
        assert not (_workspace_root / "todo-2").exists()

    @pytest.mark.asyncio
    async def test_existing_unlinked_dir_is_reused(self, _workspace_root) -> None:
        """An existing directory no folder holds is reused, never cleared."""
        root = _workspace_root
        existing = root / "todo"
        existing.mkdir(parents=True)
        keep = existing / "notes.md"
        keep.write_text("keep me\n", encoding="utf-8")
        state = _state(_ChatSlot("chat-1-100"))
        async with TestClient(TestServer(_make_app(state))) as client:
            resp = await client.post(
                "/api/chat/folders",
                json={"name": "todo", "create_workspace_dir": True},
                headers=HEADERS,
            )
            body = await resp.json()
        assert resp.status == 201
        assert keep.read_text(encoding="utf-8") == "keep me\n"
        assert body["project_dir"] == os.path.realpath(existing)

    @pytest.mark.asyncio
    async def test_flag_must_be_bool(self, _workspace_root) -> None:
        state = _state(_ChatSlot("chat-1-100"))
        async with TestClient(TestServer(_make_app(state))) as client:
            resp = await client.post(
                "/api/chat/folders",
                json={"name": "todo", "create_workspace_dir": "true"},
                headers=HEADERS,
            )
            body = await resp.json()
        assert resp.status == 400
        assert body["code"] == "create_workspace_dir_invalid"
        assert not _workspace_root.exists()

    @pytest.mark.asyncio
    async def test_flag_conflicts_with_project_dir(self, tmp_path, _workspace_root) -> None:
        root = _workspace_root
        linked = tmp_path / "already"
        linked.mkdir()
        state = _state(_ChatSlot("chat-1-100"))
        async with TestClient(TestServer(_make_app(state))) as client:
            resp = await client.post(
                "/api/chat/folders",
                json={
                    "name": "todo",
                    "project_dir": str(linked),
                    "create_workspace_dir": True,
                },
                headers=HEADERS,
            )
            body = await resp.json()
        assert resp.status == 400
        assert body["code"] == "create_workspace_dir_conflict"
        assert not root.exists()

    @pytest.mark.asyncio
    async def test_failed_create_removes_new_dir(self, _workspace_root) -> None:
        """The directory is rolled back when the record never lands."""
        root = _workspace_root
        state = _state(_ChatSlot("chat-1-100"))
        with patch.object(
            chat_folders,
            "create_folder_record",
            AsyncMock(side_effect=chat_folders.FolderCreateError("boom")),
        ):
            async with TestClient(TestServer(_make_app(state))) as client:
                resp = await client.post(
                    "/api/chat/folders",
                    json={"name": "todo", "create_workspace_dir": True},
                    headers=HEADERS,
                )
                body = await resp.json()
        assert resp.status == 400
        assert body["error"] == "boom"
        assert not (root / "todo").exists()


@pytest.mark.parametrize("name", ["Todo", "1abc", "-a", "my app", "a/b", "a_b", "订单", "..", ""])
@pytest.mark.asyncio
async def test_bad_name_refused(name: str, _workspace_root) -> None:
    state = _state(_ChatSlot("chat-1-100"))
    async with TestClient(TestServer(_make_app(state))) as client:
        resp = await client.post(
            "/api/chat/folders",
            json={"name": name, "create_workspace_dir": True},
            headers=HEADERS,
        )
        body = await resp.json()
    assert resp.status == 400
    assert body["code"] == "folder_dir_name_invalid"
    assert not _workspace_root.exists()


@pytest.mark.parametrize("name", ["a", "todo", "my-app-2", "x9"])
def test_good_name_planned(name: str, _workspace_root) -> None:
    assert chat_folders._plan_folder_workspace_dir(name) == os.path.join(
        os.path.realpath(_workspace_root), name
    )


@pytest.mark.asyncio
async def test_aidlc_init_runs_in_new_dir(_workspace_root, monkeypatch) -> None:
    calls: list[str] = []

    async def _fake(path: str, scope: str = "") -> bool:
        calls.append(path)
        return True

    monkeypatch.setattr(chat_folders, "_init_folder_aidlc", _fake)
    state = _state(_ChatSlot("chat-1-100"))
    async with TestClient(TestServer(_make_app(state))) as client:
        resp = await client.post(
            "/api/chat/folders",
            json={"name": "todo", "create_workspace_dir": True},
            headers=HEADERS,
        )
        body = await resp.json()
        await client.post("/api/chat/folders", json={"name": "plain"}, headers=HEADERS)
    assert resp.status == 201
    assert calls == [os.path.realpath(_workspace_root / "todo")]
    assert body["default_agent"] == "aidlc"


@pytest.mark.asyncio
async def test_aidlc_missing_is_skipped(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(chat_folders.shutil, "which", lambda _n: None)
    assert await chat_folders._init_folder_aidlc(str(tmp_path)) is False
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_aidlc_failure_does_not_raise(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(chat_folders.shutil, "which", lambda _n: "/bin/false")
    assert await chat_folders._init_folder_aidlc(str(tmp_path)) is False


@pytest.mark.asyncio
async def test_aidlc_merges_existing_cli_json(tmp_path, monkeypatch) -> None:
    """A Crew-written cli.json is set aside for aidlc and merged back."""
    import json

    settings = tmp_path / ".kiro" / "settings"
    settings.mkdir(parents=True)
    (settings / "cli.json").write_text(json.dumps({"crew.key": 1, "chat.defaultAgent": "x"}))

    async def _fake_run(_exe: str, path: str, *_a) -> bool:
        assert not (settings / "cli.json").exists()
        (settings / "cli.json").write_text(json.dumps({"chat.defaultAgent": "aidlc"}))
        return True

    monkeypatch.setattr(chat_folders.shutil, "which", lambda _n: "/bin/true")
    monkeypatch.setattr(chat_folders, "_run_folder_aidlc", _fake_run)
    await chat_folders._init_folder_aidlc(str(tmp_path))
    assert json.loads((settings / "cli.json").read_text()) == {
        "chat.defaultAgent": "aidlc",
        "crew.key": 1,
    }
    assert not (settings / "cli.json.kirocrew-aside").exists()


@pytest.mark.asyncio
async def test_aidlc_failure_restores_cli_json(tmp_path, monkeypatch) -> None:
    settings = tmp_path / ".kiro" / "settings"
    settings.mkdir(parents=True)
    (settings / "cli.json").write_text('{"crew.key": 1}')

    async def _fail(_exe: str, _path: str, *_a) -> bool:
        return False

    monkeypatch.setattr(chat_folders.shutil, "which", lambda _n: "/bin/true")
    monkeypatch.setattr(chat_folders, "_run_folder_aidlc", _fail)
    await chat_folders._init_folder_aidlc(str(tmp_path))
    assert (settings / "cli.json").read_text() == '{"crew.key": 1}'


@pytest.mark.asyncio
async def test_failed_aidlc_keeps_default_agent_empty(_workspace_root, monkeypatch) -> None:
    async def _fail(_path: str, _scope: str = "") -> bool:
        return False

    monkeypatch.setattr(chat_folders, "_init_folder_aidlc", _fail)
    state = _state(_ChatSlot("chat-1-100"))
    async with TestClient(TestServer(_make_app(state))) as client:
        resp = await client.post(
            "/api/chat/folders",
            json={"name": "todo", "create_workspace_dir": True},
            headers=HEADERS,
        )
        body = await resp.json()
    assert body["default_agent"] == ""


def test_aidlc_reply_language_pinned_once(tmp_path, monkeypatch) -> None:
    mem = tmp_path / "aidlc" / "spaces" / "default" / "memory"
    mem.mkdir(parents=True)
    (mem / "project.md").write_text("# Project\n", encoding="utf-8")
    monkeypatch.setenv(chat_folders.AIDLC_REPLY_LANGUAGE_ENV, "zh-CN")
    chat_folders._pin_aidlc_reply_language(str(tmp_path))
    chat_folders._pin_aidlc_reply_language(str(tmp_path))
    text = (mem / "project.md").read_text(encoding="utf-8")
    assert text.count("## Language") == 1 and "简体中文" in text
    monkeypatch.delenv(chat_folders.AIDLC_REPLY_LANGUAGE_ENV)
    other = tmp_path / "o" / "aidlc" / "spaces" / "default" / "memory"
    other.mkdir(parents=True)
    (other / "project.md").write_text("x", encoding="utf-8")
    chat_folders._pin_aidlc_reply_language(str(tmp_path / "o"))
    assert (other / "project.md").read_text(encoding="utf-8") == "x"


@pytest.mark.asyncio
async def test_project_type_runs_scope_step_and_is_validated(_workspace_root, monkeypatch) -> None:
    runs: list[tuple] = []

    async def _run(_exe: str, path: str, args=chat_folders.FOLDER_AIDLC_INIT_ARGV[1:]) -> bool:
        runs.append(tuple(args))
        return True

    monkeypatch.setattr(chat_folders.shutil, "which", lambda _n: "/bin/true")
    monkeypatch.setattr(chat_folders, "_run_folder_aidlc", _run)
    state = _state(_ChatSlot("chat-1-100"))
    async with TestClient(TestServer(_make_app(state))) as client:
        bad = await client.post(
            "/api/chat/folders",
            json={"name": "x", "create_workspace_dir": True, "project_type": "poc"},
            headers=HEADERS,
        )
        assert bad.status == 400 and (await bad.json())["code"] == "project_type_invalid"
        ok = await client.post(
            "/api/chat/folders",
            json={"name": "x", "create_workspace_dir": True, "project_type": "app"},
            headers=HEADERS,
        )
        assert ok.status == 201
        assert "project_type" not in await ok.json()
    assert runs[-1] == ("config", "flags", "--project", "--default-scope", "citizen-full", "--yes")


def test_project_scope_is_read_live(tmp_path) -> None:
    import json

    assert chat_folders.read_project_scope(str(tmp_path)) is None
    f = tmp_path / "aidlc.settings.json"
    f.write_text(json.dumps({"flags": {"defaultScope": "citizen-prototype"}}))
    assert chat_folders.read_project_scope(str(tmp_path)) == "citizen-prototype"
    f.write_text(json.dumps({"flags": {"defaultScope": "citizen-full"}}))
    assert chat_folders.read_project_scope(str(tmp_path)) == "citizen-full"


@pytest.mark.parametrize(
    "raw,taken,expected",
    [
        ("member-points\n", set(), "member-points"),
        ("`Asset Repair Tracker`", set(), "asset-repair-tracker"),
        ("member-points", {"member-points"}, "member-points-2"),
        ("2fast", set(), None),
        ("", set(), None),
        ("会员积分", set(), None),
    ],
)
def test_clean_slug(raw: str, taken: set, expected) -> None:
    assert chat_folders.clean_slug(raw, taken) == expected


@pytest.mark.asyncio
async def test_suggest_name_unconfigured_and_prompt(monkeypatch, _workspace_root) -> None:
    for k in (
        chat_folders.SLUG_LLM_URL_ENV,
        chat_folders.SLUG_LLM_KEY_ENV,
        chat_folders.SLUG_LLM_MODEL_ENV,
    ):
        monkeypatch.delenv(k, raising=False)
    app = _make_app(_state(_ChatSlot("chat-1-100")))
    app.router.add_post("/api/chat/folders/suggest-name", chat_folders.api_chat_folder_suggest_name)
    async with TestClient(TestServer(app)) as client:
        r = await client.post(
            "/api/chat/folders/suggest-name", json={"description": "x"}, headers=HEADERS
        )
        assert r.status == 503 and (await r.json())["code"] == "slug_llm_unconfigured"
    assert (
        "第一个字符必须是小写字母" in chat_folders.SLUG_PROMPT
        and "{existing}" in chat_folders.SLUG_PROMPT
    )
