"""Package steering templates → workspace/global-user sync; read steering files."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
GLOBAL_USER_FILENAMES = ("USER.md",)


def sync_steering_templates(workdir: Path, user_root: Path) -> None:
    """Copy missing USER.md into the global user root."""
    if not TEMPLATES_DIR.is_dir():
        log.warning("Package templates dir missing: %s", TEMPLATES_DIR)
        return
    _sync_template_group(user_root.resolve(), GLOBAL_USER_FILENAMES)


def _sync_template_group(root: Path, filenames: tuple[str, ...]) -> None:
    for name in filenames:
        src = TEMPLATES_DIR / name
        dest = root / name
        if not src.is_file():
            log.warning("Package template missing: %s", src)
            continue
        if dest.exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        log.info("Installed steering template: %s", dest)


def read_steering_file(root: Path, filename: str) -> str:
    """Prefer on-disk copy under root; fallback to package template with warning."""
    resolved_root = root.resolve()
    dest = resolved_root / filename
    if dest.is_file():
        return dest.read_text(encoding="utf-8")
    pkg = TEMPLATES_DIR / filename
    if pkg.is_file():
        log.warning("Steering file missing under %s, using package copy: %s", resolved_root, filename)
        return pkg.read_text(encoding="utf-8")
    log.warning("No steering file for %s under %s (disk or package)", filename, resolved_root)
    return ""
