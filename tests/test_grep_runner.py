"""The prohibition grep runner: loading and validating the lists, matching
semantics (literal, word, name, regex), the allowlist, the exit-2 refusals,
the private list, the JSON output and the CLI.

Every list here is FICTIONAL (``tests/fixtures/grep1/``): invented
placeholders only. Samples that a test needs are written out because they
are invented too.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from coleoid_publishing.grep import runner as gr
from tests._grep_support import (  # noqa: F401 -- grep1_lists is autouse
    BASE,
    ENTRY,
    FIXTURES,
    GREP1_LISTS,
    GREP1_PRIVATE,
    PROJECT,
    PROJECT_FILE,
    WITH_PROJECT,
    entry,
    entry_body,
    grep1_lists,
    ids,
    lists_copy,
    private_copy,
    put_list,
    refuses,
    refuses_private,
    run_cli,
    write,
)

# One sample per category, each expected to fire exactly one entry.
ONE_PER_CATEGORY = {
    "identity": ("fx-email-any", "write to someone@mail.example.test today"),
    "paths": ("fx-private-dir", "the file sits in /srv/example-private/notes"),
    "infrastructure": ("fx-host-port", "open example-host:8080 in a browser"),
    "internal-name": ("fx-codename", "the Gloamwick queue"),
    "raw-records": ("fx-chat-link", "see chat-log://abc for it"),
    "credentials": ("fx-key-shape", "key EXK_" + "Q" * 20 + " here"),
    "students": ("fx-record-number", "record 1234567 here"),
    "health": ("fx-health-phrase", "after Placeholder Clinic Visit today"),
    "relational": ("fx-relative", "Cousin Placeholder called"),
}


def _one_per_category_draft() -> str:
    lines = ["# A draft with exactly one prohibited span per category", ""]
    for _entry_id, sample in ONE_PER_CATEGORY.values():
        lines.append(f"Line: {sample}.")
    return "\n".join(lines) + "\n"


# ---- the loaded lists ------------------------------------------------------


def test_every_category_is_seeded_and_every_file_is_versioned_in_load_order():
    assert {e.category for e in BASE.entries} == set(gr.CATEGORIES)
    assert [Path(f["path"]).name for f in WITH_PROJECT.files] == ["global.yaml", "private.yaml", "example.yaml"]
    assert all(f["version"] for f in WITH_PROJECT.files)


def test_allowlist_spans_each_carry_a_reason():
    assert WITH_PROJECT.allowlist
    assert all(a.reason.strip() for a in WITH_PROJECT.allowlist)


def test_every_fixture_list_parses_strictly_holds_no_invisible_and_loads():
    """Every fictional list in the repo (this set, the shared test set, the
    examples) parses under the strict loader, holds no invisible code point in
    a pattern or span, and loads under every guard (it has regex entries)."""
    sets = [(GREP1_LISTS, GREP1_PRIVATE), (FIXTURES / "lists", FIXTURES / "private_fictional.yaml")]
    examples = Path(__file__).resolve().parent.parent / "examples" / "lists"
    if (examples / gr.GLOBAL_FILE).is_file():
        sets.append((examples, FIXTURES / "private_fictional.yaml"))
    for root, private in sets:
        for path in [root / gr.GLOBAL_FILE, private, *sorted((root / gr.PROJECTS_SUBDIR).glob("*.yaml"))]:
            assert isinstance(gr._read_yaml(path), dict), path
        for project in [None, *(p.stem for p in sorted((root / gr.PROJECTS_SUBDIR).glob("*.yaml")))]:
            lists = gr.load_lists(project, root, private)
            assert [e for e in lists.entries if e.kind == "regex"], root
            for e in lists.entries:
                assert gr.invisible_code_point(e.pattern) is None, e.id
            for a in lists.allowlist:
                assert gr.invisible_code_point(a.span) is None, a.reason


# ---- one hit per category --------------------------------------------------


def test_each_category_fires_exactly_once_and_nothing_else():
    hits = gr.scan(_one_per_category_draft(), WITH_PROJECT)
    assert sorted(ids(hits)) == sorted(eid for eid, _ in ONE_PER_CATEGORY.values())
    assert sorted(h.category for h in hits) == sorted(gr.CATEGORIES)
    # line numbers follow the draft's order: header, blank, then one per line
    assert [h.line for h in hits] == list(range(3, 3 + len(ONE_PER_CATEGORY)))


@pytest.mark.parametrize("category", list(ONE_PER_CATEGORY))
def test_each_category_alone_refuses_with_category_line_and_id(tmp_path, capsys, category):
    entry_id, sample = ONE_PER_CATEGORY[category]
    draft = write(tmp_path, f"clean first line\n{sample}\n")
    assert run_cli("--file", draft, "--project", PROJECT) == gr.EXIT_HITS
    out = capsys.readouterr().out
    assert out.startswith("REFUSED:")
    assert "line 2 " in out and f"[{category}]" in out and entry_id in out


def test_line_and_col_are_one_based_at_match_start():
    [hit] = gr.scan("first\nsecond\n    /srv/example-private/x\n", BASE)
    assert (hit.line, hit.col, hit.matched) == (3, 5, "/srv/example-private/")


# ---- clean drafts ----------------------------------------------------------


@pytest.mark.parametrize("text", [
    "a 40-char git sha 0123456789abcdef0123456789abcdef01234567 is fine",
    "the public dir /srv/example-public/ is fine",
    "a gloamwicks pun and the Gloam wick",
    "open example-host without a port",
])
def test_near_misses_do_not_hit(text):
    assert gr.scan(text, WITH_PROJECT) == []


def test_a_clean_draft_exits_0_at_the_cli(tmp_path, capsys):
    draft = write(tmp_path, "A plain paragraph about octopus skin.\n")
    assert run_cli("--file", draft, "--project", PROJECT) == gr.EXIT_CLEAN
    out = capsys.readouterr().out
    assert out.startswith("CLEAN:") and "global.yaml v1" in out


def test_every_literal_word_and_name_entry_hits_its_own_pattern():
    """Self-consistency: each entry's pattern, written in a sentence, hits it."""
    for e in WITH_PROJECT.entries:
        if e.kind != "regex":
            assert e.id in ids(gr.scan(f"see {e.pattern} here", WITH_PROJECT)), e.id


