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

Both display surfaces render the label in a ``中文(English)`` form so a reader
can cross-reference the two names at a glance; ``combined_label`` is the one
place that composes it, and the stage/artifact labels in ``aidlc_assets`` reuse
it so the whole asset tree shares a single format.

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

#: scope slug → English display name, the same 13 scopes. Paired with the Chinese
#: table so a work-mode label can be shown as ``中文(English)``. aidlc has no
#: English display name for a scope either, so these are the readable forms of
#: the slugs. An unknown slug falls back to the slug itself (see
#: ``work_mode_label``), never blank.
WORK_MODE_LABELS_EN: dict[str, str] = {
    "citizen-prototype": "Prototype",
    "citizen-full": "Full App",
    "classic": "Classic",
    "mvp": "MVP",
    "poc": "PoC",
    "enterprise": "Enterprise",
    "express": "Express",
    "feature": "Feature",
    "bugfix": "Bug Fix",
    "refactor": "Refactor",
    "infra": "Infrastructure",
    "security-patch": "Security Patch",
    "workshop": "Workshop",
}


def combined_label(zh: str | None, en: str | None) -> str:
    """Compose a ``中文(English)`` display label from a Chinese + English pair.

    The one place the dual-name format is built, shared by work-mode labels and
    the stage/artifact labels in ``aidlc_assets`` so the asset tree, the Assets
    panel header and the Studio card all read the same. Degrades gracefully:

    - both present and different → ``"中文(English)"``;
    - only one side present, or the two are identical (an untranslated name
      whose Chinese fell back to English) → that single name, with no empty
      parentheses and no ``"x(x)"`` duplication;
    - neither present → ``""``.
    """
    zh = (zh or "").strip()
    en = (en or "").strip()
    if zh and en and zh != en:
        return f"{zh}({en})"
    return zh or en


def work_mode_label(scope: str | None) -> str:
    """User-facing name for a scope slug, as ``中文(English)``.

    Returns the Chinese and English names combined when both are known, a single
    name when only one is (an unknown scope falls back to its slug on both sides,
    so it still shows something meaningful), and ``""`` when there is no scope at
    all.
    """
    if not scope:
        return ""
    zh = WORK_MODE_LABELS.get(scope, scope)
    en = WORK_MODE_LABELS_EN.get(scope, scope)
    return combined_label(zh, en)
