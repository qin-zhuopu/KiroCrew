"""AI-DLC process-asset tree for a project's active intent.

Owner module composed by :mod:`kiro_crew.dashboard.handlers.files` (see
``file_api/__init__.py``): every function here runs on the handlers module's
globals, so shared helpers (``_match_known_project_for``, ``is_sensitive_path``,
``sandboxed_spawn_argv``, ``popen_limited``, ``safe_read_prefix``, ``_sel``,
``redact`` …) are referenced by bare name and resolve there at runtime. The
imports under ``TYPE_CHECKING`` serve only the type checker and linter.

What this builds, and why it is server-side
--------------------------------------------
The dashboard's Assets tab shows the AI-DLC workflow's PLANNED stages and the
documents each stage is meant to produce, for the project's single active
intent — not merely the files already on disk. The plan is authored by the
aidlc engine, so the browser cannot derive it; it comes from running
``aidlc engine graph export`` (a fixed first-party argv) in the project dir,
crossed with that intent's ``aidlc-state.md`` (which stages EXECUTE/SKIP and
which is in progress), then each planned document is ``stat``'d to tell
"already generated" from "not yet" (a ghost row the UI dims).

Design: ``docs/design/aidlc-assets-panel.design.zh.md``. The on-disk layout and
the stage/scope model were verified against a real intent dir; see that doc.

Everything here is READ-ONLY: it never writes under ``aidlc/`` and never
triggers a workflow.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import subprocess
from typing import TYPE_CHECKING, Any

from aiohttp import web

if TYPE_CHECKING:  # resolved against handlers.files globals at runtime
    from kiro_crew.dashboard.handlers.files import (
        DashboardState,
        _match_known_project_for,
        _sel,
        _slot_project_snapshot,
        combined_label,
        is_sensitive_path,
        popen_limited,
        redact,
        safe_read_prefix,
        sandboxed_spawn_argv,
        work_mode_label,
    )


# ── Constants ────────────────────────────────────────────────────────────────

#: The phase whose stages carry no produced documents; the user asked that the
#: whole phase be hidden from the asset tree.
_HIDDEN_PHASE = "initialization"

#: Produced-document logical names excluded from the tree (user decision): the
#: per-stage memory ledger and every traceability matrix are engine bookkeeping,
#: not assets a person reviews. Matched case-insensitively as a substring, so
#: ``traceability`` and ``cross-unit-traceability`` both drop, as would any
#: future ``*-memory`` name.
_EXCLUDED_ARTIFACT_RE = re.compile(r"memory|traceab", re.IGNORECASE)

#: aidlc's logical-name → filename rule (``aidlc-artifact-vocabulary.ts``). The
#: default is ``<name>.md``; only these three differ.
_ARTIFACT_FILENAME_EXCEPTIONS = {
    "build-test-results": "test-results.md",
    "load-test-results": "test-results.md",
    "traceability": "traceability.json",
}

#: Cap on captured ``aidlc engine graph export`` stdout. The bundle for the full
#: 35-stage graph is ~65 KB; 4 MB bounds a pathological case without truncating
#: any real plan.
_EXPORT_STDOUT_CAP = 4 * 1024 * 1024

#: Wall-clock ceiling for the export subprocess. ``aidlc`` is heavier than git;
#: generous but bounded so a wedged binary cannot hang a polled endpoint.
_EXPORT_TIMEOUT_S = 30.0

#: First line of a pointer file is at most a short dir name; a few KB is ample
#: and keeps a symlinked pointer from streaming a large file into memory.
_POINTER_READ_LIMIT = 8 * 1024

#: ``aidlc-state.md`` is a small Markdown state file; bound the read anyway.
_STATE_READ_LIMIT = 256 * 1024

#: Checkbox char in ``## Stage Progress`` → progress enum the UI can render.
_PROGRESS_BY_CHAR = {
    " ": "not-started",
    "-": "in-progress",
    "x": "completed",
    "?": "awaiting-approval",
    "r": "revising",
    "s": "skipped",
}

#: A produced document whose logical name ends with this suffix is a QUESTIONS
#: file — a per-stage clarification form the user fills in. The UI flags these
#: for attention, and an unanswered one is the top focus priority (see
#: ``focus_priority``).
_QUESTIONS_SUFFIX = "-questions"

#: One ``[Answer]:`` line. A match whose captured remainder is blank is an
#: UNANSWERED question; any non-whitespace after the colon is an answer.
_ANSWER_LINE_RE = re.compile(r"^\s*\[Answer\]:\s*(?P<ans>.*?)\s*$", re.MULTILINE)

#: aidlc ships a Chinese name table inside its ``org.md`` memory seed (generated
#: from ``docs/i18n/names.json`` by ``scripts/gen-names-zh.ts``), between these
#: HTML-comment markers. The asset tree reads it so stage and document labels
#: follow aidlc's own translation — which changes with aidlc, not with us. We
#: do NOT bundle a copy: a hardcoded table would drift silently as aidlc adds
#: stages/artifacts; reading aidlc's own table keeps the two in lockstep.
_NAMES_BEGIN = "aidlc-names:begin"
_NAMES_END = "aidlc-names:end"

#: A Markdown table row inside the name section: ``| a | b | c | d | …``. The
#: Stages table is ``| No. | `slug` | English | 中文名 |`` (slug col 2, zh col 4);
#: the Documents table is ``| `slug` | `file` | English | 中文名 | `by` |``
#: (slug col 1, zh col 4). Both carry the Chinese name in the 4th cell; the slug
#: is the first backtick-quoted cell. One parser handles both by those rules.
_NAME_ROW_SLUG_RE = re.compile(r"`([a-z0-9][a-z0-9-]*)`")

#: Candidate ``org.md`` locations that carry the name table, project-first. The
#: runtime seed is a fallback keyed by the newest installed aidlc version.
_PROJECT_ORG_MD = os.path.join(".kiro", "tools", "data", "memory-seed", "org.md")
_AIDLC_VERSIONS_DIR = os.path.join(os.path.expanduser("~"), ".local", "share", "aidlc", "versions")

#: Bound the org.md read: the seed with both tables is ~30 KB today.
_ORG_MD_READ_LIMIT = 512 * 1024


# ── Pure functions (no IO) — unit-tested in isolation ─────────────────────────


def artifact_filename(name: str) -> str:
    """Map an aidlc logical artifact name to its on-disk filename."""
    return _ARTIFACT_FILENAME_EXCEPTIONS.get(name, f"{name}.md")


def is_excluded_artifact(name: str) -> bool:
    """True for a logical name the asset tree must not show (memory / traceability)."""
    return bool(_EXCLUDED_ARTIFACT_RE.search(name))


def compare_stage_number(num: str) -> tuple[int, ...]:
    """Sort key for a stage ``number`` (``"2.10"`` sorts after ``"2.2"``).

    Splits on ``.`` and compares each segment numerically. A non-numeric or
    empty segment sorts as a large sentinel so a malformed id lands last rather
    than crashing the sort.
    """
    parts: list[int] = []
    for seg in str(num).split("."):
        try:
            parts.append(int(seg))
        except ValueError:
            parts.append(10**9)
    return tuple(parts)


def parse_stage_progress(state_md: str) -> dict[str, dict[str, str]]:
    """Parse the ``## Stage Progress`` block of ``aidlc-state.md``.

    Returns ``{slug: {"action": "EXECUTE"|"SKIP", "progress": <enum>}}`` — the
    authoritative per-intent plan and live progress (it already folds in any
    per-intent EXECUTE/SKIP override). Lines look like::

        - [x] workspace-scaffold — EXECUTE
        - [-] intent-capture — EXECUTE
        - [ ] market-research — SKIP

    The em dash may be ``—`` or an ASCII ``-`` separator; both are handled.
    Lines outside the block, and any that do not match, are ignored.
    """
    out: dict[str, dict[str, str]] = {}
    in_block = False
    row = re.compile(
        r"^\s*-\s*\[(?P<mark>.)\]\s*(?P<slug>[a-z0-9][a-z0-9-]*)\s*[—-]+\s*"
        r"(?P<action>EXECUTE|SKIP)\b",
        re.IGNORECASE,
    )
    for line in state_md.splitlines():
        stripped = line.strip()
        # Only an H2 (`## `) is a section boundary. The Stage Progress block is
        # itself subdivided by H3 phase sub-headings (`### IDEATION PHASE`),
        # which must NOT close the block — otherwise every row after the first
        # sub-heading is skipped.
        if stripped.startswith("## ") and not stripped.startswith("### "):
            in_block = stripped.lower().startswith("## stage progress")
            continue
        if not in_block:
            continue
        m = row.match(line)
        if not m:
            continue
        slug = m.group("slug")
        mark = m.group("mark").lower()
        out[slug] = {
            "action": m.group("action").upper(),
            "progress": _PROGRESS_BY_CHAR.get(mark, "not-started"),
        }
    return out


def parse_scope(state_md: str) -> str | None:
    """Extract the ``Scope`` field from ``aidlc-state.md`` (informational)."""
    m = re.search(r"^\s*-\s*\*\*Scope\*\*:\s*(?P<scope>\S+)", state_md, re.MULTILINE)
    return m.group("scope") if m else None


def current_stage(progress: dict[str, dict[str, str]], state_md: str) -> str | None:
    """The stage currently in progress, for UI highlight.

    Prefer the ``## Stage Progress`` row marked in-progress (``[-]``); fall back
    to the explicit ``Current Stage`` / ``In Progress`` fields. ``None`` when the
    workflow has not started a stage or has finished them all.
    """
    for slug, info in progress.items():
        if info.get("action") == "EXECUTE" and info.get("progress") == "in-progress":
            return slug
    for field in ("Current Stage", "In Progress"):
        m = re.search(
            rf"^\s*-\s*\*\*{field}\*\*:\s*(?P<slug>[a-z0-9][a-z0-9-]*)",
            state_md,
            re.MULTILINE,
        )
        if m:
            return m.group("slug")
    return None


def is_questions_artifact(name: str) -> bool:
    """True for a clarification-questions document (logical name ``*-questions``)."""
    return name.lower().endswith(_QUESTIONS_SUFFIX)


def answers_all_filled(text: str) -> bool:
    """Whether every ``[Answer]:`` line in a questions file has a non-blank answer.

    A questions file with NO ``[Answer]:`` lines counts as filled (nothing is
    outstanding). One blank answer makes the whole file unanswered.
    """
    answers = _ANSWER_LINE_RE.findall(text)
    if not answers:
        return True
    return all(a.strip() for a in answers)


def parse_name_table(org_md: str) -> dict[str, tuple[str, str]]:
    """Parse aidlc's ``org.md`` name section into ``{slug: (中文名, English)}``.

    Reads only the block between the ``aidlc-names:begin``/``end`` markers, and
    within it every Markdown table row of the form ``| … | `slug` | en | zh | …``.
    Both the Stages table (``| No. | `slug` | English | 中文名 |``) and the
    Documents table (``| `slug` | `file` | English | 中文名 | `by` |``) carry the
    slug as the first backtick-quoted cell, the English name in the 3rd cell and
    the Chinese name in the 4th cell, so one rule covers both. Stage and artifact
    slugs never collide, so a single flat map is unambiguous.

    Both names are kept so the caller can render ``中文(English)``; the English
    cell is the readable name aidlc authored, distinct from the raw slug. A row
    whose Chinese cell is blank is skipped (the caller then falls back to the
    graph English name). Returns ``{}`` when the section is absent or malformed —
    the caller then shows the English graph name, never an error.
    """
    begin = org_md.find(_NAMES_BEGIN)
    if begin < 0:
        return {}
    end = org_md.find(_NAMES_END, begin)
    section = org_md[begin:] if end < 0 else org_md[begin:end]

    out: dict[str, tuple[str, str]] = {}
    for line in section.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 4:
            continue
        slug_m = _NAME_ROW_SLUG_RE.search(cells[0]) or _NAME_ROW_SLUG_RE.search(cells[1])
        if not slug_m:
            continue
        zh = cells[3].strip()
        en = cells[2].strip()
        # A header row's 4th cell is the literal "中文名", which has no slug, so
        # header rows are already filtered out by the slug match above. A blank
        # Chinese cell drops the row (caller falls back to the graph name).
        if zh:
            out[slug_m.group(1)] = (zh, en)
    return out


def build_stage_docs(stage: dict[str, Any], record_dir: str) -> list[dict[str, Any]]:
    """Structure-only: the documents a stage is planned to produce.

    Does NOT touch the filesystem (presence/mtime/answered are filled later).
    Excludes memory / traceability names. Each doc carries ``kind`` (questions vs
    doc, derived from the logical name) and placeholder ``present``/``mtime``/
    ``answered`` defaults.
    """
    phase = stage.get("phase", "")
    slug = stage.get("slug", "")
    docs: list[dict[str, Any]] = []
    for name in stage.get("produces", []) or []:
        if is_excluded_artifact(name):
            continue
        filename = artifact_filename(name)
        path = os.path.join(record_dir, phase, slug, filename)
        docs.append(
            {
                "artifact": name,
                "label": name,
                "path": path,
                "present": False,
                "mtime": None,
                "kind": "questions" if is_questions_artifact(name) else "doc",
                "answered": None,
            }
        )
    return docs


def in_scope_stages(
    graph_stages: list[dict[str, Any]],
    progress: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    """Stages this intent will execute, in time order, excluding initialization.

    EXECUTE membership comes from the state's ``## Stage Progress`` block (the
    per-intent authority). A stage with no progress row is omitted (not in this
    intent's plan). Empty-shell stages (all documents still to be produced) ARE
    kept — the user wants later stages shown even before any file exists.
    """
    kept = [
        s
        for s in graph_stages
        if s.get("phase") != _HIDDEN_PHASE
        and progress.get(s.get("slug", ""), {}).get("action") == "EXECUTE"
    ]
    kept.sort(key=lambda s: compare_stage_number(s.get("number", "")))
    return kept


def pick_latest(stages: list[dict[str, Any]]) -> str | None:
    """Path of the most recently modified present document.

    Ties (equal mtime) resolve to the one later in stage/document order, which
    is already this list's order, so a stable max over (mtime, index) picks it.
    ``None`` when no document is present.
    """
    best: tuple[int, int] | None = None
    best_path: str | None = None
    idx = 0
    for stage in stages:
        for doc in stage.get("docs", []):
            idx += 1
            if not doc.get("present") or doc.get("mtime") is None:
                continue
            key = (int(doc["mtime"]), idx)
            if best is None or key >= best:
                best = key
                best_path = doc["path"]
    return best_path


# ── Independent focus-priority mechanism ──────────────────────────────────────
#
# "Which file should be the active tab right now?" is decided HERE, by one pure
# function over an ORDERED LADDER of priority classes. Each class is a row:
#   (name, predicate, tie-break key over (mtime, index)).
# `focus_priority` walks the ladder top-down; the first class with any matching
# doc wins, and within it the tie-break key picks one. Adding, reordering or
# retuning a priority is a one-row edit to `_FOCUS_LADDER` — nothing else moves,
# and each row gets its own unit test. See docs/design/aidlc-assets-panel.design.zh.md §1.4.


def _doc_is_unanswered_questions(doc: dict[str, Any]) -> bool:
    return (
        bool(doc.get("present")) and doc.get("kind") == "questions" and doc.get("answered") is False
    )


def _doc_is_present(doc: dict[str, Any]) -> bool:
    return bool(doc.get("present")) and doc.get("mtime") is not None


#: The priority ladder, highest first. Maintainers edit THIS to change behaviour.
#:   - P1 unanswered questions: a stage is waiting on the user — surface it first.
#:   - P2 any present file: the most recently touched asset (same as `latest`).
#: Tie-break is always "newest wins", expressed as max over (mtime, order index).
_FOCUS_LADDER: list[tuple[str, Any]] = [
    ("unanswered-questions", _doc_is_unanswered_questions),
    ("latest-present", _doc_is_present),
]


def focus_priority(stages: list[dict[str, Any]]) -> str | None:
    """The path of the file that should be the active tab, per the ladder above.

    Flattens the tree to (doc, order-index), then for each ladder class in order
    takes the matching docs and returns the newest (max over mtime, then index).
    ``None`` when no class matches (no present file at all).
    """
    flat: list[tuple[int, dict[str, Any]]] = []
    idx = 0
    for stage in stages:
        for doc in stage.get("docs", []):
            idx += 1
            flat.append((idx, doc))
    for _name, predicate in _FOCUS_LADDER:
        matching = [(int(doc["mtime"]), i, doc["path"]) for i, doc in flat if predicate(doc)]
        if matching:
            return max(matching)[2]
    return None


def parse_graph_export(stdout: str) -> list[dict[str, Any]]:
    """Pull the stage list out of ``aidlc engine graph export`` JSON.

    Keeps only the fields the tree needs: ``number``, ``slug``, ``name``,
    ``phase``, ``produces``. Raises ``ValueError`` on malformed JSON or a missing
    ``stages`` array, which the caller maps to the ``aidlc-unavailable`` state.
    """
    data = json.loads(stdout)
    stages = data.get("stages")
    if not isinstance(stages, list):
        raise ValueError("graph export has no stages array")
    out: list[dict[str, Any]] = []
    for s in stages:
        if not isinstance(s, dict):
            continue
        out.append(
            {
                "number": str(s.get("number", "")),
                "slug": str(s.get("slug", "")),
                "name": str(s.get("name", s.get("slug", ""))),
                "phase": str(s.get("phase", "")),
                "produces": list(s.get("produces", []) or []),
            }
        )
    return out


# ── IO helpers (run in a worker thread) ───────────────────────────────────────


def _read_pointer(path: str) -> str | None:
    """Read the single-line value of an aidlc pointer file, or ``None``.

    Goes through ``safe_read_prefix`` (realpath + sensitive-target refusal +
    ``O_NOFOLLOW``), the same guard the git-metadata reads use, so a symlinked
    pointer cannot redirect the read at a secret.
    """
    data = safe_read_prefix(path, _POINTER_READ_LIMIT)
    if data is None:
        return None
    line = data.decode("utf-8", errors="replace").splitlines()[0:1]
    value = line[0].strip() if line else ""
    return value or None


def _read_state(path: str) -> str | None:
    """Read ``aidlc-state.md`` text through the same safe-read guard."""
    data = safe_read_prefix(path, _STATE_READ_LIMIT)
    if data is None:
        return None
    return data.decode("utf-8", errors="replace")


def _run_graph_export(base: str) -> str | None:
    """Run ``aidlc engine graph export`` in *base*, bounded and sandboxed.

    Returns stdout, or ``None`` when aidlc is absent, refused by the sandbox,
    times out, or exits nonzero — every one of which the caller maps to the
    ``aidlc-unavailable`` state rather than a 500. Fixed first-party argv (no
    caller-chosen token), so it does not pass the agent shell denied-rules gate;
    its containment is the OS sandbox + the project-dir allow-list the handler
    already applied.
    """
    argv = ["aidlc", "engine", "graph", "export"]
    try:
        spawn_argv, env, cleanup = sandboxed_spawn_argv(
            argv, mode="strict", first_party_fixed_argv=True
        )
    except RuntimeError:
        return None  # no sandbox backend → no data, never an unisolated spawn
    try:
        try:
            proc = popen_limited(
                spawn_argv,
                cwd=base,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            return None  # aidlc binary absent, or cwd vanished
        try:
            out, _ = proc.communicate(timeout=_EXPORT_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return None
        if proc.returncode != 0:
            return None
        text = out.decode("utf-8", errors="replace") if isinstance(out, bytes) else out
        if len(text) > _EXPORT_STDOUT_CAP:
            return None
        return text
    finally:
        if cleanup:
            with contextlib.suppress(OSError):
                os.unlink(cleanup)


def _stat_doc(path: str) -> tuple[bool, int | None]:
    """Presence + mtime (epoch seconds) of a planned document, ``stat``-based."""
    try:
        st = os.stat(path)
    except OSError:
        return False, None
    return True, int(st.st_mtime)


def _read_answered(path: str) -> bool | None:
    """For a present questions file, whether every ``[Answer]:`` is filled.

    Reads through the same safe-read guard as the pointers/state, so a symlink
    cannot redirect it at a secret. ``None`` when the file cannot be read (the
    caller then leaves ``answered`` unknown).
    """
    data = safe_read_prefix(path, _STATE_READ_LIMIT)
    if data is None:
        return None
    return answers_all_filled(data.decode("utf-8", errors="replace"))


def _read_org_md(path: str) -> str | None:
    """Read an ``org.md`` through the same safe-read guard, or ``None``."""
    data = safe_read_prefix(path, _ORG_MD_READ_LIMIT)
    if data is None:
        return None
    return data.decode("utf-8", errors="replace")


def _latest_runtime_org_md() -> str | None:
    """Newest installed aidlc version's seed ``org.md`` that has the name table.

    Versions sort by their directory name under ``~/.local/share/aidlc/versions``
    using the same tuple key as stage numbers (so ``jereh.40`` beats ``jereh.9``).
    Returns the first seed (newest first) that both exists and carries the
    ``aidlc-names`` markers, or ``None`` when none do / the dir is absent.
    """
    try:
        versions = sorted(
            os.listdir(_AIDLC_VERSIONS_DIR),
            key=lambda v: compare_stage_number(re.sub(r"[^0-9.]", ".", v)),
            reverse=True,
        )
    except OSError:
        return None
    for ver in versions:
        # The kiro harness seed is the canonical one; any harness carries the
        # same generated table, so the first that exists wins.
        for harness in ("kiro", "kiro-ide", "claude", "cursor"):
            path = os.path.join(
                _AIDLC_VERSIONS_DIR,
                ver,
                "runtime",
                harness,
                ".kiro" if harness.startswith("kiro") else f".{harness}",
                "tools",
                "data",
                "memory-seed",
                "org.md",
            )
            text = _read_org_md(path)
            if text and _NAMES_BEGIN in text:
                return text
    return None


def _load_name_table(base: str) -> dict[str, tuple[str, str]]:
    """``{slug: (中文名, English)}`` map for *base*, aidlc-sourced, project-first.

    Priority: the project's own ``.kiro/tools/data/memory-seed/org.md`` (the
    table shipped with the aidlc version THIS project uses), then the newest
    installed runtime seed. Either source is parsed by ``parse_name_table``.
    Returns ``{}`` when neither is found — the tree then shows English names,
    never an error. This is what makes labels follow aidlc's own translation.
    """
    project_org = _read_org_md(os.path.join(base, _PROJECT_ORG_MD))
    if project_org and _NAMES_BEGIN in project_org:
        table = parse_name_table(project_org)
        if table:
            return table
    runtime_org = _latest_runtime_org_md()
    if runtime_org:
        return parse_name_table(runtime_org)
    return {}


# ── Assembly ──────────────────────────────────────────────────────────────────


def _assemble(base: str) -> dict[str, Any]:
    """Build the asset tree for *base*'s active intent (worker-thread body).

    Never writes anything. Returns one of the three status shapes the handler
    serialises verbatim (paths redacted at the edge).
    """
    aidlc_dir = os.path.join(base, "aidlc")

    space = _read_pointer(os.path.join(aidlc_dir, "active-space"))
    if not space:
        return {"status": "no-active-intent"}
    intents_dir = os.path.join(aidlc_dir, "spaces", space, "intents")
    intent = _read_pointer(os.path.join(intents_dir, "active-intent"))
    if not intent:
        return {"status": "no-active-intent"}
    record_dir = os.path.join(intents_dir, intent)

    export_out = _run_graph_export(base)
    if export_out is None:
        return {"status": "aidlc-unavailable"}
    try:
        graph_stages = parse_graph_export(export_out)
    except ValueError:
        return {"status": "aidlc-unavailable"}

    state_md = _read_state(os.path.join(record_dir, "aidlc-state.md"))
    if state_md is None:
        # No state file means the intent has not been initialised enough to have
        # a plan; treat as nothing-yet rather than a hard error.
        return {"status": "no-active-intent"}
    progress = parse_stage_progress(state_md)
    scope = parse_scope(state_md)
    names = _load_name_table(base)

    stages_out: list[dict[str, Any]] = []
    for stage in in_scope_stages(graph_stages, progress):
        slug = stage.get("slug", "")
        docs = build_stage_docs(stage, record_dir)
        for doc in docs:
            doc["present"], doc["mtime"] = _stat_doc(doc["path"])
            # Only a present questions file gets its answered-status read.
            if doc["present"] and doc["kind"] == "questions":
                doc["answered"] = _read_answered(doc["path"])
            # Display label as `中文(English)`: aidlc's name pair when present,
            # else the English graph name alone, else the raw logical slug. The
            # raw `artifact` slug is kept as its own field so the stable id still
            # travels (the UI may need it).
            artifact = doc["artifact"]
            zh, en = names.get(artifact, ("", ""))
            doc["label"] = combined_label(zh, en or artifact) or artifact
        # Stage heading as `中文(English)`: aidlc's name pair, else the English
        # graph name alone, else the slug.
        stage_en = stage.get("name", slug)
        stage_zh, stage_table_en = names.get(slug, ("", ""))
        stages_out.append(
            {
                "number": stage.get("number", ""),
                "slug": slug,
                "name": combined_label(stage_zh, stage_table_en or stage_en) or slug,
                "phase": stage.get("phase", ""),
                "progress": progress.get(slug, {}).get("progress", "not-started"),
                "docs": docs,
            }
        )

    return {
        "status": "ok",
        "space": space,
        "intent": intent,
        "scope": scope,
        "scopeLabel": work_mode_label(scope),
        "currentStage": current_stage(progress, state_md),
        "latest": pick_latest(stages_out),
        "focus": focus_priority(stages_out),
        "stages": stages_out,
    }


def _redact_tree(tree: dict[str, Any]) -> dict[str, Any]:
    """Redact every absolute path echoed back (egress surface), like the git routes."""
    if tree.get("status") != "ok":
        return tree
    if tree.get("latest"):
        tree["latest"] = redact(tree["latest"])
    if tree.get("focus"):
        tree["focus"] = redact(tree["focus"])
    for stage in tree.get("stages", []):
        for doc in stage.get("docs", []):
            doc["path"] = redact(doc["path"])
    return tree


# ── Handler ───────────────────────────────────────────────────────────────────


async def api_project_aidlc_assets(request: web.Request) -> web.Response:
    """GET /api/project/aidlc/assets?path=... — AI-DLC asset tree for a project.

    Read-only. ``path`` must match a known project directory (the same allow-list
    the git / tree routes use); the matched server-held path is what gets used.
    The stage plan comes from ``aidlc engine graph export`` run in that dir, and
    each planned document is stat'd for presence + mtime. aidlc absent / no active
    intent degrade to a status the UI renders as an empty state, never a 500.
    """
    state: DashboardState = request.app["state"]
    caller = request.get("user", "dashboard")
    raw = request.query.get("path", "").strip()
    if not raw:
        return web.json_response({"error": "path required", "code": "path_required"}, status=400)
    project = await asyncio.to_thread(_match_known_project_for, _slot_project_snapshot(state), raw)
    if project is None:
        _sel().log_api_access(
            caller=caller,
            operation="project_aidlc_assets",
            outcome="denied",
            resources=raw,
            error="not a known project directory",
        )
        return web.json_response(
            {"error": "Unknown project directory", "code": "unknown_project_dir"}, status=403
        )

    base = await asyncio.to_thread(lambda: os.path.realpath(os.path.expanduser(project)))
    if await asyncio.to_thread(is_sensitive_path, base):
        _sel().log_api_access(
            caller=caller,
            operation="project_aidlc_assets",
            outcome="denied",
            resources=base,
            error="sensitive path",
        )
        return web.json_response({"error": "Access denied", "code": "access_denied"}, status=403)
    _sel().log_api_access(
        caller=caller, operation="project_aidlc_assets", outcome="allowed", resources=base
    )
    if not await asyncio.to_thread(os.path.isdir, base):
        return web.json_response({"status": "no-active-intent"})

    tree = await asyncio.to_thread(_assemble, base)
    return web.json_response(_redact_tree(tree))
