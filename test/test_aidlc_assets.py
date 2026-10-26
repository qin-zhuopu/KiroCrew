"""Unit tests for the AI-DLC asset-tree pure functions.

These exercise the IO-free domain logic directly (parsing, filtering, ordering,
assembly invariants); the endpoint and real-filesystem integration are covered
by the composition-contract suite and a live probe, not here.
"""

from __future__ import annotations

import kiro_crew.dashboard.file_api.aidlc_assets as a


def test_artifact_filename_default_and_exceptions() -> None:
    assert a.artifact_filename("intent-statement") == "intent-statement.md"
    assert a.artifact_filename("traceability") == "traceability.json"
    assert a.artifact_filename("build-test-results") == "test-results.md"
    assert a.artifact_filename("load-test-results") == "test-results.md"


def test_is_excluded_artifact_memory_and_traceability() -> None:
    assert a.is_excluded_artifact("traceability")
    assert a.is_excluded_artifact("cross-unit-traceability")
    assert a.is_excluded_artifact("memory")
    assert a.is_excluded_artifact("stage-memory")
    assert not a.is_excluded_artifact("intent-statement")
    assert not a.is_excluded_artifact("stories")


def test_compare_stage_number_is_numeric_segmented() -> None:
    order = sorted(["2.10", "2.2", "1.1", "1.4", "2.1"], key=a.compare_stage_number)
    assert order == ["1.1", "1.4", "2.1", "2.2", "2.10"]


def _state(progress_lines: str, extra: str = "") -> str:
    return (
        "# AI-DLC State Tracking\n"
        "- **Scope**: citizen-prototype\n"
        f"{extra}\n"
        "## Stage Progress\n"
        f"{progress_lines}\n"
    )


def test_parse_stage_progress_reads_action_and_mark() -> None:
    md = _state(
        "- [x] workspace-scaffold — EXECUTE\n"
        "- [-] intent-capture — EXECUTE\n"
        "- [ ] market-research — SKIP\n"
        "- [ ] scope-definition — EXECUTE\n"
    )
    p = a.parse_stage_progress(md)
    assert p["workspace-scaffold"] == {"action": "EXECUTE", "progress": "completed"}
    assert p["intent-capture"] == {"action": "EXECUTE", "progress": "in-progress"}
    assert p["market-research"]["action"] == "SKIP"
    assert p["scope-definition"]["progress"] == "not-started"


def test_parse_stage_progress_accepts_ascii_dash_separator() -> None:
    md = _state("- [x] intent-capture - EXECUTE\n")
    assert a.parse_stage_progress(md)["intent-capture"]["action"] == "EXECUTE"


def test_parse_stage_progress_survives_h3_phase_subheadings() -> None:
    # The real state file subdivides the block with `### IDEATION PHASE` etc.;
    # an H3 must not close the H2 Stage Progress block (regression: it did, and
    # every row after the first sub-heading was dropped).
    md = (
        "# AI-DLC State Tracking\n"
        "## Stage Progress\n"
        "### INITIALIZATION PHASE\n"
        "- [x] workspace-scaffold — EXECUTE\n"
        "### IDEATION PHASE\n"
        "- [-] intent-capture — EXECUTE\n"
        "- [ ] market-research — SKIP\n"
        "## Current Status\n"
        "- [ ] not-a-row — EXECUTE\n"
    )
    p = a.parse_stage_progress(md)
    assert set(p) == {"workspace-scaffold", "intent-capture", "market-research"}
    assert "not-a-row" not in p  # outside the block (next H2 closed it)


def test_parse_scope() -> None:
    assert a.parse_scope(_state("- [x] intent-capture — EXECUTE\n")) == "citizen-prototype"


def test_current_stage_prefers_in_progress_row() -> None:
    md = _state(
        "- [x] workspace-scaffold — EXECUTE\n"
        "- [-] intent-capture — EXECUTE\n"
        "- [ ] scope-definition — EXECUTE\n"
    )
    p = a.parse_stage_progress(md)
    assert a.current_stage(p, md) == "intent-capture"


def test_current_stage_falls_back_to_field_then_none() -> None:
    md = _state(
        "- [x] intent-capture — EXECUTE\n",
        extra="- **Current Stage**: scope-definition",
    )
    p = a.parse_stage_progress(md)
    assert a.current_stage(p, md) == "scope-definition"
    md_done = _state("- [x] intent-capture — EXECUTE\n")
    assert a.current_stage(a.parse_stage_progress(md_done), md_done) is None


