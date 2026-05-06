"""Package steering templates → workdir sync; read steering files for system prompt."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

log = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
STEERING_FILENAMES = ("SOUL.md", "AGENTS.md", "TOOLS.md", "USER.md")


def sync_steering_templates(workdir: Path) -> None:
    """Copy missing steering markdown files from package into workdir; never overwrite."""
    root = workdir.resolve()
    if not TEMPLATES_DIR.is_dir():
        log.warning("Package templates dir missing: %s", TEMPLATES_DIR)
        return
    for name in STEERING_FILENAMES:
        src = TEMPLATES_DIR / name
        dest = root / name
        if not src.is_file():
            log.warning("Package template missing: %s", src)
            continue
        if dest.exists():
            continue
        shutil.copyfile(src, dest)
        log.info("Installed steering template: %s", dest)


def read_steering_file(workdir: Path, filename: str) -> str:
    """Prefer workdir copy; fallback to package template with warning."""
    wd = workdir.resolve()
    dest = wd / filename
    if dest.is_file():
        # 读取工作目录下的文件
        return dest.read_text(encoding="utf-8")
    pkg = TEMPLATES_DIR / filename
    if pkg.is_file():
        # 读取包中的文件
        log.warning("Steering file missing in workdir, using package copy: %s", filename)
        return pkg.read_text(encoding="utf-8")
    log.warning("No steering file for %s (workdir or package)", filename)
    return ""