# ---- word boundaries -------------------------------------------------------


def test_a_case_sensitive_word_entry_is_word_bounded():
    pat = entry("fx-relative").pattern
    assert ids(gr.scan(f"{pat} said hi", BASE)) == ["fx-relative"]
    assert ids(gr.scan(f"{pat}'s idea", BASE)) == ["fx-relative"]
    for clean in (f"{pat.lower()}tern", f"{pat}tern", f"{pat}rick", f"{pat.lower()} on the back"):
        assert gr.scan(clean, BASE) == [], clean


def test_a_case_insensitive_word_entry_is_word_bounded():
    name = entry("fx-codename").pattern
    for form in (name, name.lower(), name.upper()):
        assert ids(gr.scan(f"the {form} queue", BASE)) == ["fx-codename"]
    assert gr.scan(f"{name.lower()}s and {name.lower()}d", BASE) == []


def test_a_hard_wrapped_phrase_still_hits():
    wrapped = entry("fx-health-phrase").pattern.replace(" ", "\n  ")
    assert ids(gr.scan(f"after {wrapped} today", BASE)) == ["fx-health-phrase"]


# ---- allowlist -------------------------------------------------------------

BYLINE = "By Alex Example"
CONTACT = "alex@mail.example.test"


def test_the_byline_passes_but_an_email_beside_it_still_hits():
    hits = gr.scan(f"{BYLINE} (someone@mail.example.test)\n", WITH_PROJECT)
    assert ids(hits) == ["fx-email-any"]
    assert hits[0].matched == "someone@mail.example.test"


def test_the_allowlist_is_what_suppresses_the_byline():
    """The same draft without the project's allowlist hits on the name, so the
    passing scan is not vacuous."""
    text = f"{BYLINE}\n"
    assert gr.scan(text, WITH_PROJECT) == []
    assert ids(gr.scan(text, BASE)) == ["fx-person"]


def test_every_allowlisted_span_passes_alone():
    for allow in WITH_PROJECT.allowlist:
        assert gr.scan(f"see {allow.span} now", WITH_PROJECT) == [], allow.span


def test_the_allowlist_never_disables_the_pattern_elsewhere():
    hits = gr.scan(f"{BYLINE}\nand later Alex Example alone\n", WITH_PROJECT)
    assert ids(hits) == ["fx-person"] and hits[0].line == 2


@pytest.mark.parametrize("prefix,suffix", [("x", ""), ("", ".evil"), ("evil.", "")])
def test_a_hit_running_past_the_allowlisted_span_still_hits(prefix, suffix):
    assert "fx-email-any" in ids(gr.scan(f"mail {prefix}{CONTACT}{suffix} now", WITH_PROJECT))


def test_an_allowlisted_address_passes_exactly():
    assert gr.scan(f"mail {CONTACT} now", WITH_PROJECT) == []
    assert ids(gr.scan(f"mail {CONTACT} now", BASE)) == ["fx-email-any"]


