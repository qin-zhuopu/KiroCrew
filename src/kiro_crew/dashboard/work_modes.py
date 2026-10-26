"""AI-DLC work-mode (``scope``) display names — the one backend source of truth.

"Work mode" is the user-facing word for an AI-DLC ``scope``: a preset of which
workflow stages execute and which are skipped. aidlc ships no display name for a
scope (its ``scope-grid.json`` carries only the EXECUTE/SKIP grid, and its
``names.json`` language pack has only ``stages``/``artifacts``, no ``scopes``),
so the Chinese names live here. Both the Studio project card
(``chat_folders.py``) and the chat Assets panel (``file_api/aidlc_assets.py``)
import this module, so the table exists once rather than being copied into each.

The scope list is stable (it moves only on an aidlc major), so an in-repo table
is the reliable choice. If aidlc later adds a ``scopes`` section to its language
pack, this becomes the fallback under a reader of that pack — the same shape the
stage/artifact names already use.

Design: ``docs/design/aidlc-work-mode.design.zh.md``.
"""

from __future__ import annotations

#: scope slug → Chinese display name, for all 13 AI-DLC scopes (PRD §5). An
#: unknown slug is shown verbatim by ``work_mode_label`` (new aidlc scope not yet
#: named here), never blank, never an error.
WORK_MODE_LABELS: dict[str, str] = {
    "citizen-prototype": "原型",
    "citizen-full": "完整应用",
    "classic": "标准",
    "mvp": "最小可用版",
    "poc": "概念验证",
    "enterprise": "企业级",
    "express": "快捷",
    "feature": "加功能",
    "bugfix": "修缺陷",
    "refactor": "重构",
    "infra": "基础设施",
    "security-patch": "安全补丁",
    "workshop": "工作坊",
}


def work_mode_label(scope: str | None) -> str:
    """User-facing name for a scope slug.

    Returns the Chinese name when known, the slug itself for an unknown scope
    (so a new aidlc scope still shows something meaningful), and ``""`` when
    there is no scope at all.
    """
    if not scope:
        return ""
    return WORK_MODE_LABELS.get(scope, scope)