def test_build_stage_docs_filters_and_builds_paths() -> None:
    stage = {
        "slug": "user-stories",
        "phase": "inception",
        "produces": ["stories", "personas", "traceability", "user-stories-assessment"],
    }
    docs = a.build_stage_docs(stage, "/rec")
    arts = [d["artifact"] for d in docs]
    assert "traceability" not in arts  # excluded
    assert arts == ["stories", "personas", "user-stories-assessment"]
    assert docs[0]["path"] == "/rec/inception/user-stories/stories.md"
    assert docs[0]["present"] is False and docs[0]["mtime"] is None


def test_build_stage_docs_all_filtered_leaves_empty_shell() -> None:
    stage = {"slug": "x", "phase": "construction", "produces": ["traceability", "memory"]}
    assert a.build_stage_docs(stage, "/rec") == []


def test_in_scope_stages_excludes_initialization_and_skip_keeps_shell_and_orders() -> None:
    graph = [
        {"number": "0.1", "slug": "workspace-scaffold", "phase": "initialization", "produces": []},
        {
            "number": "1.4",
            "slug": "scope-definition",
            "phase": "ideation",
            "produces": ["scope-document"],
        },
        {
            "number": "1.1",
            "slug": "intent-capture",
            "phase": "ideation",
            "produces": ["intent-statement"],
        },
        {
            "number": "1.2",
            "slug": "market-research",
            "phase": "ideation",
            "produces": ["market-trends"],
        },
        {
            "number": "2.3",
            "slug": "requirements-analysis",
            "phase": "inception",
            "produces": ["requirements"],
        },
    ]
    progress = {
        "workspace-scaffold": {"action": "EXECUTE", "progress": "completed"},
        "scope-definition": {"action": "EXECUTE", "progress": "not-started"},
        "intent-capture": {"action": "EXECUTE", "progress": "in-progress"},
        "market-research": {"action": "SKIP", "progress": "not-started"},
        "requirements-analysis": {"action": "EXECUTE", "progress": "not-started"},
    }
    got = [s["slug"] for s in a.in_scope_stages(graph, progress)]
    # initialization excluded; SKIP excluded; EXECUTE kept in numeric order;
    # requirements-analysis kept even with nothing on disk (empty shell allowed)
    assert got == ["intent-capture", "scope-definition", "requirements-analysis"]


def test_pick_latest_max_mtime_then_order_then_none() -> None:
    stages = [
        {
            "docs": [
                {"path": "/a", "present": True, "mtime": 100},
                {"path": "/b", "present": True, "mtime": 300},
            ]
        },
        {
            "docs": [
                {"path": "/c", "present": True, "mtime": 300},  # tie with /b, later in order
                {"path": "/d", "present": False, "mtime": None},
            ]
        },
    ]
    assert a.pick_latest(stages) == "/c"
    assert a.pick_latest([{"docs": [{"path": "/x", "present": False, "mtime": None}]}]) is None


def test_parse_graph_export_extracts_fields_and_rejects_bad() -> None:
    import json

    import pytest

    out = json.dumps(
        {
            "stages": [
                {
                    "number": "1.1",
                    "slug": "intent-capture",
                    "name": "Intent Capture",
                    "phase": "ideation",
                    "produces": ["intent-statement"],
                },
                {"number": "0.1", "slug": "workspace-scaffold", "phase": "initialization"},
            ]
        }
    )
    stages = a.parse_graph_export(out)
    assert stages[0]["name"] == "Intent Capture"
    assert stages[1]["name"] == "workspace-scaffold"  # falls back to slug
    assert stages[1]["produces"] == []
    with pytest.raises(ValueError):
        a.parse_graph_export('{"no_stages": true}')


# ── questions / answered / focus-priority ─────────────────────────────────────


def test_is_questions_artifact() -> None:
    assert a.is_questions_artifact("intent-capture-questions")
    assert a.is_questions_artifact("feasibility-questions")
    assert not a.is_questions_artifact("intent-statement")
    assert not a.is_questions_artifact("stories")


def test_answers_all_filled() -> None:
    filled = "## Q1\n[Answer]: yes\n## Q2\n[Answer]: 就是一个网页\n"
    assert a.answers_all_filled(filled) is True
    one_blank = "## Q1\n[Answer]: yes\n## Q2\n[Answer]:\n"
    assert a.answers_all_filled(one_blank) is False
    trailing_ws = "## Q1\n[Answer]:    \n"
    assert a.answers_all_filled(trailing_ws) is False
    # No [Answer] lines at all -> nothing outstanding -> filled.
    assert a.answers_all_filled("# just a doc\nsome prose") is True


