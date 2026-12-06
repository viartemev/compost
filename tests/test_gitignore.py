"""The base's .gitignore template: per-machine Obsidian state stays out of git wherever the vault sits.

Run: uvx pytest tests
"""

import shutil
import subprocess
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("path, ignored", [
    ("wiki/.obsidian/workspace.json", True),  # the vault is wiki/: a rule anchored at the root misses it
    ("wiki/.obsidian/workspace-mobile.json", True),
    ("wiki/.obsidian/app.json", False),  # vault settings are shared between machines
])
def test_template_ignores_obsidian_workspace(tmp_path, path, ignored):
    shutil.copy(TOOL / "templates" / "gitignore", tmp_path / ".gitignore")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    r = subprocess.run(["git", "check-ignore", "-q", "--no-index", path], cwd=tmp_path)
    assert (r.returncode == 0) == ignored
