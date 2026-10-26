"""Versions of the four components that make up a running KiroCrew image.

The dashboard's Assets panel renders a one-line footer with the versions of the
pieces an operator cares about when they file a bug or compare two images:

* ``kirocrew`` — this package (:data:`kiro_crew.__version__`), always known.
* ``kiro_cli`` — the ACP backend binary, reused from the pinned-path probe in
  :mod:`kiro_crew.kiro_cli` so this module never re-resolves a bare ``argv0``.
* ``aidlc``    — the newest installed aidlc version, read from the version
  directory names under ``~/.local/share/aidlc/versions`` (no spawn).
* ``jc``       — the ``jereh-cli`` tool, probed with a bounded ``jc --version``
  on an absolute path resolved from ``PATH`` ONCE here (never handed to
  ``exec`` as a bare name, which would re-resolve against a possibly
  agent-writable ``PATH``).

Every probe is contained: a component that is absent, un-spawnable or slow
yields ``None`` for its field rather than raising, because this read must work
precisely when parts of the host are broken. The shapes are plain so the
handler can ``json_response`` them and the SPA can render a dash for a ``None``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import TypedDict

import kiro_crew
from kiro_crew.subprocess_utf8 import UTF8_TEXT

#: Where aidlc installs its versioned runtimes; the directory NAMES are the
#: versions (e.g. ``jereh.40``). Mirrors ``file_api/aidlc_assets.py`` rather
#: than importing it so a dashboard file-api refactor cannot break this read.
_AIDLC_VERSIONS_DIR = os.path.join(os.path.expanduser("~"), ".local", "share", "aidlc", "versions")

#: Bound every external ``--version`` spawn. Generous enough for a cold start,
#: short enough that a wedged binary cannot stall the footer read.
_VERSION_PROBE_TIMEOUT_SECS = 5


class ComponentVersions(TypedDict):
    """The four version strings, each ``None`` when it cannot be established."""

    kirocrew: str | None
    jc: str | None
    aidlc: str | None
    kiroCli: str | None


def _version_sort_key(name: str) -> tuple[int, ...]:
    """Numeric sort key for an aidlc version directory name.

    ``jereh.40`` must sort after ``jereh.9``: strip everything but digits and
    dots, then compare segment-by-segment numerically. A non-numeric segment
    sorts as a large sentinel so a malformed name lands first under the reverse
    sort below rather than crashing it. Mirrors ``compare_stage_number`` in
    ``file_api/aidlc_assets.py``.
    """
    parts: list[int] = []
    for seg in re.sub(r"[^0-9.]", ".", name).split("."):
        try:
            parts.append(int(seg))
        except ValueError:
            parts.append(10**9)
    return tuple(parts)


def _aidlc_version() -> str | None:
    """Newest installed aidlc version (a directory name), or ``None``.

    Reads directory names only — no spawn, no file read — so it is cheap and
    cannot hang. Returns ``None`` when the versions directory is absent or
    empty.
    """
    try:
        names = [
            n
            for n in os.listdir(_AIDLC_VERSIONS_DIR)
            if os.path.isdir(os.path.join(_AIDLC_VERSIONS_DIR, n))
        ]
    except OSError:
        return None
    if not names:
        return None
    names.sort(key=_version_sort_key, reverse=True)
    return names[0]


def _probe_version_line(binary: str) -> str | None:
    """Run ``<binary> --version`` (bounded) and return the stripped first line.

    ``binary`` MUST already be an absolute path (see :func:`_jc_version`): this
    runs it directly so the name is never re-resolved against ``PATH`` inside
    ``exec``. Any failure (missing, non-zero exit, timeout, empty output)
    returns ``None``.
    """
    try:
        out = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            timeout=_VERSION_PROBE_TIMEOUT_SECS,
            check=False,
            **UTF8_TEXT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    text = (out.stdout or out.stderr or "").strip()
    if not text:
        return None
    # jc prints its version on the first line; keep only that so a banner or a
    # trailing warning line never bloats the footer.
    return text.splitlines()[0].strip() or None


def _jc_version() -> str | None:
    """The ``jereh-cli`` (``jc``) version, or ``None`` when it cannot be read.

    ``jc`` is NOT a binary this project ships or pins, so there is no pinned
    path to reuse. Resolve it to an absolute path with :func:`shutil.which`
    ONCE here and spawn that absolute path — so, unlike a bare ``jc`` handed to
    ``exec``, the name is not re-resolved against an inherited ``PATH`` whose
    first entry could be agent-writable.
    """
    binary = shutil.which("jc")
    if not binary:
        return None
    return _probe_version_line(binary)


def _kiro_cli_version() -> str | None:
    """The pinned kiro-cli version as ``"major.minor.patch"``, or ``None``.

    Reuses :func:`kiro_crew.kiro_cli.installed_kiro_cli_version`, which pins the
    binary to an absolute path from the known install directories (PATH
    excluded) and caches the probe by path + mtime. Never raises.
    """
    try:
        from kiro_crew.kiro_cli import installed_kiro_cli_version

        parsed = installed_kiro_cli_version()
    except Exception:  # noqa: BLE001 - an unanswerable probe is not an error here
        return None
    if parsed is None:
        return None
    return ".".join(str(n) for n in parsed)


def collect_component_versions() -> ComponentVersions:
    """Gather all four versions for the Assets-panel footer.

    Blocking (it spawns ``jc`` and, on its first call per image, ``kiro-cli``),
    so a handler must call it off the event loop (``asyncio.to_thread``). Every
    field degrades to ``None`` independently; one missing tool never hides the
    others.
    """
    return ComponentVersions(
        kirocrew=kiro_crew.__version__ or None,
        jc=_jc_version(),
        aidlc=_aidlc_version(),
        kiroCli=_kiro_cli_version(),
    )