def test_build_stage_docs_sets_kind_for_questions() -> None:
    stage = {
        "slug": "intent-capture",
        "phase": "ideation",
        "produces": ["intent-statement", "intent-capture-questions"],
    }
    docs = {d["artifact"]: d for d in a.build_stage_docs(stage, "/rec")}
    assert docs["intent-statement"]["kind"] == "doc"
    assert docs["intent-capture-questions"]["kind"] == "questions"
    assert docs["intent-capture-questions"]["answered"] is None  # not probed yet


def _doc(path, present, mtime, kind="doc", answered=None):
    return {"path": path, "present": present, "mtime": mtime, "kind": kind, "answered": answered}


def test_focus_priority_unanswered_questions_wins_over_newer_doc() -> None:
    # A plain doc is newer, but an unanswered questions file outranks it (P1).
    stages = [
        {
            "docs": [
                _doc("/q", True, 100, kind="questions", answered=False),
                _doc("/d", True, 999),  # newer, but only P2
            ]
        }
    ]
    assert a.focus_priority(stages) == "/q"


def test_focus_priority_newest_unanswered_questions_when_several() -> None:
    stages = [
        {
            "docs": [
                _doc("/q1", True, 100, kind="questions", answered=False),
                _doc("/q2", True, 300, kind="questions", answered=False),
            ]
        }
    ]
    assert a.focus_priority(stages) == "/q2"


def test_focus_priority_falls_back_to_latest_present_when_all_answered() -> None:
    stages = [
        {
            "docs": [
                _doc("/q", True, 100, kind="questions", answered=True),  # answered -> not P1
                _doc("/d", True, 500),
            ]
        }
    ]
    assert a.focus_priority(stages) == "/d"


def test_focus_priority_none_when_nothing_present() -> None:
    stages = [
        {
            "docs": [
                _doc("/q", False, None, kind="questions", answered=None),
                _doc("/d", False, None),
            ]
        }
    ]
    assert a.focus_priority(stages) is None


# ── parse_name_table (aidlc org.md Chinese-name table) ────────────────────────

_ORG_MD = """\
Some preamble that is not the table.

<!-- aidlc-names:begin (generated) -->

## Stage and Document Names in Chinese

### Stages

| No. | Stage | English | 中文名 |
|---|---|---|---|
| 0.1 | `workspace-scaffold` | Workspace Scaffold | 准备工作目录 |
| 1.1 | `intent-capture` | Intent Capture & Framing | 说需求 |

### Documents

| Document | File | English | 中文名 | Written by |
|---|---|---|---|---|
| `intent-statement` | `intent-statement.md` | Intent Statement | 意图说明 | `intent-capture` |
| `stories` | `stories.md` | Stories | 用户故事 | `user-stories` |

<!-- aidlc-names:end -->

Trailing text, also ignored.
"""


def test_parse_name_table_reads_both_stage_and_document_tables() -> None:
    table = a.parse_name_table(_ORG_MD)
    # Stage slug (col 2) and document slug (col 1) both land in one flat map,
    # with the (Chinese, English) pair from the 4th and 3rd cells.
    assert table["workspace-scaffold"] == ("准备工作目录", "Workspace Scaffold")
    assert table["intent-capture"] == ("说需求", "Intent Capture & Framing")
    assert table["intent-statement"] == ("意图说明", "Intent Statement")
    assert table["stories"] == ("用户故事", "Stories")
    # The header rows ("中文名", separators) carry no backtick slug, so they are
    # not entries.
    assert "中文名" not in table
    assert "No." not in table


def test_parse_name_table_absent_markers_returns_empty() -> None:
    assert a.parse_name_table("no markers here\n| `x` | y | z | w |") == {}


def test_parse_name_table_skips_blank_chinese_cell() -> None:
    org = (
        "<!-- aidlc-names:begin -->\n"
        "| 1.1 | `intent-capture` | Intent Capture |  |\n"  # blank zh → skipped
        "| 1.2 | `market-research` | Market Research | 市场调研 |\n"
        "<!-- aidlc-names:end -->\n"
    )
    table = a.parse_name_table(org)
    assert "intent-capture" not in table
    assert table["market-research"] == ("市场调研", "Market Research")


def test_parse_name_table_ignores_rows_outside_markers() -> None:
    org = (
        "| `before` | x | y | 表外之前 |\n"
        "<!-- aidlc-names:begin -->\n"
        "| 1.1 | `inside` | In | 表内 |\n"
        "<!-- aidlc-names:end -->\n"
        "| `after` | x | y | 表外之后 |\n"
    )
    table = a.parse_name_table(org)
    assert table == {"inside": ("表内", "In")}
