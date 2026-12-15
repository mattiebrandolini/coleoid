"""Load-time guards of the prohibition grep: strict YAML (duplicate keys,
merge keys, anchors, aliases), list errors that never echo the source, and
the regex guards (a hand-rolled word boundary, a negated class naming ``_``,
regex comment syntax, a regex that does not compile).

Lists are FICTIONAL (``tests/fixtures/grep1/``). ``zzsecretliteralqq`` stands
in for a private literal: no error text may ever contain it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from coleoid_publishing.grep import regex_guard
from coleoid_publishing.grep import runner as gr
from coleoid_publishing.grep import yaml_strict
from tests._grep_support import (  # noqa: F401 -- grep1_lists is autouse
    ENTRY,
    GREP1_PRIVATE,
    PROJECT,
    PROJECT_FILE,
    grep1_lists,
    lists_copy,
    private_copy,
    put_list,
    refuses,
    refuses_private,
    regex_entry,
    run_cli,
    write,
)

SECRET = "zzsecretliteralqq"
TARGETS = ["global", "project", "private"]
PACKAGE = Path(gr.__file__).resolve().parent


def _with_private_entry(entry_yaml: str) -> str:
    """The fictional private file with one more entry before its allowlist."""
    body = GREP1_PRIVATE.read_text(encoding="utf-8")
    assert "\nallowlist:\n" in body
    return body.replace("\nallowlist:\n", f"\n  - {entry_yaml}\nallowlist:\n", 1)


# ---- a duplicate YAML key refuses, naming its position only --------------------


def test_a_second_top_level_entries_block_in_the_global_base_exits_2(tmp_path):
    root = lists_copy(tmp_path)
    body = (root / gr.GLOBAL_FILE).read_text(encoding="utf-8")
    line = body.count("\n") + 1
    (root / gr.GLOBAL_FILE).write_text(body + f"entries:\n  - {ENTRY}\n", encoding="utf-8")
    error = refuses(tmp_path, root).error
    assert f"duplicate key at line {line} column 1" in error and "'entries'" not in error, error


def test_a_repeated_key_inside_one_global_entry_exits_2(tmp_path):
    root = lists_copy(tmp_path)
    body = (root / gr.GLOBAL_FILE).read_text(encoding="utf-8")
    old = "    pattern: Gloamwick\n"
    assert body.count(old) == 1
    (root / gr.GLOBAL_FILE).write_text(body.replace(old, old + "    pattern: zzqqxx\n"), encoding="utf-8")
    error = refuses(tmp_path, root).error
    assert "duplicate key at line" in error and "'pattern'" not in error, error


@pytest.mark.parametrize("body,key", [
    ("version: 1\nentries: []\nallowlist:\n  - {span: a, reason: b}\nallowlist:\n  - {span: c, reason: d}\n",
     "allowlist"),
    ("version: 1\nversion: 2\nentries: []\n", "version"),
    ("version: 1\nentries:\n  - {id: x, category: identity, kind: word, case_sensitive: true,"
     " pattern: zork, pattern: zzqqxx, note: n}\n", "pattern"),
    ("version: 1\nentries: []\nallowlist:\n  - {span: a, span: b, reason: c}\n", "span"),
])
def test_a_duplicate_key_in_the_project_file_exits_2_naming_its_position(tmp_path, body, key):
    root = lists_copy(tmp_path)
    (root / PROJECT_FILE).write_text(body, encoding="utf-8")
    error = refuses(tmp_path, root).error
    assert "duplicate key at line" in error and f"{key!r}" not in error, error


@pytest.mark.parametrize("body,needle", [
    (f"version: 1\nentries:\n  - &{SECRET} {{id: x}}\n", "anchor at line 3 column 5"),
    (f"version: 1\nentries: *{SECRET}\n", "alias at line 2 column 10"),
    (f"version: 1\n{SECRET}: 1\n{SECRET}: 2\nentries: []\n", "duplicate key at line 3 column 1"),
    (f"version: 1\nentries:\n  - {{id: x, {SECRET}: a, {SECRET}: b}}\n", "duplicate key at line 3 column 35"),
])
@pytest.mark.parametrize("target", TARGETS)
def test_an_anchor_alias_or_duplicate_key_names_its_position_never_its_text(tmp_path, monkeypatch, target,
                                                                              body, needle):
    error = refuses(tmp_path, put_list(tmp_path, monkeypatch, target, body)).error
    assert needle in error and SECRET not in error, error


# ---- merge keys, anchors and aliases refuse ---------------------------------------


@pytest.mark.parametrize("body,needle", [
    # a merged section dropped by an explicit one ...
    (f"version: 1\n<<: {{entries: [{ENTRY}]}}\nentries: [{ENTRY.replace('id: x', 'id: y')}]\n", "merge key '<<'"),
    # ... and an entry's merged pattern overridden by an explicit one
    ("version: 1\nentries:\n  - <<: {pattern: zork}\n    id: x\n    category: identity\n    kind: word\n"
     "    case_sensitive: true\n    pattern: zzqq\n    note: n\n", "merge key '<<'"),
    (f"version: 1\nentries:\n  - &e {ENTRY}\n", "anchor at line 3 column 5"),
    ("version: 1\nbase: &b []\nentries: *b\n", "anchor at line 2 column 7"),
    # an explicit !!merge tag on a value: no constructor, so the file is not valid YAML
    ("version: 1\nentries:\n  - !!merge {pattern: zork}\n", "not valid YAML"),
])
@pytest.mark.parametrize("target", TARGETS)
def test_a_merge_key_anchor_or_alias_exits_2_naming_it(tmp_path, monkeypatch, body, needle, target):
    error = refuses(tmp_path, put_list(tmp_path, monkeypatch, target, body)).error
    assert needle in error and "line" in error, error


def test_an_alias_alone_is_refused_by_the_strict_loader():
    with pytest.raises(yaml_strict.StrictYamlError, match=r"^alias at line 3 column 4$"):
        yaml_strict.refuse_anchors_and_aliases("x: 1\ny: 2\nz: *a\n")


def test_the_strict_loader_messages_carry_no_source_text():
    for raw in (f"a: &{SECRET} 1\n", f"a: *{SECRET}\n"):
        with pytest.raises(yaml_strict.StrictYamlError) as e:
            yaml_strict.load_strict(raw)
        assert SECRET not in str(e.value) and "line 1 column 4" in str(e.value), str(e.value)


def test_a_quoted_double_angle_key_is_a_plain_unknown_key_not_a_merge(tmp_path):
    root = lists_copy(tmp_path)
    (root / PROJECT_FILE).write_text("version: 1\n'<<': []\n", encoding="utf-8")
    assert "unknown top-level key" in refuses(tmp_path, root).error


@pytest.mark.parametrize("as_json", [False, True])
def test_an_undefined_alias_in_the_private_file_stays_off_stdout_stderr_and_json(tmp_path, monkeypatch, capsys,
                                                                                  as_json):
    body = GREP1_PRIVATE.read_text(encoding="utf-8") + f"zz: *{SECRET}\n"
    monkeypatch.setenv(gr.ENV_PRIVATE_LIST, str(private_copy(tmp_path, body)))
    rc = run_cli("--file", write(tmp_path, "a clean draft\n"), *(["--json"] if as_json else []))
    assert rc == gr.EXIT_CANNOT_EVALUATE
    captured = capsys.readouterr()
    assert "alias at line" in captured.out and SECRET not in captured.out + captured.err


# ---- a YAML error names the file, class and position, never the source -------------


@pytest.mark.parametrize("body,error_class", [
    (f"version: 1\nentries:\n  - {{id: p, pattern: {SECRET}, x: [}}\n", "ParserError"),
    (f'version: 1\nentries:\n  - {{id: p, pattern: "{SECRET}}}\n', "ScannerError"),
    (f"version: 1\nentries:\n  - pattern: {SECRET}: oops\n", "ScannerError"),
    (f"version: 1\nentries:\n  - !{SECRET} {{pattern: x}}\n", "ConstructorError"),
    (f"version: 1\nentries:\n\t- {SECRET}\n", "ScannerError"),
])
@pytest.mark.parametrize("target", TARGETS)
def test_a_yaml_syntax_error_names_class_and_position_never_the_source(tmp_path, monkeypatch, target, body,
                                                                         error_class):
    error = refuses(tmp_path, put_list(tmp_path, monkeypatch, target, body)).error
    assert "not valid YAML" in error and error_class in error and " at line " in error, error
    assert SECRET not in error, error


@pytest.mark.parametrize("as_json", [False, True])
def test_a_yaml_syntax_error_in_the_private_file_stays_off_stdout_stderr_and_json(tmp_path, monkeypatch, capsys,
                                                                                   as_json):
    private = private_copy(tmp_path, f'version: 1\nentries:\n  - {{id: p, pattern: "{SECRET}}}\n')
    monkeypatch.setenv(gr.ENV_PRIVATE_LIST, str(private))
    rc = run_cli("--file", write(tmp_path, "a clean draft\n"), *(["--json"] if as_json else []))
    assert rc == gr.EXIT_CANNOT_EVALUATE
    captured = capsys.readouterr()
    assert captured.out.strip()
    assert SECRET not in captured.out and SECRET not in captured.err
    if as_json:
        assert "ScannerError at line" in json.loads(captured.out)["error"]


def _loader_error_body(kind: str) -> str:
    if kind == "bad-date":
        # a timestamp the resolver accepts and the constructor refuses (ValueError)
        return (f"version: 1\nentries:\n  - {{id: p, category: identity, kind: literal, case_sensitive: false,"
                f" pattern: {SECRET}, note: 2026-13-45}}\n")
    # a non-printable character the YAML reader refuses (ReaderError)
    return f"version: 1\nentries:\n  - {{id: p, pattern: {SECRET}\x07}}\n"


@pytest.mark.parametrize("kind,needle", [("bad-date", "could not be loaded"), ("reader", "ReaderError at character")])
@pytest.mark.parametrize("target", TARGETS)
def test_every_yaml_error_path_names_the_file_and_position_never_the_source(tmp_path, monkeypatch, target,
                                                                              kind, needle):
    error = refuses(tmp_path, put_list(tmp_path, monkeypatch, target, _loader_error_body(kind))).error
    named = {"global": "global.yaml", "project": f"{PROJECT}.yaml", "private": "private.yaml"}[target]
    assert needle in error and named in error, error
    assert SECRET not in error, error


@pytest.mark.parametrize("target", TARGETS)
def test_a_file_that_is_not_utf8_names_the_byte_offset_not_the_byte(tmp_path, monkeypatch, target):
    root = put_list(tmp_path, monkeypatch, target, "placeholder\n")
    path = {"global": root / gr.GLOBAL_FILE, "project": root / PROJECT_FILE,
            "private": tmp_path / "private.yaml"}[target]
    path.write_bytes(f"version: 1\nentries: [{SECRET}".encode() + b"\xe9\n")
    error = refuses(tmp_path, root).error
    assert "not UTF-8 at byte" in error and "codec" not in error and "0xe9" not in error, error
    assert SECRET not in error, error


@pytest.mark.parametrize("as_json", [False, True])
@pytest.mark.parametrize("kind", ["bad-date", "reader"])
def test_the_private_files_load_errors_stay_off_stdout_stderr_and_json(tmp_path, monkeypatch, capsys, kind,
                                                                        as_json):
    monkeypatch.setenv(gr.ENV_PRIVATE_LIST, str(private_copy(tmp_path, _loader_error_body(kind))))
    rc = run_cli("--file", write(tmp_path, "a clean draft\n"), *(["--json"] if as_json else []))
    assert rc == gr.EXIT_CANNOT_EVALUATE
    captured = capsys.readouterr()
    assert "private.yaml" in captured.out and SECRET not in captured.out + captured.err


# ---- a regex that does not compile names the entry and position only ----------------


@pytest.mark.parametrize("pattern", [
    f"(?P<{SECRET}>a)(?P<{SECRET}>b)",   # "redefinition of group name '<name>'"
    f"(?P={SECRET})",                     # "unknown group name '<name>'"
    f"(?P<{SECRET}a",                     # "missing >, unterminated name '<name>'"
])
def test_a_regex_that_does_not_compile_names_the_entry_position_and_pattern_position_only(tmp_path, monkeypatch, pattern):
    body = ("version: 1\nentries:\n  - {id: re-bad, category: identity, kind: regex, case_sensitive: true,"
            f" pattern: {json.dumps(pattern)}, note: n}}\n")
    error = refuses(tmp_path, put_list(tmp_path, monkeypatch, "private", body)).error
    assert "entry #1: pattern does not compile at position" in error and "re-bad" not in error, error
    assert SECRET not in error and "group" not in error, error


# ---- a regex that hand-rolls a word boundary refuses ---------------------------------


def _project_regex(tmp_path, pattern: str) -> Path:
    root = lists_copy(tmp_path)
    (root / PROJECT_FILE).write_text(
        "version: 1\nentries:\n  - {id: x, category: identity, kind: regex, case_sensitive: true,"
        f" pattern: '{pattern}', note: n}}\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("pattern", [
    r"\bsecret\b",
    r"\Bsecret",
    r"\wsecret",
    r"[\W]secret",
    r"(?<![A-Za-z0-9_])secret",
    r"secret(?![A-Za-z0-9_])",
    # positive lookarounds opening a negated class, and other spellings of "_"
    r"(?<=[^A-Za-z0-9_])secret",
    r"secret(?=[^A-Za-z0-9_])",
    r"(?<!_)secret",
    r"(?<![A-Za-z0-9\x5f])secret",
    r"(?<![0-z])secret",
])
def test_a_regex_that_hand_rolls_a_word_boundary_exits_2(tmp_path, pattern):
    assert "word boundary" in refuses(tmp_path, _project_regex(tmp_path, pattern)).error


@pytest.mark.parametrize("pattern", [
    r"(?<=[^A-Za-z0-9])secret",            # a positive boundary that keeps "_" a boundary
    r"(?=[A-Za-z0-9+/_-]{0,9}?[0-9])x",    # a content lookahead whose class merely contains "_"
    r"(?<![A-Za-z0-9+/-])x",               # ranges that do not span "_"
])
def test_the_boundary_guard_allows_lookarounds_that_do_not_drift(pattern):
    assert not gr.hand_rolls_boundary(pattern)


# A CONSUMING negated class naming "_" is the same drift: (?:^|[^A-Za-z0-9_])x
# would make "_x_" scan clean.
CONSUMING = [
    r"(?:^|[^A-Za-z0-9_])secret",
    r"secret(?:[^A-Za-z0-9_]|$)",
    r"[^_]secret",
    r"(?:^|[^A-Za-z0-9\x5f])secret",
    r"(?:^|[^0-z])secret",
    r"(?:^|[^\]_])secret",
    r"(?:^|[^]_])secret",      # a leading "]" is content, the class still names "_"
]


@pytest.mark.parametrize("pattern", CONSUMING)
def test_a_consuming_negated_class_naming_underscore_exits_2(tmp_path, pattern):
    assert gr.hand_rolls_boundary(pattern)
    assert "word boundary" in refuses(tmp_path, _project_regex(tmp_path, pattern)).error


def test_a_consuming_negated_class_in_the_private_file_exits_2_naming_the_position_not_the_pattern(
        tmp_path, monkeypatch, capsys):
    literal = "SECRETLITERALzz"
    body = _with_private_entry("{id: drift-repro, category: identity, kind: regex, case_sensitive: true,"
                               f" pattern: '(?:^|[^A-Za-z0-9_]){literal}', note: n}}")
    error = refuses_private(tmp_path, monkeypatch, private_copy(tmp_path, body))
    assert "entry #" in error and "word boundary" in error and literal not in error and "drift-repro" not in error
    capsys.readouterr()
    rc = run_cli("--file", write(tmp_path, f"_{literal}_ here\n"), "--project", PROJECT)
    assert rc == gr.EXIT_CANNOT_EVALUATE
    assert literal not in capsys.readouterr().out


@pytest.mark.parametrize("pattern", [
    r"\[^_]secret",          # an escaped "[" opens no class
    r"[\]^_]secret",         # "^" not first: a positive class, "_" content
    r"[^]A-Z]secret",        # a leading "]" is content; the negated class names no "_"
    r"[^A-Za-z0-9]secret",   # the {wl} rule written by hand, "_" still a boundary
])
def test_the_negated_class_guard_allows_classes_that_do_not_drift(pattern):
    assert not gr.hand_rolls_boundary(pattern)


@pytest.mark.parametrize("example", [r"(?<=[\s(])x", r"(?<!\S)x", r"x(?!\S)"])
def test_the_declared_residue_of_the_lexical_guard_loads_and_misses_underscore_x(example):
    """The guard is lexical: a positive whitelist boundary (or a negated \\S)
    is not refused, and such a rule does miss ``_x_``. Declared residue."""
    assert not gr.hand_rolls_boundary(example)
    assert gr.compile_entry("regex", example, True).search("_x_") is None


# ---- regex comment syntax refuses -------------------------------------------------
#
# A "[" inside a comment opened a phantom class in the lexical scanner and
# swallowed a real negated class naming "_".

COMMENT = [
    r"(?#[)(?:^|[^A-Za-z0-9_])gloamwick",     # comment group
    "(?x)#[\n(?:^|[^A-Za-z0-9_])gloamwick",   # verbose-mode comment
    r"gloam(?#a note)wick",
    r"(?x)gloam wick",
    r"(?ix)gloamwick",
    r"(?x:gloam wick)",
    r"(?i-x:gloamwick)",
]


@pytest.mark.parametrize("pattern", COMMENT)
def test_regex_comment_syntax_in_a_list_entry_exits_2(tmp_path, monkeypatch, pattern):
    error = refuses(tmp_path, put_list(tmp_path, monkeypatch, "project", regex_entry(pattern, "cm1"))).error
    assert "comment" in error and "entry #1" in error and "cm1" not in error, error


def test_regex_comment_syntax_in_the_private_file_names_the_position_not_the_pattern(tmp_path, monkeypatch, capsys):
    body = _with_private_entry("{id: cm-repro, category: identity, kind: regex, case_sensitive: true,"
                               " pattern: '(?#[)(?:^|[^A-Za-z0-9_])SECRETLITERALzz', note: n}")
    monkeypatch.setenv(gr.ENV_PRIVATE_LIST, str(private_copy(tmp_path, body)))
    rc = run_cli("--file", write(tmp_path, "_SECRETLITERALzz_ here\n"), "--project", PROJECT)
    assert rc == gr.EXIT_CANNOT_EVALUATE
    out = capsys.readouterr().out
    assert "entry #" in out and "SECRETLITERALzz" not in out and "cm-repro" not in out


@pytest.mark.parametrize("pattern", [r"gloam\(?#wick", r"gloam\(\?x\)wick", r"(?i)gloamwick", r"(?:gloam)wick"])
def test_an_escaped_paren_or_a_flag_group_without_x_still_loads(tmp_path, monkeypatch, pattern):
    root = put_list(tmp_path, monkeypatch, "project", regex_entry(pattern, "cm1"))
    lists = gr.load_lists(PROJECT, root, GREP1_PRIVATE)
    assert any(e.id == "cm1" for e in lists.entries)


# ---- one boundary definition --------------------------------------------------------


def test_the_boundary_and_its_guard_are_defined_once():
    assert gr._WORD_LEFT is regex_guard.WORD_LEFT and gr._WORD_RIGHT is regex_guard.WORD_RIGHT
    assert gr.hand_rolls_boundary is regex_guard.hand_rolls_boundary
    defines_line_starts = []
    for path in sorted(PACKAGE.glob("*.py")):
        src = path.read_text(encoding="utf-8")
        if "def _line_starts" in src:
            defines_line_starts.append(path.name)
        if path.name == "regex_guard.py":
            continue
        assert "(?<![A-Za-z0-9])" not in src and "[bBwW]" not in src, path.name
    assert defines_line_starts == ["runner.py"]