def test_a_project_allowlist_span_suppresses_only_inside_it():
    assert gr.scan("the Project Placeholder Public Edition ships", WITH_PROJECT) == []
    assert ids(gr.scan("the Project Placeholder beta ships", WITH_PROJECT)) == ["fx-project-codename"]


# ---- per-project additions -------------------------------------------------


def test_project_additions_apply_only_under_that_project(tmp_path):
    root = lists_copy(tmp_path)
    (root / gr.PROJECTS_SUBDIR / "demo.yaml").write_text(
        "version: 1\nentries:\n  - {id: demo-x, category: identity, kind: word,"
        " case_sensitive: true, pattern: Zorblax, note: test}\n", encoding="utf-8")
    draft = write(tmp_path, "hello Zorblax\n")
    assert gr.evaluate(draft, "demo", root).exit_code == gr.EXIT_HITS
    assert gr.evaluate(draft, None, root).exit_code == gr.EXIT_CLEAN


# ---- fail-closed exits -----------------------------------------------------


def test_missing_global_list_exits_2(tmp_path):
    root = lists_copy(tmp_path)
    (root / gr.GLOBAL_FILE).unlink()
    assert "missing" in refuses(tmp_path, root).error


def test_malformed_yaml_exits_2(tmp_path):
    root = lists_copy(tmp_path)
    (root / gr.GLOBAL_FILE).write_text("version: 1\nentries: [\n  - {id: x\n", encoding="utf-8")
    assert "not valid YAML" in refuses(tmp_path, root).error


def test_unknown_project_exits_2(tmp_path):
    assert "unknown project" in refuses(tmp_path, GREP1_LISTS, project="no-such-project").error


@pytest.mark.parametrize("slug", ["../global", "Example", "a/b", ""])
def test_invalid_project_slug_exits_2(tmp_path, slug):
    refuses(tmp_path, GREP1_LISTS, project=slug)


def test_malformed_project_file_exits_2(tmp_path):
    root = lists_copy(tmp_path)
    (root / PROJECT_FILE).write_text("version: 1\nallowlist: {span: x}\n", encoding="utf-8")
    refuses(tmp_path, root)


def test_empty_list_exits_2(tmp_path):
    root = lists_copy(tmp_path)
    (root / gr.GLOBAL_FILE).write_text("version: 1\nentries: []\n", encoding="utf-8")
    assert "no entries" in refuses(tmp_path, root, project=None).error


@pytest.mark.parametrize("bad_entry,needle", [
    ("{id: x, category: identity, kind: regex, case_sensitive: true, pattern: '(', note: n}", "does not compile"),
    ("{id: x, category: identity, kind: regex, case_sensitive: true, pattern: 'a*', note: n}", "empty string"),
    ("{id: x, category: gossip, kind: word, case_sensitive: true, pattern: a, note: n}", "unknown category"),
    ("{id: x, category: identity, kind: fuzzy, case_sensitive: true, pattern: a, note: n}", "unknown kind"),
    ("{id: x, category: identity, kind: word, case_sensitive: maybe, pattern: a, note: n}", "case_sensitive"),
    ("{id: x, category: identity, kind: word, case_sensitive: true, pattern: '', note: n}", "non-empty"),
    ("{id: x, category: identity, kind: word, case_sensitive: true, pattern: a}", "missing field"),
    ("{id: fx-email-any, category: identity, kind: word, case_sensitive: true, pattern: a, note: n}", "duplicate"),
])
def test_a_bad_entry_exits_2(tmp_path, bad_entry, needle):
    root = lists_copy(tmp_path)
    (root / PROJECT_FILE).write_text(f"version: 1\nentries:\n  - {bad_entry}\n", encoding="utf-8")
    assert needle in refuses(tmp_path, root).error


@pytest.mark.parametrize("header", ["entries: []", "version: ''\nentries: []", "version: true\nentries: []"])
def test_a_missing_or_invalid_version_exits_2(tmp_path, header):
    root = lists_copy(tmp_path)
    (root / PROJECT_FILE).write_text(header + "\n", encoding="utf-8")
    assert "version" in refuses(tmp_path, root).error


def test_an_allowlist_in_the_global_base_exits_2(tmp_path):
    root = lists_copy(tmp_path)
    text = (root / gr.GLOBAL_FILE).read_text(encoding="utf-8")
    (root / gr.GLOBAL_FILE).write_text(text + "allowlist:\n  - {span: x, reason: y}\n", encoding="utf-8")
    assert "may not carry an allowlist" in refuses(tmp_path, root).error


