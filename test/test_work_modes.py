"""Work-mode (AI-DLC scope) display names and the card's live scope source."""

from __future__ import annotations

import json
import os

import kiro_crew.dashboard.chat_folders as cf
from kiro_crew.dashboard.work_modes import (
    WORK_MODE_LABELS,
    WORK_MODE_LABELS_EN,
    combined_label,
    work_mode_label,
)


def test_work_mode_label_known_slugs() -> None:
    assert work_mode_label("citizen-prototype") == "原型(Prototype)"
    assert work_mode_label("citizen-full") == "完整应用(Full App)"
    assert work_mode_label("classic") == "标准(Classic)"
    assert work_mode_label("mvp") == "最小可用版(MVP)"
    assert work_mode_label("enterprise") == "企业级(Enterprise)"


def test_work_mode_label_covers_all_thirteen() -> None:
    # PRD §5: exactly the 13 aidlc scopes, each with a non-empty Chinese name,
    # and an English name for the same slug so the dual-name label can form.
    assert len(WORK_MODE_LABELS) == 13
    assert all(v.strip() for v in WORK_MODE_LABELS.values())
    assert WORK_MODE_LABELS.keys() == WORK_MODE_LABELS_EN.keys()
    assert all(v.strip() for v in WORK_MODE_LABELS_EN.values())


def test_work_mode_label_unknown_falls_back_to_slug() -> None:
    # A new aidlc scope we have not named yet shows itself once, never blank and
    # never doubled as "slug(slug)".
    assert work_mode_label("some-new-scope") == "some-new-scope"


def test_work_mode_label_none_and_empty() -> None:
    assert work_mode_label(None) == ""
    assert work_mode_label("") == ""


# ── combined_label ────────────────────────────────────────────────────────────


def test_combined_label_both_present() -> None:
    assert combined_label("原型", "Prototype") == "原型(Prototype)"


def test_combined_label_one_side_only() -> None:
    assert combined_label("原型", "") == "原型"
    assert combined_label("", "Prototype") == "Prototype"
    assert combined_label("原型", None) == "原型"
    assert combined_label(None, "Prototype") == "Prototype"


def test_combined_label_identical_sides_not_doubled() -> None:
    # An untranslated name (Chinese fell back to the English graph name) shows
    # once, not "Prototype(Prototype)".
    assert combined_label("Prototype", "Prototype") == "Prototype"


def test_combined_label_neither_present() -> None:
    assert combined_label("", "") == ""
    assert combined_label(None, None) == ""


def test_combined_label_strips_whitespace() -> None:
    assert combined_label("  原型 ", " Prototype ") == "原型(Prototype)"


# ── read_current_intent_scope / read_project_scope ────────────────────────────


def _make_intent(tmp_path, scope: str, *, space: str = "default", intent: str = "i1") -> str:
    """Build a minimal aidlc layout under tmp_path and return the project dir."""
    base = str(tmp_path)
    aidlc = os.path.join(base, "aidlc")
    intents = os.path.join(aidlc, "spaces", space, "intents", intent)
    os.makedirs(intents, exist_ok=True)
    with open(os.path.join(aidlc, "active-space"), "w", encoding="utf-8") as fh:
        fh.write(space + "\n")
    with open(
        os.path.join(aidlc, "spaces", space, "intents", "active-intent"), "w", encoding="utf-8"
    ) as fh:
        fh.write(intent + "\n")
    with open(os.path.join(intents, "aidlc-state.md"), "w", encoding="utf-8") as fh:
        fh.write(f"# State\n\n- **Scope**: {scope}\n\n## Stage Progress\n")
    return base


def test_read_current_intent_scope_reads_active_intent(tmp_path) -> None:
    base = _make_intent(tmp_path, "classic")
    assert cf.read_current_intent_scope(base) == "classic"


def test_read_current_intent_scope_none_without_pointers(tmp_path) -> None:
    os.makedirs(os.path.join(str(tmp_path), "aidlc"), exist_ok=True)
    assert cf.read_current_intent_scope(str(tmp_path)) is None


def test_read_current_intent_scope_none_without_scope_line(tmp_path) -> None:
    base = _make_intent(tmp_path, "classic")
    # Overwrite state with no Scope line.
    intents = os.path.join(base, "aidlc", "spaces", "default", "intents", "i1")
    with open(os.path.join(intents, "aidlc-state.md"), "w", encoding="utf-8") as fh:
        fh.write("# State\n\nno scope here\n")
    assert cf.read_current_intent_scope(base) is None


def test_read_project_scope_prefers_current_intent_over_default(tmp_path) -> None:
    base = _make_intent(tmp_path, "classic")
    with open(os.path.join(base, "aidlc.settings.json"), "w", encoding="utf-8") as fh:
        json.dump({"flags": {"defaultScope": "citizen-prototype"}}, fh)
    # Active intent runs classic even though the project default is prototype.
    assert cf.read_project_scope(base) == "classic"


def test_read_project_scope_falls_back_to_default(tmp_path) -> None:
    base = str(tmp_path)
    with open(os.path.join(base, "aidlc.settings.json"), "w", encoding="utf-8") as fh:
        json.dump({"flags": {"defaultScope": "citizen-full"}}, fh)
    # No active intent → fall back to the default scope.
    assert cf.read_project_scope(base) == "citizen-full"


def test_read_project_scope_none_when_nothing(tmp_path) -> None:
    assert cf.read_project_scope(str(tmp_path)) is None
    assert cf.read_project_scope("") is None
