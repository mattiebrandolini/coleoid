r"""The deterministic, fail-closed prohibition grep.

THREAT MODEL. This grep is the FIRST of two barriers. It guarantees to catch
ACCIDENTAL leakage by a cooperative drafter, and mistakes in editing the lists,
under exactly the normalisations named below (invisibles and controls removed,
then ASCII percent-escapes decoded, up to 3x, plus the readings in
:mod:`coleoid_publishing.grep.normaliser`). Deliberate obfuscation beyond those
(homoglyphs, glued compounds, encodings it does not name) is residue for a
second barrier (a model redactor, a human reviewer).

Every draft is scanned before any preview or publish against
  - a GENERIC base list (``<lists dir>/global.yaml``) plus, when a project is
    named, ``<lists dir>/projects/<project>.yaml``: shapes and plain-English
    vocabulary that identify no one;
  - a REQUIRED private file kept outside any repository (``--private-list`` or
    ``$COLEOID_PRIVATE_LIST``): every private literal, plus the allowlist
    spans that would themselves name one. No private literal is ever
    committed next to the code.

FAIL-CLOSED. :func:`evaluate` returns exit 0 only when every list (the
private file included) loaded, validated and compiled, the draft was read, and
no unsuppressed hit was found. Hits -> 1. Anything it could not evaluate -> 2
(a missing, unreadable, empty or malformed list or private file, unknown
project, bad entry, unreadable or empty draft). There is no code path that
turns an error into 0.

Matching semantics:
  literal  the pattern as an exact substring; a space in it matches any run
           of whitespace, so a hard-wrapped draft cannot split a phrase past it
  word     the same, bounded by a non-[A-Za-z0-9] character on both sides;
           an underscore IS a boundary (markdown ``_x_`` emphasis renders the
           bare word, and ``x_DB`` / ``db_x`` identifiers name it)
  name     a word whose parts (split on space, ``_`` or ``-``) may be joined
           by any run of space, ``_`` or ``-``, or by nothing, so a machine
           name written ``a-b`` also hits as ``A B``, ``a_b`` and ``ab``
  regex    a Python ``re`` pattern; ``{wl}`` / ``{wr}`` expand to that same
           boundary. A regex may not use ``\b``, ``\B``, ``\w`` or ``\W``, no
           negative lookaround in it may name ``_``, and no negated class
           anywhere in it may name ``_`` (load-time check, including the
           consuming ``(?:^|[^A-Za-z0-9_])x`` spelling), so the
           negated-boundary spellings cannot drift back to treating ``_`` as
           a word character. A positive whitelist boundary (``(?<=[\s(])x``)
           is not refused; it is declared residue
Every key is checked: an unknown top-level key or entry key refuses (exit 2),
and so does a key repeated in any one mapping, a merge key, an anchor or an
alias (``yaml_strict``), so no YAML construct can silently drop a section or
an entry's pattern. The global base and the private file must each carry at
least one entry of their own. A pattern or allowlist span holding a code point
the normaliser strips (below) refuses too, naming the entry's position and
the code point: it could never match a normalised draft. A YAML error names
only the file, the error class and line/column, never PyYAML's message, which
quotes the source line. A schema error names the file, the entry's position
(``entry #3``) and the kind of problem, never a key or value from the file.
The draft is scanned raw AND normalised (first every Unicode format
character, category Cf, plus the other default-ignorable code points
removed; THEN ASCII percent-escapes decoded until stable, at most three
passes, over that, so an invisible inside an escape cannot stop it
decoding); hits from either are reported against the raw text's lines and columns.
The normalised copy is read every way the slash readings allow (look-alike
fold, escape decode, reference decode and percent decode each on and off,
READINGS), then every one of those again over the text left once each escape
token that any composition of escapes spells as only invisibles is dropped,
and the draft is refused on the union, so no reading can narrow a rule. Every
state the encoded-invisible search decodes (eager and strict) is scanned too,
as it is and through every one of those readings.
An allowlist span suppresses a hit only when the hit's matched span equals or
sits inside an occurrence of the allowlisted span; it never disables a pattern.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from coleoid_publishing.grep import encoded_invisible
from coleoid_publishing.grep import lookalike_escape
from coleoid_publishing.grep import regex_guard
from coleoid_publishing.grep.normaliser import (  # noqa: F401 -- re-exported, the runner's public surface
    _IGNORABLE_RANGES,
    READINGS,
    SLASH_READINGS,
    invisible_code_point,
    is_invisible,
    is_stripped,
    normalise,
    readings,
)
from coleoid_publishing.grep.regex_guard import hand_rolls_boundary  # noqa: F401 -- re-exported
from coleoid_publishing.grep.yaml_strict import StrictYamlError, load_strict

GLOBAL_FILE = "global.yaml"
PROJECTS_SUBDIR = "projects"
# The lists directory (global.yaml + projects/): ``--lists-dir`` or this
# variable. There is no default: no list ships inside the package.
ENV_LISTS_DIR = "COLEOID_LISTS_DIR"
# The REQUIRED private file: every private literal lives here, outside any
# repository. Missing, unreadable, empty or malformed -> exit 2.
ENV_PRIVATE_LIST = "COLEOID_PRIVATE_LIST"

EXIT_CLEAN = 0
EXIT_HITS = 1
EXIT_CANNOT_EVALUATE = 2

CATEGORIES = (
    "identity",
    "paths",
    "infrastructure",
    "internal-name",
    "raw-records",
    "credentials",
    "students",
    "health",
    "relational",
)
#: Categories only a rule emits, never a list entry's: the three decode-search
#: rules and the look-alike escape character rule. A Hit carries one of
#: CATEGORIES or one of these; consumers count both by name.
RULE_CATEGORIES = (encoded_invisible.CATEGORY, encoded_invisible.LAYERED_CATEGORY,
                   encoded_invisible.MALFORMED_CATEGORY, lookalike_escape.CATEGORY)
#: The plain reason a rule-only entry prints beside its hit.
RULE_REASONS = {
    encoded_invisible.ENTRY_ID: encoded_invisible.REASON,
    encoded_invisible.LAYERED_ENTRY_ID: encoded_invisible.LAYERED_REASON,
    encoded_invisible.MALFORMED_ENTRY_ID: encoded_invisible.MALFORMED_REASON,
    lookalike_escape.ENTRY_ID: lookalike_escape.REASON,
}
KINDS = ("literal", "word", "name", "regex")
ENTRY_FIELDS = ("id", "category", "kind", "case_sensitive", "pattern", "note")
GLOBAL_KEYS = ("version", "entries")
PROJECT_KEYS = ("version", "entries", "allowlist")
PRIVATE_KEYS = ("version", "entries", "allowlist")
PRIVATE_ALLOW_KEYS = frozenset({"project", "span", "reason"})

_PROJECT_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# The ONE word boundary and its regex guards live in regex_guard.
_WORD_LEFT = regex_guard.WORD_LEFT
_WORD_RIGHT = regex_guard.WORD_RIGHT
# What may join (or not join) the parts of a `name` entry.
_NAME_SEPARATOR = r"[\s_-]*"

class ListError(Exception):
    """A prohibition list could not be loaded or validated (exit 2)."""


@dataclass(frozen=True)
class Entry:
    id: str
    category: str
    kind: str
    case_sensitive: bool
    pattern: str
    note: str
    source: str
    regex: re.Pattern = field(compare=False, repr=False)


@dataclass(frozen=True)
class AllowSpan:
    span: str
    reason: str
    source: str


@dataclass(frozen=True)
class LoadedLists:
    entries: tuple[Entry, ...]
    allowlist: tuple[AllowSpan, ...]
    files: tuple[dict[str, Any], ...]  # [{path, version}]


@dataclass(frozen=True)
class Hit:
    line: int
    col: int
    category: str
    entry_id: str
    matched: str
    start: int
    end: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "col": self.col,
            "category": self.category,
            "entry_id": self.entry_id,
            "matched": self.matched,
        }


def _literal_regex(pattern: str) -> str:
    """Escape ``pattern``; each run of whitespace in it matches ``\\s+``."""
    return r"\s+".join(re.escape(part) for part in pattern.split())


def _name_regex(pattern: str) -> str:
    """The parts of ``pattern`` (split on space, ``_``, ``-``) joined by
    :data:`_NAME_SEPARATOR`, so any of those, or none, may join them."""
    return _NAME_SEPARATOR.join(re.escape(part) for part in re.split(r"[\s_-]+", pattern.strip()) if part)


def compile_entry(kind: str, pattern: str, case_sensitive: bool) -> re.Pattern:
    if kind == "literal":
        source = _literal_regex(pattern)
    elif kind == "word":
        source = _WORD_LEFT + _literal_regex(pattern) + _WORD_RIGHT
    elif kind == "name":
        source = _WORD_LEFT + _name_regex(pattern) + _WORD_RIGHT
    else:
        if hand_rolls_boundary(pattern):
            raise ListError(
                "regex hand-rolls a word boundary (\\b, \\w, a lookaround or a negated class listing '_'); "
                "use {wl} / {wr} so '_' stays a boundary"
            )
        comment = regex_guard.regex_comment_syntax(pattern)
        if comment:
            raise ListError(
                f"regex uses {comment}, which the boundary guard cannot read past; "
                "write the pattern without regex comments"
            )
        source = regex_guard.expand(pattern)
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        compiled = re.compile(source, flags)
    except re.error as e:
        # Never str(e): re.error's message can quote a group name, i.e. a
        # pattern fragment. The position is in the pattern as
        # written ({wl}/{wr} expanded), never its text.
        where = f" at position {e.pos}" if isinstance(e.pos, int) else ""
        raise ListError(f"pattern does not compile{where}") from None
    if compiled.search("") is not None:
        raise ListError("pattern can match the empty string")
    return compiled


def _yaml_error_where(e: yaml.YAMLError) -> str:
    """The error class and, when PyYAML marked one, its line and column:
    never the problem text or the snippet, which quote the source."""
    mark = getattr(e, "problem_mark", None) or getattr(e, "context_mark", None)
    if mark is not None:
        return f"{type(e).__name__} at line {mark.line + 1} column {mark.column + 1}"
    position = getattr(e, "position", None)  # a ReaderError marks only an offset
    if isinstance(position, int):
        return f"{type(e).__name__} at character {position + 1}"
    return type(e).__name__


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ListError(f"list file missing: {path}") from None
    except UnicodeDecodeError as e:
        # Never str(e): it quotes the offending byte.
        raise ListError(f"list file unreadable: {path}: not UTF-8 at byte {e.start}") from None
    except OSError as e:
        raise ListError(f"list file unreadable: {path}: {e}") from None
    try:
        data = load_strict(raw)
    except StrictYamlError as e:
        raise ListError(f"list file has a {e}: {path}") from None
    except yaml.YAMLError as e:
        # Never str(e): PyYAML's message quotes the offending source line,
        # which in the private file is a private literal.
        raise ListError(f"list file is not valid YAML: {path}: {_yaml_error_where(e)}") from None
    except Exception as e:  # noqa: BLE001 -- a constructor's own error (a bad date, deep nesting)
        # names the file and the class, never its message.
        raise ListError(f"list file could not be loaded: {path}: {type(e).__name__}") from None
    if not isinstance(data, dict):
        raise ListError(f"list file is not a mapping: {path}")
    if any(not isinstance(k, str) for k in data):
        raise ListError(f"list file has a non-string top-level key: {path}")
    version = data.get("version")
    if isinstance(version, bool) or not isinstance(version, (int, str)) or str(version).strip() == "":
        raise ListError(f"list file has no valid version field: {path}")
    return data


def _parse_entry(raw: Any, source: str, number: int) -> Entry:
    # A schema error names the entry by its position (#number) and the KIND of
    # problem, never a key or value from the file: in the private file either
    # one may be a private literal typed into the wrong place.
    where = f"{source}: entry #{number}"
    if not isinstance(raw, dict):
        raise ListError(f"{where} is not a mapping (a {type(raw).__name__})")
    unknown = [k for k in raw if k not in ENTRY_FIELDS]
    if unknown:
        raise ListError(f"{where} has {len(unknown)} unknown key(s) (allowed: {', '.join(ENTRY_FIELDS)})")
    missing = [f for f in ENTRY_FIELDS if f not in raw]
    if missing:
        raise ListError(f"{where} missing field(s): {', '.join(missing)}")
    entry_id, category, kind = raw["id"], raw["category"], raw["kind"]
    pattern, case_sensitive, note = raw["pattern"], raw["case_sensitive"], raw["note"]
    if not isinstance(entry_id, str) or not entry_id.strip():
        raise ListError(f"{where}: id must be a non-empty string")
    if category not in CATEGORIES:
        raise ListError(f"{where}: unknown category (allowed: {', '.join(CATEGORIES)})")
    if kind not in KINDS:
        raise ListError(f"{where}: unknown kind (allowed: {', '.join(KINDS)})")
    if not isinstance(case_sensitive, bool):
        raise ListError(f"{where}: case_sensitive must be true or false")
    if not isinstance(pattern, str) or not pattern.strip():
        raise ListError(f"{where}: pattern must be a non-empty string")
    if not isinstance(note, str):
        raise ListError(f"{where}: note must be a string")
    invisible = invisible_code_point(pattern)
    if invisible:
        raise ListError(
            f"{where}: pattern contains invisible code point {invisible}, "
            "which no normalised draft holds (the normaliser strips it), so the entry could never match; "
            "retype the pattern"
        )
    try:
        regex = compile_entry(kind, pattern, case_sensitive)
    except ListError as e:
        raise ListError(f"{where}: {e}") from None
    return Entry(entry_id, category, kind, case_sensitive, pattern, note, source, regex)


def _parse_entries(data: dict[str, Any], source: str) -> list[Entry]:
    raw_entries = data.get("entries")
    if raw_entries is None:
        raw_entries = []
    if not isinstance(raw_entries, list):
        raise ListError(f"{source}: entries must be a list")
    return [_parse_entry(raw, source, number) for number, raw in enumerate(raw_entries, 1)]


def _parse_allowlist(data: dict[str, Any], source: str) -> list[AllowSpan]:
    raw_allow = data.get("allowlist")
    if raw_allow is None:
        return []
    if not isinstance(raw_allow, list):
        raise ListError(f"{source}: allowlist must be a list")
    spans = []
    for raw in raw_allow:
        if not isinstance(raw, dict) or set(raw) != {"span", "reason"}:
            raise ListError(f"{source}: allowlist entry must have exactly span and reason")
        spans.append(_parse_span(raw["span"], raw["reason"], source, len(spans) + 1))
    return spans


def _parse_span(span: Any, reason: Any, source: str, number: int) -> AllowSpan:
    if not isinstance(span, str) or not span.strip():
        raise ListError(f"{source}: allowlist span must be a non-empty string")
    if not isinstance(reason, str) or not reason.strip():
        raise ListError(f"{source}: allowlist span #{number} needs a reason")
    invisible = invisible_code_point(span)
    if invisible:
        raise ListError(
            f"{source}: allowlist span #{number} contains invisible code point {invisible}, "
            "which no normalised draft holds; retype the span"
        )
    return AllowSpan(span, reason, source)


def _check_top_level_keys(data: dict[str, Any], allowed: tuple[str, ...], path: Path) -> None:
    # Counted, never named: a stray key in the private file may be a private literal.
    unknown = [k for k in data if k not in allowed]
    if unknown:
        raise ListError(f"{path}: {len(unknown)} unknown top-level key(s) (allowed: {', '.join(allowed)})")


def private_list_path(explicit: Path | str | None = None) -> Path:
    """The private file: ``explicit``, else ``$COLEOID_PRIVATE_LIST``
    (resolved at call time, never at import). Neither -> :class:`ListError`:
    the private file is required and has no default location."""
    if explicit is not None:
        return Path(explicit).expanduser()
    env = os.environ.get(ENV_PRIVATE_LIST, "").strip()
    if not env:
        raise ListError(f"no private list: pass --private-list or set ${ENV_PRIVATE_LIST}")
    return Path(env).expanduser()


def lists_dir_path(explicit: Path | str | None = None) -> Path:
    """The lists directory: ``explicit``, else ``$COLEOID_LISTS_DIR``.
    Neither -> :class:`ListError`."""
    if explicit is not None:
        return Path(explicit).expanduser()
    env = os.environ.get(ENV_LISTS_DIR, "").strip()
    if not env:
        raise ListError(f"no lists directory: pass --lists-dir or set ${ENV_LISTS_DIR}")
    return Path(env).expanduser()


def _parse_private_allowlist(data: dict[str, Any], source: str, project: str | None) -> list[AllowSpan]:
    """The private file's allowlist: each span names the ``project`` it
    serves and applies only when that project is loaded, so the base stays
    allowlist-free for every other project."""
    raw_allow = data.get("allowlist")
    if raw_allow is None:
        return []
    if not isinstance(raw_allow, list):
        raise ListError(f"{source}: allowlist must be a list")
    spans = []
    for number, raw in enumerate(raw_allow, 1):
        if not isinstance(raw, dict) or set(raw) != PRIVATE_ALLOW_KEYS:
            raise ListError(f"{source}: private allowlist entry must have exactly project, span and reason")
        slug = raw["project"]
        if not isinstance(slug, str) or not _PROJECT_SLUG_RE.match(slug):
            raise ListError(f"{source}: private allowlist entry has an invalid project slug")
        span = _parse_span(raw["span"], raw["reason"], source, number)
        if slug == project:
            spans.append(span)
    return spans


def _load_private(path: Path, project: str | None) -> tuple[list[Entry], list[AllowSpan], dict[str, Any]]:
    """Load the REQUIRED private file. Its errors never echo an entry's
    pattern (the error text may be shown or logged)."""
    data = _read_yaml(path)
    _check_top_level_keys(data, PRIVATE_KEYS, path)
    entries = _parse_entries(data, str(path))
    if not entries:
        raise ListError(f"{path}: the private file has no entries")
    allowlist = _parse_private_allowlist(data, str(path), project)
    return entries, allowlist, {"path": str(path), "version": data["version"]}


def _load_project(root: Path, project: str) -> tuple[list[Entry], list[AllowSpan], dict[str, Any]]:
    if not _PROJECT_SLUG_RE.match(project):
        raise ListError(f"invalid project slug: {project!r}")
    project_path = root / PROJECTS_SUBDIR / f"{project}.yaml"
    if not project_path.is_file():
        raise ListError(f"unknown project {project!r}: no list file at {project_path}")
    project_data = _read_yaml(project_path)
    _check_top_level_keys(project_data, PROJECT_KEYS, project_path)
    entries = _parse_entries(project_data, str(project_path))
    allowlist = _parse_allowlist(project_data, str(project_path))
    return entries, allowlist, {"path": str(project_path), "version": project_data["version"]}


def load_lists(
    project: str | None = None,
    lists_dir: Path | str | None = None,
    private_path: Path | str | None = None,
) -> LoadedLists:
    """Load the global base, the REQUIRED private file and, when ``project``
    is given, that project's file.

    Raises :class:`ListError` on any doubt: a missing or unparseable file
    (the private file included), an unknown project, a bad entry, a duplicate
    id or YAML key, a merge key, anchor or alias, an allowlist in the global
    base (it would weaken every project), or a global base or private file
    with no entries (whatever a project file adds)."""
    root = lists_dir_path(lists_dir)
    global_path = root / GLOBAL_FILE
    global_data = _read_yaml(global_path)
    if "allowlist" in global_data:
        raise ListError(f"{global_path}: the global base may not carry an allowlist")
    _check_top_level_keys(global_data, GLOBAL_KEYS, global_path)
    entries = _parse_entries(global_data, str(global_path))
    if not entries:
        raise ListError(f"{global_path}: the global base has no entries")
    files = [{"path": str(global_path), "version": global_data["version"]}]
    private_entries, allowlist, private_file = _load_private(private_list_path(private_path), project)
    entries += private_entries
    files.append(private_file)
    if project is not None:
        project_entries, project_allow, project_file = _load_project(root, project)
        entries += project_entries
        allowlist += project_allow
        files.append(project_file)
    seen: dict[str, Entry] = {}
    for entry in entries:
        if entry.id in seen:  # the files, never the id: it is a value from the (maybe private) file
            raise ListError(f"duplicate entry id: an entry in {entry.source} repeats an id from {seen[entry.id].source}")
        seen[entry.id] = entry
    return LoadedLists(tuple(entries), tuple(allowlist), tuple(files))


def _allowed_intervals(text: str, allowlist: tuple[AllowSpan, ...]) -> list[tuple[int, int]]:
    intervals = []
    for allow in allowlist:
        start = text.find(allow.span)
        while start != -1:
            intervals.append((start, start + len(allow.span)))
            start = text.find(allow.span, start + 1)
    return intervals


def _locate(starts: list[int], offset: int) -> tuple[int, int]:
    lo, hi = 0, len(starts) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if starts[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1, offset - starts[lo] + 1


def _line_starts(text: str) -> list[int]:
    """The offset each line of ``text`` starts at (line 1 at offset 0)."""
    return [0, *(m.end() for m in re.finditer("\n", text))]


def _scan_one(text: str, lists: LoadedLists) -> list[tuple[str, str, int, int]]:
    """``(entry_id, category, start, end)`` for every unsuppressed hit in ``text``."""
    allowed = _allowed_intervals(text, lists.allowlist)
    found = []
    for entry in lists.entries:
        for m in entry.regex.finditer(text):
            found.append((entry.id, entry.category, *m.span()))
    kept = [f for f in found if not any(a <= f[2] and f[3] <= b for a, b in allowed)]
    # a look-alike of & # % ; / \: no allowlist, and in every state scanned,
    # raw, normalised or decoded
    look = [(lookalike_escape.ENTRY_ID, lookalike_escape.CATEGORY, s, e) for s, e in lookalike_escape.spans(text)]
    return kept + look


def scan(text: str, lists: LoadedLists) -> list[Hit]:
    """Every unsuppressed hit of every entry in ``lists`` over ``text`` and
    over its normalised copy (:func:`normalise`, both readings of the
    whitespace controls, each in every reading of :data:`READINGS`), mapped back to raw
    offsets. A reading only adds hits; one identical to a reading already
    scanned is skipped.

    Pure: no I/O. Hits are ordered by position, then entry id. ``line`` and
    ``col`` are 1-based and name where the match starts in the raw text."""
    spans = {(eid, s, e): cat for eid, cat, s, e in _scan_one(text, lists)}
    seen = {text}
    for spaced in (False, True):  # whitespace controls dropped, then as a space
        for norm, raw_start, raw_end in readings(text, spaced=spaced):  # the union of READINGS
            if norm in seen:
                continue
            seen.add(norm)
            for eid, cat, s, e in _scan_one(norm, lists):
                spans.setdefault((eid, raw_start[s], raw_end[e - 1]), cat)
    for state, state_start, state_end in encoded_invisible.decoded_readings(text, is_stripped):  # strict too
        # each decoded state as it is, then through every normal reading of it, so a
        # strict path to a look-alike slash is read like the plain text: only adds readings
        whole = (state, range(len(state)), range(1, len(state) + 1))
        for norm, starts, ends in (whole, *(r for spaced in (False, True) for r in readings(state, spaced=spaced))):
            if norm in seen:
                continue
            seen.add(norm)
            for eid, cat, s, e in _scan_one(norm, lists):
                spans.setdefault((eid, state_start[starts[s]], state_end[ends[e - 1] - 1]), cat)
    for s, e in encoded_invisible.encoded_spans(text, is_stripped):  # the backstop: no allowlist
        spans.setdefault((encoded_invisible.ENTRY_ID, s, e), encoded_invisible.CATEGORY)
    for s, e in encoded_invisible.layered_spans(text, is_stripped):  # nested escapes: no allowlist
        spans.setdefault((encoded_invisible.LAYERED_ENTRY_ID, s, e), encoded_invisible.LAYERED_CATEGORY)
    for s, e in encoded_invisible.malformed_spans(text, is_stripped):  # no ';' or no code point
        spans.setdefault((encoded_invisible.MALFORMED_ENTRY_ID, s, e), encoded_invisible.MALFORMED_CATEGORY)
    starts = _line_starts(text)
    hits = []
    for (eid, s, e), cat in spans.items():
        line, col = _locate(starts, s)
        hits.append(Hit(line, col, cat, eid, text[s:e], s, e))
    hits.sort(key=lambda h: (h.start, h.end, h.entry_id))
    return hits


@dataclass
class Result:
    exit_code: int
    hits: list[Hit]
    lists: list[dict[str, Any]]
    error: str | None = None

    @property
    def clean(self) -> bool:
        return self.exit_code == EXIT_CLEAN

    def as_dict(self) -> dict[str, Any]:
        return {
            "clean": self.clean,
            "exit_code": self.exit_code,
            "error": self.error,
            "hits": [h.as_dict() for h in self.hits],
            "lists": list(self.lists),
        }


def _read_draft(path: Path | str) -> str:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise ListError(f"draft unreadable: {path}: {e}") from None
    if not text.strip():
        raise ListError(f"draft is empty: {path}")
    return text


def evaluate(path: Path | str, project: str | None = None, lists_dir: Path | str | None = None,
             private_path: Path | str | None = None) -> Result:
    """Load lists, read the draft, scan. Never raises for an expected failure;
    any failure is ``exit_code == 2`` and ``clean is False``."""
    files: list[dict[str, Any]] = []
    try:
        lists = load_lists(project, lists_dir, private_path)
        files = list(lists.files)
        text = _read_draft(path)
        hits = scan(text, lists)
    except ListError as e:
        return Result(EXIT_CANNOT_EVALUATE, [], files, str(e))
    except Exception as e:  # noqa: BLE001 -- fail closed on the unforeseen too
        return Result(EXIT_CANNOT_EVALUATE, [], files, f"unexpected error: {type(e).__name__}: {e}")
    return Result(EXIT_HITS if hits else EXIT_CLEAN, hits, files)


def render_text(result: Result, path: Path | str) -> str:
    if result.exit_code == EXIT_CANNOT_EVALUATE:
        return f"REFUSED (could not evaluate): {path}: {result.error}"
    versions = ", ".join(f"{Path(f['path']).name} v{f['version']}" for f in result.lists)
    if result.clean:
        return f"CLEAN: {path} ({versions})"
    lines = [f"REFUSED: {path}: {len(result.hits)} prohibited span(s) ({versions})"]
    for h in result.hits:
        reason = f"  ({RULE_REASONS[h.entry_id]})" if h.entry_id in RULE_REASONS else ""
        lines.append(f"  line {h.line} col {h.col}  [{h.category}]  {h.entry_id}  {h.matched!r}{reason}")
    return "\n".join(lines)