@pytest.mark.parametrize("global_body", ["version: 1\nentries: []\n", "version: 1\nentries:\n", "version: 1\n"])
def test_an_empty_global_base_exits_2_even_when_the_project_adds_entries(tmp_path, global_body):
    root = lists_copy(tmp_path)
    (root / gr.GLOBAL_FILE).write_text(global_body, encoding="utf-8")
    (root / PROJECT_FILE).write_text(f"version: 1\nentries:\n  - {ENTRY}\n", encoding="utf-8")
    assert "global base has no entries" in refuses(tmp_path, root).error


@pytest.mark.parametrize("file,body,key", [
    (PROJECT_FILE, f"version: 1\nadditons:\n  - {ENTRY}\n", "additons"),
    (PROJECT_FILE, "version: 1\nentries: []\nallow_list:\n  - {span: x, reason: y}\n", "allow_list"),
    (PROJECT_FILE, "version: 1\nentires: []\n", "entires"),
    (gr.GLOBAL_FILE, None, "entires"),
])
def test_an_unknown_top_level_key_exits_2_without_naming_it(tmp_path, file, body, key):
    root = lists_copy(tmp_path)
    if body is None:  # the global base with its entries key misspelled
        body = (root / file).read_text(encoding="utf-8").replace("\nentries:", "\nentires:")
    (root / file).write_text(body, encoding="utf-8")
    error = refuses(tmp_path, root).error
    assert "unknown top-level key" in error and key not in error, error


def test_an_unknown_key_on_an_entry_exits_2_naming_its_position_not_the_key(tmp_path):
    root = lists_copy(tmp_path)
    (root / PROJECT_FILE).write_text(
        "version: 1\nentries:\n  - {id: x, category: identity, kind: word, case_sensitive: true,"
        " pattern: zork, note: n}\n  - {id: y, category: identity, kind: word, case_sensitive: true,"
        " pattern: zork, note: n, cas_sensitive: false}\n", encoding="utf-8")
    error = refuses(tmp_path, root).error
    assert "entry #2 has 1 unknown key" in error and "cas_sensitive" not in error, error


def test_an_unreadable_missing_or_empty_draft_exits_2(tmp_path):
    for draft in (tmp_path / "nope.md", write(tmp_path, "   \n", "empty.md")):
        assert gr.evaluate(draft, PROJECT).exit_code == gr.EXIT_CANNOT_EVALUATE
        assert run_cli("--file", draft) == gr.EXIT_CANNOT_EVALUATE
    binary = tmp_path / "bin.md"
    binary.write_bytes(b"\xff\xfe\x00bad")
    assert gr.evaluate(binary).exit_code == gr.EXIT_CANNOT_EVALUATE
    assert run_cli("--file", binary) == gr.EXIT_CANNOT_EVALUATE


def test_an_unforeseen_error_in_scan_exits_2_not_0(tmp_path, monkeypatch):
    def boom(text, lists):
        raise RuntimeError("unforeseen")
    monkeypatch.setattr(gr, "scan", boom)
    result = gr.evaluate(write(tmp_path, "a clean draft\n"), PROJECT)
    assert result.exit_code == gr.EXIT_CANNOT_EVALUATE and "unforeseen" in result.error


def test_an_unforeseen_error_in_evaluate_exits_2_at_the_cli(tmp_path, monkeypatch, capsys):
    def boom(*a, **k):
        raise RuntimeError("unforeseen")
    monkeypatch.setattr(gr, "evaluate", boom)
    assert run_cli("--file", write(tmp_path, "a clean draft\n")) == gr.EXIT_CANNOT_EVALUATE
    assert capsys.readouterr().out.startswith("REFUSED (could not evaluate)")


def test_missing_lists_dir_or_private_list_configuration_exits_2(tmp_path, monkeypatch):
    """Neither list location has a default: unset (or blank) is exit 2."""
    draft = write(tmp_path, "a clean draft\n")
    for blank in (None, "   "):
        if blank is None:
            monkeypatch.delenv(gr.ENV_PRIVATE_LIST, raising=False)
        else:
            monkeypatch.setenv(gr.ENV_PRIVATE_LIST, blank)
        result = gr.evaluate(draft, PROJECT)
        assert result.exit_code == gr.EXIT_CANNOT_EVALUATE and "no private list" in result.error
        assert run_cli("--file", draft) == gr.EXIT_CANNOT_EVALUATE
    # an explicit --private-list wins over the missing variable
    assert run_cli("--file", draft, "--private-list", GREP1_PRIVATE) == gr.EXIT_CLEAN
    monkeypatch.delenv(gr.ENV_LISTS_DIR)
    result = gr.evaluate(draft, PROJECT, private_path=GREP1_PRIVATE)
    assert result.exit_code == gr.EXIT_CANNOT_EVALUATE and "no lists directory" in result.error
    assert run_cli("--file", draft, "--private-list", GREP1_PRIVATE, "--lists-dir", GREP1_LISTS) == gr.EXIT_CLEAN


