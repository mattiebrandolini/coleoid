"""Runs the panel pipeline's shell tests (panel/tests/) under pytest.

The pipeline test drives panel.sh -> tail.sh -> stage.sh -> fixloop.sh -> publish.sh with a stub
launcher: no agents, no network, nothing pushed."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PANEL = Path(__file__).resolve().parent.parent / "panel"


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("git") is None, reason="needs bash and git")
@pytest.mark.parametrize("script", ["test-owner-guard.sh", "test-pipeline.sh"])
def test_panel_shell_suite(script):
    run = subprocess.run(["bash", str(PANEL / "tests" / script)], capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "all checks passed" in run.stdout


def test_every_prompt_placeholder_is_one_the_renderer_fills():
    import re
    known = {"OWNER_NAME", "SYSTEM_NAME", "GREP_COMMAND", "RECORDS_HINT"}
    for prompt in (PANEL / "prompts").glob("*.md"):
        found = set(re.findall(r"\{\{([A-Z_]+)\}\}", prompt.read_text(encoding="utf-8")))
        assert found <= known, (prompt.name, found - known)


def test_the_fix_loop_is_bounded_at_three_rounds():
    lib = (PANEL / "lib.sh").read_text(encoding="utf-8")
    assert "\nMAX_FIX_ROUNDS=3\n" in lib
    assert 'seq "$START" "$MAX_FIX_ROUNDS"' in (PANEL / "fixloop.sh").read_text(encoding="utf-8")
