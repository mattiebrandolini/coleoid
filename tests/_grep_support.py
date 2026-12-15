"""Shared helpers for the grep runner, normaliser and strict-YAML tests.

They load their own FICTIONAL list set, ``tests/fixtures/grep1/``: every entry
is an invented placeholder (Alex Example, quill-box, zorblaxq, Gloamwick,
example-host, /srv/example-private/). The modules import
:func:`grep1_lists` so it is autouse there.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from coleoid_publishing.grep import runner as gr
from coleoid_publishing.grep.cli import main as cli_main

FIXTURES = Path(__file__).resolve().parent / "fixtures"
GREP1 = FIXTURES / "grep1"
GREP1_LISTS = GREP1 / "lists"
GREP1_PRIVATE = GREP1 / "private.yaml"
PROJECT = "example"
PROJECT_FILE = f"{gr.PROJECTS_SUBDIR}/{PROJECT}.yaml"

# Global base + private file, and the same with the example project.
BASE = gr.load_lists(None, GREP1_LISTS, GREP1_PRIVATE)
WITH_PROJECT = gr.load_lists(PROJECT, GREP1_LISTS, GREP1_PRIVATE)

# One entry, as it would appear in a list file, for tests that write their own.
ENTRY = "{id: x, category: identity, kind: word, case_sensitive: true, pattern: zork, note: n}"


@pytest.fixture(autouse=True)
def grep1_lists(_fictional_lists, monkeypatch):
    """Point both environment variables at the grep1 fictional set (after the
    conftest fixture has pointed them at the shared one)."""
    monkeypatch.setenv(gr.ENV_LISTS_DIR, str(GREP1_LISTS))
    monkeypatch.setenv(gr.ENV_PRIVATE_LIST, str(GREP1_PRIVATE))


def entry(entry_id: str) -> gr.Entry:
    return next(e for e in WITH_PROJECT.entries if e.id == entry_id)


def ids(hits) -> list[str]:
    return [h.entry_id for h in hits]


def write(tmp_path: Path, text: str, name: str = "draft.md") -> Path:
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def run_cli(*args: str) -> int:
    return cli_main([str(a) for a in args])


def lists_copy(tmp_path: Path) -> Path:
    root = tmp_path / "lists"
    if not root.exists():
        shutil.copytree(GREP1_LISTS, root)
    return root


def private_copy(tmp_path: Path, body: str | None = None) -> Path:
    p = tmp_path / "private.yaml"
    p.write_text(GREP1_PRIVATE.read_text(encoding="utf-8") if body is None else body, encoding="utf-8")
    return p


def refuses(tmp_path: Path, root: Path, project: str | None = PROJECT, text: str = "a clean draft\n") -> gr.Result:
    """Both evaluate() and the CLI exit 2 for this lists dir; the Result."""
    draft = write(tmp_path, text)
    result = gr.evaluate(draft, project, root)
    assert result.exit_code == gr.EXIT_CANNOT_EVALUATE and not result.clean and result.error, result
    rc = run_cli("--file", draft, "--lists-dir", root, *(["--project", project] if project is not None else []))
    assert rc == gr.EXIT_CANNOT_EVALUATE
    return result


def refuses_private(tmp_path: Path, monkeypatch, private: Path, project: str | None = PROJECT) -> str:
    monkeypatch.setenv(gr.ENV_PRIVATE_LIST, str(private))
    return refuses(tmp_path, GREP1_LISTS, project=project).error


def put_list(tmp_path: Path, monkeypatch, target: str, body: str) -> Path:
    """A lists dir copy with ``body`` as the global base, the project file or
    (via the environment) the private file."""
    root = lists_copy(tmp_path)
    if target == "global":
        (root / gr.GLOBAL_FILE).write_text(body, encoding="utf-8")
    elif target == "project":
        (root / PROJECT_FILE).write_text(body, encoding="utf-8")
    else:
        monkeypatch.setenv(gr.ENV_PRIVATE_LIST, str(private_copy(tmp_path, body)))
    return root


def entry_body(pattern: str, entry_id: str = "pasted") -> str:
    """A one-entry list file whose pattern is a JSON (so YAML double-quoted) string."""
    return (f"version: 1\nentries:\n  - id: {entry_id}\n    category: infrastructure\n    kind: literal\n"
            f"    case_sensitive: false\n    pattern: {json.dumps(pattern)}\n    note: n\n")


def regex_entry(pattern: str, entry_id: str = "rx") -> str:
    """A one-entry list file holding a regex entry."""
    return ("version: 1\nentries:\n  - {id: " + entry_id + ", category: identity, kind: regex,"
            " case_sensitive: false, pattern: " + json.dumps(pattern) + ", note: n}\n")