# ---- --json contract -------------------------------------------------------


def test_json_on_hits_clean_and_refusal(tmp_path, capsys):
    dirty = write(tmp_path, "x\nsomeone@mail.example.test\n", "dirty.md")
    assert run_cli("--file", dirty, "--project", PROJECT, "--json") == 1
    out = json.loads(capsys.readouterr().out)
    assert out["clean"] is False and out["exit_code"] == 1 and out["error"] is None
    assert out["hits"] == [{"line": 2, "col": 1, "category": "identity",
                            "entry_id": "fx-email-any", "matched": "someone@mail.example.test"}]
    assert [Path(f["path"]).name for f in out["lists"]] == ["global.yaml", "private.yaml", "example.yaml"]
    assert all(isinstance(f["version"], int) for f in out["lists"])

    clean_draft = write(tmp_path, "A plain paragraph.\n", "clean.md")
    assert run_cli("--file", clean_draft, "--project", PROJECT, "--json") == 0
    clean = json.loads(capsys.readouterr().out)
    assert clean["clean"] is True and clean["hits"] == [] and clean["exit_code"] == 0

    assert run_cli("--file", dirty, "--project", "no-such-project", "--json") == 2
    body = json.loads(capsys.readouterr().out)
    assert body["clean"] is False and body["exit_code"] == 2 and body["error"]


# ---- a record-number shape: a regex with its own boundaries -----------------


@pytest.mark.parametrize("text,hits", [
    ("id 1234567 here", True),
    ("id 1234567.", True),
    ("ref 1234567890", True),
    ("sha 0123456789abcdef", False),
    ("pi 3.1415926", False),
    ("1,234,567 rows", False),
    ("on 2026-11-29", False),
    ("only 12345", False),
])
def test_a_record_number_shape_is_a_standalone_number(text, hits):
    assert (ids(gr.scan(text, BASE)) == ["fx-record-number"]) is hits


# ---- an underscore is a word boundary ---------------------------------------
#
# Markdown renders _x_ / __x__ as the bare word, and x_DB / db_x name it in
# code, so every bounded entry must still hit.

_WORD_ENTRIES = [e for e in WITH_PROJECT.entries if e.kind in ("word", "name")]
_BOUNDED_REGEX_ENTRIES = [
    e for e in WITH_PROJECT.entries
    if e.kind == "regex" and e.pattern.startswith("{wl}") and e.pattern.endswith("{wr}")
]
# A sample each bounded regex entry's core matches (checked by fullmatch below).
_REGEX_SAMPLES = {
    "fx-email-any": "someone@mail.example.test",
    "fx-host-port": "example-host:8080",
    "fx-key-shape": "EXK_" + "A1" * 10,
}
_UNDERSCORE_FORMS = ("_{x}_", "__{x}__", "{x}_SUFFIX", "PREFIX_{x}", "the _{x}_ here", "`{x}_db`")


def test_the_shared_boundary_does_not_count_underscore_as_a_word_character():
    assert "_" not in gr._WORD_LEFT and "_" not in gr._WORD_RIGHT
    assert len(_WORD_ENTRIES) >= 5 and len(_BOUNDED_REGEX_ENTRIES) >= 3
    assert sorted(_REGEX_SAMPLES) == sorted(e.id for e in _BOUNDED_REGEX_ENTRIES)
    for e in _BOUNDED_REGEX_ENTRIES:
        core = e.pattern[len("{wl}"):-len("{wr}")]
        assert re.fullmatch(core, _REGEX_SAMPLES[e.id], 0 if e.case_sensitive else re.IGNORECASE), e.id


@pytest.mark.parametrize("form", _UNDERSCORE_FORMS)
@pytest.mark.parametrize("e", _WORD_ENTRIES, ids=lambda e: e.id)
def test_every_word_and_name_entry_hits_inside_underscores(e, form):
    assert e.id in ids(gr.scan(form.format(x=e.pattern), WITH_PROJECT)), (e.id, form)


