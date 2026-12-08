# Centralized helpers for resolving project directories.
from __future__ import annotations

import os
from pathlib import Path
import sys


def _resolve_env_path(*keys: str) -> Path | None:
    """Return the first existing path from the provided env-var keys."""
    for key in keys:
        value = os.environ.get(key)
        if not value:
            continue
        candidate = Path(value).expanduser()
        try:
            resolved = candidate.resolve()
        except Exception:
            resolved = candidate
        if resolved.exists():
            return resolved
        # Even if it does not currently exist we still return the resolved path,
        # allowing callers to create folders later.
        return resolved
    return None


def _locate_repo_root_from(start: Path) -> Path | None:
    """
    Walk upwards from ``start`` looking for known project markers.

    The executable typically lives inside ``dist``; we look for either
    ``01_Products`` or ``02_EOL_files`` to anchor back to the repository root.
    """
    markers = ("01_Products", "02_EOL_files")
    for candidate in [start, *start.parents]:
        if any((candidate / marker).exists() for marker in markers):
            return candidate
    return None


def get_eol_root() -> Path:
    """
    Location of the `02_EOL_files` folder, regardless of launch context.

    Priority:
      1. Explicit EOL_ROOT env variable (set by run_mobotic.bat)
      2. PROJECT_ROOT env variable + `/02_EOL_files`
      3. Relative resolution from this module's location.
    """
    env_eol = _resolve_env_path("EOL_ROOT")
    if env_eol:
        return env_eol

    env_project = _resolve_env_path("PROJECT_ROOT")
    if env_project:
        candidate = (env_project / "02_EOL_files").resolve()
        if candidate.exists():
            return candidate
        return candidate

    # utils/path_utils.py lives inside 02_EOL_files/utils
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return Path(__file__).resolve().parents[1]


def get_project_root() -> Path:
    """Return repository root (parent of 02_EOL_files)."""
    env_project = _resolve_env_path("PROJECT_ROOT")
    if env_project:
        return env_project
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        detected = _locate_repo_root_from(exe_dir)
        if detected:
            return detected
    return get_eol_root().parent


def get_products_root() -> Path:
    """Absolute path to the 01_Products directory."""
    return get_project_root() / "01_Products"
