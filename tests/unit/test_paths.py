from pathlib import Path

import pytest

from mybot.tools.paths import safe_path


def test_safe_path_allows_relative_path(tmp_workdir: Path):
    result = safe_path("subdir/file.txt", tmp_workdir)

    assert result == (tmp_workdir / "subdir" / "file.txt").resolve()


def test_safe_path_blocks_path_escape(tmp_workdir: Path):
    with pytest.raises(ValueError, match="Path escapes workspace"):
        safe_path("../outside.txt", tmp_workdir)