@pytest.mark.parametrize("form", _UNDERSCORE_FORMS)
@pytest.mark.parametrize("e", _BOUNDED_REGEX_ENTRIES, ids=lambda e: e.id)
def test_every_bounded_regex_entry_hits_inside_underscores(e, form):
    assert e.id in ids(gr.scan(form.format(x=_REGEX_SAMPLES[e.id]), WITH_PROJECT)), (e.id, form)


@pytest.mark.parametrize("text,entry_id", [
    ("key _EXK_" + "A1B2C3D4E5" * 2 + "_ here", "fx-key-shape"),
    ("see _chat-log://abc_ below", "fx-chat-link"),
    ("box_quill-box_x", "fx-machine"),
    ("open _example-host:8080_ now", "fx-host-port"),
    ("id_12345678 row", "fx-record-number"),
])
def test_one_sided_and_custom_boundaries_also_treat_underscore_as_a_boundary(text, entry_id):
    assert entry_id in ids(gr.scan(text, WITH_PROJECT))


def test_placeholders_expand_and_an_escaped_backslash_b_is_not_a_boundary(tmp_path):
    root = lists_copy(tmp_path)
    (root / PROJECT_FILE).write_text(
        "version: 1\nentries:\n"
        "  - {id: x-bounded, category: identity, kind: regex, case_sensitive: true, pattern: '{wl}zork{wr}', note: n}\n"
        "  - {id: x-backslash, category: identity, kind: regex, case_sensitive: true, pattern: 'q\\\\bq', note: n}\n",
        encoding="utf-8")
    lists = gr.load_lists(PROJECT, root)
    assert ids(gr.scan("a _zork_ b", lists)) == ["x-bounded"]
    assert gr.scan("zorks and xzork", lists) == []
    assert ids(gr.scan("q\\bq", lists)) == ["x-backslash"]


# ---- a name entry hits across space, _ and - --------------------------------


@pytest.mark.parametrize("form,hits", [
    ("{a}-{b}", True), ("{A} {B}", True), ("{a}_{b}", True), ("{a}{b}", True), ("{A}{B}", True),
    ("{a}--{b}", True), ("{a} \n {b}", True), ("_{a}_{b}_", True), ("{A}_{B}_PATH", True),
    ("{a}{b}s", False), ("super{a}-{b}", False), ("{a}", False), ("{b}", False), ("{a}.{b}", False),
])
@pytest.mark.parametrize("entry_id", ["fx-machine", "fx-person"])
def test_a_name_entry_hits_whatever_joins_its_parts(entry_id, form, hits):
    e = entry(entry_id)
    assert e.kind == "name"
    a, b = re.split(r"[\s_-]+", e.pattern)
    text = "on " + form.format(a=a, b=b, A=a.upper(), B=b.upper()) + " now"
    assert (entry_id in ids(gr.scan(text, WITH_PROJECT))) is hits, text


def test_the_name_kind_is_case_sensitive_when_asked(tmp_path):
    private = private_copy(tmp_path, "version: 1\nentries:\n  - {id: n, category: infrastructure, kind: name,"
                                     " case_sensitive: true, pattern: Vex-Hall, note: n}\n")
    lists = gr.load_lists(private_path=private)
    assert ids(gr.scan("at VexHall and Vex_Hall", lists)) == ["n", "n"]
    assert gr.scan("at vexhall", lists) == []


# ---- the REQUIRED private file ---------------------------------------------


def test_the_private_file_is_loaded_and_its_entries_hit_with_their_category():
    assert any(Path(f["path"]) == GREP1_PRIVATE for f in WITH_PROJECT.files)
    hits = gr.scan("x\nquill-box is up\n", WITH_PROJECT)
    assert [(h.entry_id, h.category, h.line) for h in hits] == [("fx-machine", "infrastructure", 2)]


@pytest.mark.parametrize("body,needle", [
    (None, "list file missing"),
    ("", "not a mapping"),
    ("version: 1\n", "private file has no entries"),
    ("version: 1\nentries: []\n", "private file has no entries"),
    ("version: 1\nentries: [\n", "not valid YAML"),
    (f"entries:\n  - {ENTRY}\n", "version"),
    (f"version: 1\nentries:\n  - {ENTRY}\nextras: []\n", "unknown top-level key"),
])
def test_a_missing_empty_or_malformed_private_file_exits_2(tmp_path, monkeypatch, body, needle):
    private = tmp_path / "private.yaml"
    if body is not None:
        private.write_text(body, encoding="utf-8")
    assert needle in refuses_private(tmp_path, monkeypatch, private)
    assert needle in refuses_private(tmp_path, monkeypatch, private, project=None)


