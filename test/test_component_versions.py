"""Tests for the Assets-panel version collector (``kiro_crew.component_versions``).

Focus:
  * aidlc version is the NEWEST directory name, sorted numerically ('.40' > '.9')
  * a missing / empty aidlc versions dir degrades to None, never raises
  * jc is probed on an ABSOLUTE path (shutil.which), and a missing jc -> None
  * every field degrades independently: one unreadable tool never hides another
  * kirocrew is always this package's __version__
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import kiro_crew
from kiro_crew import component_versions as cv


def test_version_sort_key_orders_numerically():
    # '.40' must sort after '.9' (not lexically before it).
    names = ["jereh.9", "jereh.40", "jereh.33", "jereh.10"]
    names.sort(key=cv._version_sort_key, reverse=True)
    assert names[0] == "jereh.40"
    assert names[-1] == "jereh.9"


def test_version_sort_key_malformed_segment_does_not_crash():
    # A non-numeric segment sorts as a large sentinel rather than raising.
    key = cv._version_sort_key("not-a-version")
    assert isinstance(key, tuple)


def test_aidlc_version_picks_newest_directory(tmp_path, monkeypatch):
    vers = tmp_path / "versions"
    for name in ("jereh.9", "jereh.40", "jereh.33"):
        (vers / name).mkdir(parents=True)
    # A stray file (not a dir) must be ignored.
    vers.mkdir(exist_ok=True)
    (vers / "README").write_text("x", encoding="utf-8")
    monkeypatch.setattr(cv, "_AIDLC_VERSIONS_DIR", str(vers))
    assert cv._aidlc_version() == "jereh.40"


def test_aidlc_version_absent_dir_is_none(tmp_path, monkeypatch):
    monkeypatch.setattr(cv, "_AIDLC_VERSIONS_DIR", str(tmp_path / "nope"))
    assert cv._aidlc_version() is None


def test_aidlc_version_empty_dir_is_none(tmp_path, monkeypatch):
    (tmp_path / "versions").mkdir()
    monkeypatch.setattr(cv, "_AIDLC_VERSIONS_DIR", str(tmp_path / "versions"))
    assert cv._aidlc_version() is None


def test_jc_version_absent_binary_is_none(monkeypatch):
    monkeypatch.setattr(cv.shutil, "which", lambda _name: None)
    assert cv._jc_version() is None


def test_jc_version_probes_absolute_path(monkeypatch):
    # which() resolves an absolute path; the probe must run THAT, not a bare name.
    monkeypatch.setattr(cv.shutil, "which", lambda _name: "/opt/bin/jc")
    seen: dict[str, object] = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        return subprocess.CompletedProcess(args, 0, stdout="1.0.36-dev.9\n", stderr="")

    monkeypatch.setattr(cv.subprocess, "run", fake_run)
    assert cv._jc_version() == "1.0.36-dev.9"
    assert seen["args"] == ["/opt/bin/jc", "--version"]


def test_jc_version_first_line_only(monkeypatch):
    monkeypatch.setattr(cv.shutil, "which", lambda _name: "/opt/bin/jc")
    monkeypatch.setattr(
        cv.subprocess,
        "run",
        lambda args, **k: subprocess.CompletedProcess(
            args, 0, stdout="2.5.0\nwarning: something\n", stderr=""
        ),
    )
    assert cv._jc_version() == "2.5.0"


def test_jc_version_nonzero_exit_is_none(monkeypatch):
    monkeypatch.setattr(cv.shutil, "which", lambda _name: "/opt/bin/jc")
    monkeypatch.setattr(
        cv.subprocess,
        "run",
        lambda args, **k: subprocess.CompletedProcess(args, 1, stdout="", stderr="boom"),
    )
    assert cv._jc_version() is None


def test_jc_version_spawn_failure_is_none(monkeypatch):
    monkeypatch.setattr(cv.shutil, "which", lambda _name: "/opt/bin/jc")

    def raising_run(*_a, **_k):
        raise OSError("no exec")

    monkeypatch.setattr(cv.subprocess, "run", raising_run)
    assert cv._jc_version() is None


def test_collect_fields_degrade_independently(tmp_path, monkeypatch):
    # aidlc present, jc and kiro-cli absent -> each resolves on its own.
    vers = tmp_path / "versions"
    (vers / "jereh.33").mkdir(parents=True)
    monkeypatch.setattr(cv, "_AIDLC_VERSIONS_DIR", str(vers))
    monkeypatch.setattr(cv.shutil, "which", lambda _name: None)
    monkeypatch.setattr(cv, "_kiro_cli_version", lambda: None)

    out = cv.collect_component_versions()
    assert out["kirocrew"] == kiro_crew.__version__
    assert out["aidlc"] == "jereh.33"
    assert out["jc"] is None
    assert out["kiroCli"] is None


def test_collect_kirocrew_is_package_version(monkeypatch):
    monkeypatch.setattr(cv, "_AIDLC_VERSIONS_DIR", str(Path("/nonexistent")))
    monkeypatch.setattr(cv.shutil, "which", lambda _name: None)
    monkeypatch.setattr(cv, "_kiro_cli_version", lambda: None)
    out = cv.collect_component_versions()
    assert out["kirocrew"] == kiro_crew.__version__
