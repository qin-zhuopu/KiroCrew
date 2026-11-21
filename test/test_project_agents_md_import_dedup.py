"""A project ``CLAUDE.md`` that imports ``AGENTS.md`` does not get it sent twice.

Claude Code expands an ``@path`` in a memory file into that file's text before
the turn, so the file it names already reaches the model. Crew's steering load
sends the project's ``AGENTS.md`` unconditionally on the Claude Code seam, which
doubled a 29k-character rules file on every request. The load now leaves out
whatever the harness reaches by itself
(``acp_driver.harness_read_documents``), matched by resolved path.

Every gate here fails toward sending: a memory file that cannot be read, an
import with no file behind it, or an import written as code all leave the
document in Crew's load.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kiro_crew.agent_sdk.drivers import acp as acp_driver
from kiro_crew.context_assembly.agent_spec import (
    _MAX_IMPORT_DEPTH,
    claude_md_imports,
    steering_resource_documents,
)

AGENTS_BODY = "# Repo rules\n\nAGENTS-RULE-4f2a\n"
STEERING_BODY = "# Style\n\nSTEERING-RULE-8b7c\n"


def _write(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


@pytest.fixture
def spec(home: Path) -> Path:
    """The default agent spec kiro-cli reads, declaring the project steering tree."""
    return _write(
        home / ".kiro" / "agents" / "kirocrew.json",
        json.dumps({"name": "kirocrew", "resources": ["file://.kiro/steering/**/*.md"]}),
    )


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An operator home with one always-on global document."""
    home = tmp_path / "home"
    _write(home / ".kiro" / "steering" / "global.md", "# Global\n\nGLOBAL-RULE-1a3d\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("KIRO_HOME", str(home / ".kiro"))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    return home


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A project with ``AGENTS.md`` and one project steering document."""
    project = tmp_path / "project"
    _write(project / "AGENTS.md", AGENTS_BODY)
    _write(project / ".kiro" / "steering" / "style.md", STEERING_BODY)
    return project


def _names(project: Path | None, provider: str) -> set[str]:
    """The document names Crew's steering load keeps for *project* on *provider*."""
    read_paths = acp_driver.harness_read_documents(provider, str(project) if project else None)
    documents = steering_resource_documents(
        str(project) if project else None, harness_read_paths=read_paths
    )
    return {resolved.name for _path, resolved, _body in documents}


def _bodies(project: Path | None, provider: str) -> str:
    """The steering text Crew's load sends for *project* on *provider*, joined."""
    read_paths = acp_driver.harness_read_documents(provider, str(project) if project else None)
    return "\n".join(
        body or ""
        for _path, _resolved, body in steering_resource_documents(
            str(project) if project else None, harness_read_paths=read_paths
        )
    )


# ── the parser ────────────────────────────────────────────────────────────


def test_an_import_of_agents_md_is_found(project: Path) -> None:
    (project / "CLAUDE.md").write_text("@AGENTS.md\n\nSome prose.\n", encoding="utf-8")
    assert claude_md_imports(project / "CLAUDE.md") == frozenset(
        {(project / "AGENTS.md").resolve()}
    )


def test_a_fenced_import_is_documentation(project: Path) -> None:
    """A ``@AGENTS.md`` inside a fenced block is an example, so nothing is read."""
    (project / "CLAUDE.md").write_text(
        "Read the docs:\n\n```markdown\n@AGENTS.md\n```\n", encoding="utf-8"
    )
    assert claude_md_imports(project / "CLAUDE.md") == frozenset()


def test_a_tilde_fence_is_an_example_too(project: Path) -> None:
    (project / "CLAUDE.md").write_text("~~~\n@AGENTS.md\n~~~\n", encoding="utf-8")
    assert claude_md_imports(project / "CLAUDE.md") == frozenset()


def test_an_inline_code_import_is_documentation(project: Path) -> None:
    (project / "CLAUDE.md").write_text("Write `@AGENTS.md` to import it.\n", encoding="utf-8")
    assert claude_md_imports(project / "CLAUDE.md") == frozenset()


def test_a_second_level_import_is_followed(project: Path) -> None:
    _write(project / "docs" / "notes.md", "Rules live in @../AGENTS.md\n")
    (project / "CLAUDE.md").write_text("@docs/notes.md\n", encoding="utf-8")
    assert claude_md_imports(project / "CLAUDE.md") == frozenset(
        {(project / "docs" / "notes.md").resolve(), (project / "AGENTS.md").resolve()}
    )


def test_the_chain_stops_at_the_depth_limit(project: Path) -> None:
    """Claude Code follows four levels; a deeper file is not read."""
    (project / "CLAUDE.md").write_text("@l1.md\n", encoding="utf-8")
    for level in range(1, _MAX_IMPORT_DEPTH + 2):
        _write(project / f"l{level}.md", f"@l{level + 1}.md\n")
    found = claude_md_imports(project / "CLAUDE.md")
    assert (project / f"l{_MAX_IMPORT_DEPTH}.md").resolve() in found
    assert (project / f"l{_MAX_IMPORT_DEPTH + 1}.md").resolve() not in found


def test_a_missing_import_target_contributes_nothing(project: Path) -> None:
    (project / "CLAUDE.md").write_text("@nope.md\n", encoding="utf-8")
    assert claude_md_imports(project / "CLAUDE.md") == frozenset()


def test_a_missing_memory_file_raises_nothing(tmp_path: Path) -> None:
    assert claude_md_imports(tmp_path / "CLAUDE.md") == frozenset()


def test_a_mention_is_not_an_import(project: Path) -> None:
    (project / "CLAUDE.md").write_text("Ask @someone here.\n", encoding="utf-8")
    assert claude_md_imports(project / "CLAUDE.md") == frozenset()


# ── which harness reaches which file ──────────────────────────────────────


def test_claude_code_reaches_the_projects_agents_md(project: Path, spec: Path) -> None:
    (project / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    assert "AGENTS.md" not in _names(project, "claude_code")
    assert "style.md" in _names(project, "claude_code")


def test_claude_code_without_the_import_still_gets_agents_md(project: Path, spec: Path) -> None:
    (project / "CLAUDE.md").write_text("# Project notes\n", encoding="utf-8")
    assert "AGENTS.md" in _names(project, "claude_code")


def test_a_project_without_a_memory_file_still_gets_agents_md(project: Path, spec: Path) -> None:
    assert "AGENTS.md" in _names(project, "claude_code")


def test_an_import_written_as_code_still_gets_agents_md(project: Path, spec: Path) -> None:
    (project / "CLAUDE.md").write_text("```\n@AGENTS.md\n```\n", encoding="utf-8")
    assert "AGENTS.md" in _names(project, "claude_code")


def test_a_steering_document_an_import_names_is_not_sent_twice(project: Path, spec: Path) -> None:
    (project / "CLAUDE.md").write_text("@AGENTS.md\n@.kiro/steering/style.md\n", encoding="utf-8")
    names = _names(project, "claude_code")
    assert "AGENTS.md" not in names
    assert "style.md" not in names


def test_codex_still_reaches_agents_md(project: Path, spec: Path) -> None:
    assert "AGENTS.md" not in _names(project, "codex")


def test_another_harness_keeps_every_document(project: Path, spec: Path) -> None:
    """A harness Crew never loads for by itself still gets everything Crew sends."""
    (project / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    assert "AGENTS.md" in _names(project, "opencode")


def test_the_body_appears_once_in_the_joined_load(project: Path, spec: Path) -> None:
    """The whole point: one copy of the rules file, not two."""
    (project / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    assert AGENTS_BODY not in _bodies(project, "claude_code")


def test_the_global_tree_is_untouched(project: Path, spec: Path, home: Path) -> None:
    (project / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    assert "global.md" in _names(project, "claude_code")


# ── the driver query ──────────────────────────────────────────────────────


def test_the_query_answers_the_empty_set_without_a_project() -> None:
    assert acp_driver.harness_read_documents("claude_code", None) == frozenset()


def test_the_query_answers_the_empty_set_for_an_unknown_label(project: Path) -> None:
    assert acp_driver.harness_read_documents("acme-harness", str(project)) == frozenset()


def test_the_query_answers_agents_md_for_codex(project: Path) -> None:
    assert acp_driver.harness_read_documents("codex", str(project)) == frozenset(
        {(project / "AGENTS.md").resolve()}
    )


# ── the per-chat steering list ────────────────────────────────────────────


def _switch_for(project: Path | None, name: str) -> str:
    """The ``switch`` the Steering tab offers for *name* on a Claude Code chat."""
    from kiro_crew import steering_plan
    from kiro_crew.agent_sdk.provider_identity import PROVIDER_CLAUDE_CODE
    from kiro_crew.dashboard.handlers.steering import list_steering_blocking

    key = str(project) if project else None
    read_paths = acp_driver.harness_read_documents(PROVIDER_CLAUDE_CODE, key)
    rows = steering_plan.chat_steering_plan(
        listed=list_steering_blocking(project)["files"],
        folder_documents=(),
        loader_documents=[
            (str(path), resolved, body is not None)
            for path, resolved, body in steering_resource_documents(
                key, harness_read_paths=read_paths
            )
        ],
        provider_type=PROVIDER_CLAUDE_CODE,
        native_steering=False,
        project=key,
        agent=None,
        is_member=False,
    )
    return next(row for row in rows if row["name"] == name)["switch"]


def test_the_list_offers_no_switch_for_a_global_file_an_import_names(
    project: Path, spec: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The global tree is still sent, but Claude Code reads the imported file too,
    so switching off Crew's copy would not take it out of the request."""
    from kiro_crew import steering_plan

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    _write(home / ".claude" / "CLAUDE.md", "@~/.kiro/steering/global.md\n")
    assert _switch_for(project, "global.md") == steering_plan.SWITCH_NONE


def test_the_list_offers_the_switch_without_an_import(
    project: Path, spec: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kiro_crew import steering_plan

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude"))
    _write(home / ".claude" / "CLAUDE.md", "# Notes\n")
    assert _switch_for(project, "global.md") == steering_plan.SWITCH_ON