def test_an_unreadable_private_file_exits_2(tmp_path, monkeypatch):
    unreadable = tmp_path / "private-dir.yaml"
    unreadable.mkdir()  # reading a directory fails like an unreadable file, even as root
    assert "unreadable" in refuses_private(tmp_path, monkeypatch, unreadable)
    binary = tmp_path / "private-bin.yaml"
    binary.write_bytes(b"\xff\xfe\x00bad")
    assert "unreadable" in refuses_private(tmp_path, monkeypatch, binary)


def test_a_bad_private_entry_exits_2_without_echoing_its_pattern(tmp_path, monkeypatch):
    secret = "zzsecretliteralqq"
    for bad in (f"{{id: p, category: identity, kind: fuzzy, case_sensitive: true, pattern: {secret}, note: n}}",
                f"{secret}",
                f"{{id: p, category: identity, kind: regex, case_sensitive: true, pattern: '({secret}', note: n}}"):
        private = private_copy(tmp_path, f"version: 1\nentries:\n  - {bad}\n")
        error = refuses_private(tmp_path, monkeypatch, private)
        assert secret not in error, error


@pytest.mark.parametrize("bad,kind", [
    # a private literal typed as a key, as a category, as an id (twice), or as a top-level key
    ("entries:\n  - {{id: p, category: identity, kind: word, case_sensitive: true, pattern: zork, note: n,"
     " {secret}: x}}\n", "entry #1 has 1 unknown key"),
    ("entries:\n  - {{id: p, category: {secret}, kind: word, case_sensitive: true, pattern: zork, note: n}}\n",
     "entry #1: unknown category"),
    ("entries:\n  - {{id: p, category: identity, kind: {secret}, case_sensitive: true, pattern: zork, note: n}}\n",
     "entry #1: unknown kind"),
    ("entries:\n  - {{id: p, category: identity, kind: word, case_sensitive: true, pattern: zork, note: n}}\n"
     "  - {{id: {secret}, category: identity, kind: word, case_sensitive: {secret}, pattern: zork, note: n}}\n",
     "entry #2: case_sensitive must be true or false"),
    ("entries:\n  - {{id: {secret}, category: identity, kind: word, case_sensitive: true, pattern: zork, note: n}}\n"
     "  - {{id: {secret}, category: identity, kind: word, case_sensitive: true, pattern: zark, note: n}}\n",
     "duplicate entry id"),
    ("{secret}: 1\nentries:\n  - {{id: p, category: identity, kind: word, case_sensitive: true, pattern: zork,"
     " note: n}}\n", "1 unknown top-level key"),
])
def test_a_private_schema_error_names_the_position_and_kind_never_the_key_or_value(tmp_path, monkeypatch, bad, kind):
    secret = "zzsecretliteralqq"
    private = private_copy(tmp_path, "version: 1\n" + bad.format(secret=secret))
    error = refuses_private(tmp_path, monkeypatch, private)
    assert kind in error and secret not in error, error
    draft = write(tmp_path, "a clean draft\n")
    result = gr.evaluate(draft, PROJECT, GREP1_LISTS)
    assert secret not in gr.render_text(result, draft) + json.dumps(result.as_dict()), error


def test_a_private_id_that_repeats_a_committed_id_exits_2(tmp_path, monkeypatch):
    private = private_copy(tmp_path, "version: 1\nentries:\n  - {id: fx-codename, category: identity,"
                                     " kind: word, case_sensitive: true, pattern: zork, note: n}\n")
    assert "duplicate entry id" in refuses_private(tmp_path, monkeypatch, private)


def test_a_private_allowlist_span_applies_only_under_its_project():
    assert gr.scan(f"{BYLINE}\n", WITH_PROJECT) == []
    assert ids(gr.scan(f"{BYLINE}\n", BASE)) == ["fx-person"]
    # allowlisted for other-project only
    assert ids(gr.scan("Signed Alex Example\n", WITH_PROJECT)) == ["fx-person"]
    private_spans = [a for a in WITH_PROJECT.allowlist if a.source == str(GREP1_PRIVATE)]
    assert {a.span for a in private_spans} == {BYLINE, CONTACT}


@pytest.mark.parametrize("allow", [
    "{span: x, reason: y}",
    "{project: example, span: x}",
    "{project: Ex/Ample, span: x, reason: y}",
    "{project: example, span: '', reason: y}",
    "{project: example, span: x, reason: y, extra: z}",
])
def test_a_malformed_private_allowlist_entry_exits_2(tmp_path, monkeypatch, allow):
    body = GREP1_PRIVATE.read_text(encoding="utf-8") + f"  - {allow}\n"
    assert "allowlist" in refuses_private(tmp_path, monkeypatch, private_copy(tmp_path, body))


# ---- the threat model heads the runner ---------------------------------------


def test_the_threat_model_heads_the_module_docstring():
    doc = gr.__doc__
    assert doc.index("THREAT MODEL") < doc.index("FAIL-CLOSED")
    assert "FIRST of two barriers" in doc and "residue" in doc.lower()


# ---- an invisible pasted into a pattern or span refuses ----------------------
#
# A name pasted from a hyphenated web page can carry a soft hyphen: it loads,
# and it can never match a normalised draft. Every list file refuses it at
# load, naming the entry and the code point, never the pattern.

_PASTED_INVISIBLES = ["­", "​", "﻿", "⁠", "‎", "͏", "️", "\U000e0041"]


def _yaml_quoted(pattern: str, spelling: str) -> str:
    """``pattern`` as a YAML double-quoted scalar: the code points written
    raw (pasted) or as a ``\\UXXXXXXXX`` escape (typed)."""
    if spelling == "raw":
        return '"' + pattern + '"'
    return '"' + "".join(c if c.isascii() else f"\\U{ord(c):08X}" for c in pattern) + '"'


@pytest.mark.parametrize("spelling", ["raw", "escaped"])
@pytest.mark.parametrize("invisible", _PASTED_INVISIBLES, ids=lambda c: f"U+{ord(c):04X}")
@pytest.mark.parametrize("target", ["global", "project", "private"])
def test_a_pattern_holding_an_invisible_exits_2_naming_position_and_code_point(tmp_path, monkeypatch, target,
                                                                               invisible, spelling):
    body = entry_body("x").replace('"x"', _yaml_quoted(f"gloam{invisible}wick", spelling))
    root = put_list(tmp_path, monkeypatch, target, body)
    error = refuses(tmp_path, root).error
    assert "entry #1" in error and "pasted" not in error and f"U+{ord(invisible):04X}" in error, error
    assert "gloam" not in error and "wick" not in error, error


def test_a_soft_hyphen_in_a_private_pattern_exits_2_at_the_cli_not_0(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(gr.ENV_PRIVATE_LIST, str(private_copy(tmp_path, entry_body("zorbl­axq"))))
    draft = write(tmp_path, "Written by zorblaxq.\n")
    assert run_cli("--file", draft, "--json") == gr.EXIT_CANNOT_EVALUATE
    payload = json.loads(capsys.readouterr().out)
    assert payload["clean"] is False and "U+00AD SOFT HYPHEN" in payload["error"]
    assert "zorbl" not in payload["error"].lower()


@pytest.mark.parametrize("escape,code", [("\\uDB40\\uDC41", "U+DB40"), ("\\uD800", "U+D800")])
def test_a_lone_surrogate_escape_in_a_pattern_exits_2(tmp_path, monkeypatch, escape, code):
    """JSON-style surrogate-pair escapes decode in YAML as two lone
    surrogates, which a UTF-8 draft never holds: the entry would be dead."""
    root = put_list(tmp_path, monkeypatch, "private", entry_body("x").replace('"x"', f'"gloam{escape}wick"'))
    error = refuses(tmp_path, root).error
    assert "entry #1" in error and "pasted" not in error and code in error and "gloam" not in error, error


@pytest.mark.parametrize("pattern", ["gloamwick", "gloam wick", "gloam wick", "café"])
def test_a_visible_pattern_still_loads_and_hits(tmp_path, pattern):
    private = private_copy(tmp_path, entry_body(pattern))
    lists = gr.load_lists(private_path=private)
    assert "pasted" in ids(gr.scan(f"see {pattern.replace(chr(0xa0), ' ')} here", lists))


@pytest.mark.parametrize("target", ["project", "private"])
def test_an_allowlist_span_holding_an_invisible_exits_2_naming_its_number(tmp_path, monkeypatch, target):
    if target == "project":
        body = ("version: 1\nentries: []\nallowlist:\n  - {span: Gloam Ledger, reason: r}\n"
                "  - {span: \"Gloam\\u200bWick\", reason: r}\n")
        number = "#2"
    else:
        body = (GREP1_PRIVATE.read_text(encoding="utf-8")
                + f"  - {{project: {PROJECT}, span: \"Gloam\\u00adWick\", reason: r}}\n")
        number = f"#{len(gr._read_yaml(GREP1_PRIVATE)['allowlist']) + 1}"
    root = put_list(tmp_path, monkeypatch, target, body)
    error = refuses(tmp_path, root).error
    assert f"allowlist span {number}" in error and "invisible code point U+" in error, error
    assert "Gloam" not in error and "Wick" not in error, error
