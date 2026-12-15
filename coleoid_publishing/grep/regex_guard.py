r"""The prohibition grep's ONE word boundary and its load-time regex guards.

One definition, shared by every list entry, so no caller can drift: an
earlier version let a second module keep its own copy of the boundary check,
and its patterns never passed :func:`hand_rolls_boundary`.

- ``{wl}`` / ``{wr}`` expand to :data:`WORD_LEFT` / :data:`WORD_RIGHT`, the
  boundary for which ``_`` IS a boundary (markdown ``_x_``, ``x_DB``).
- :func:`hand_rolls_boundary` refuses a pattern that writes its own boundary
  (``\b``, ``\w``, a lookaround or a negated class naming ``_``).
- :func:`regex_comment_syntax` refuses a comment group ``(?#...)`` and the
  ``x`` (verbose) flag, inline or scoped: a ``[`` inside a comment opens a
  phantom class in the lexical scanner and swallows a real negated class, so
  ``(?#[)(?:^|[^A-Za-z0-9_])x`` loaded clean. The check is a plain text search,
  not the lexical class model, so it cannot be desynced the same way; it
  over-refuses a literal ``(?#`` inside a class, which no list needs.
"""


from __future__ import annotations

import re

# The ONE word boundary. Underscore is deliberately NOT in the class.
WORD_LEFT = r"(?<![A-Za-z0-9])"
WORD_RIGHT = r"(?![A-Za-z0-9])"
PLACEHOLDERS = {"{wl}": WORD_LEFT, "{wr}": WORD_RIGHT}
# An unescaped \b \B \w \W.
FORBIDDEN_IN_REGEX = re.compile(r"(?<!\\)(?:\\\\)*\\[bBwW]")
# A lookaround's opening and its body up to the next ")" (lexical).
_LOOKAROUND = re.compile(r"\(\?<?([=!])([^)]*)")
# "_" spelled literally or as an escape (\x5f, _, \U0000005f, \N{LOW LINE}, \137).
_UNDERSCORE = re.compile(r"_|\\(?:x5[fF]|u005[fF]|U0000005[fF]|137|N\{(?i:low line)\})")
_CLASS_RANGE = re.compile(r"(?<!\\)([^\\\[])-([^\\\]])")
# An unescaped "(?#" (a comment group), or an unescaped flag group, global
# "(?x)" or scoped "(?x:" / "(?-x:", whose flags name x.
_COMMENT_GROUP = re.compile(r"(?<!\\)(?:\\\\)*\(\?#")
_VERBOSE_FLAG_GROUP = re.compile(r"(?<!\\)(?:\\\\)*\(\?[aiLmsux]*(?:-[imsx]*)?[:)]")


def expand(pattern: str) -> str:
    """``pattern`` with ``{wl}`` / ``{wr}`` replaced by the one boundary."""
    for placeholder, boundary in PLACEHOLDERS.items():
        pattern = pattern.replace(placeholder, boundary)
    return pattern


def _negated_class_bodies(pattern: str) -> list[str]:
    """The body of every ``[^...]`` class in ``pattern``, anywhere (lexical: an
    escape is skipped, a ``]`` first in the class or escaped is content)."""
    bodies, i, n = [], 0, len(pattern)
    while i < n:
        if pattern[i] == "\\":
            i += 2
            continue
        if pattern[i] != "[":
            i += 1
            continue
        negated = pattern.startswith("[^", i)
        j = i + (2 if negated else 1)
        start = j
        if j < n and pattern[j] == "]":
            j += 1
        while j < n and pattern[j] != "]":
            j += 2 if pattern[j] == "\\" else 1
        if negated:
            bodies.append(pattern[start:j])
        i = j + 1
    return bodies


def _names_underscore(body: str) -> bool:
    if _UNDERSCORE.search(body):
        return True
    return any(ord(lo) <= 0x5F <= ord(hi) for lo, hi in _CLASS_RANGE.findall(body))


def hand_rolls_boundary(pattern: str) -> bool:
    r"""True when ``pattern`` writes its own word boundary: ``\b``/``\B``/``\w``/``\W``,
    a negative lookaround naming ``_`` (``_`` treated as a word character), or a
    positive lookaround opening with a negated class naming ``_`` (the same
    rule spelled as "preceded by a non-word character"), or a negated class
    naming ``_`` anywhere, consuming or not."""
    if FORBIDDEN_IN_REGEX.search(pattern):
        return True
    if any(_names_underscore(body) for body in _negated_class_bodies(pattern)):
        return True
    for m in _LOOKAROUND.finditer(pattern):
        sign, body = m.groups()
        if sign == "!" and _names_underscore(body):
            return True
        if sign == "=" and body.startswith("[^") and _names_underscore(body):
            return True
    return False


def regex_comment_syntax(pattern: str, flags: int = 0) -> str | None:
    """What comment syntax ``pattern`` (compiled with ``flags``) uses, else
    None: a ``(?#...)`` group, or the ``x`` (verbose) flag inline, scoped or
    in ``flags``. Names the construct, never the pattern."""
    if _COMMENT_GROUP.search(pattern):
        return "a (?#...) comment group"
    if flags & re.VERBOSE or any("x" in m.group(0) for m in _VERBOSE_FLAG_GROUP.finditer(pattern)):
        return "the x (verbose) flag"
    return None


__all__ = [
    "FORBIDDEN_IN_REGEX", "PLACEHOLDERS", "WORD_LEFT", "WORD_RIGHT", "expand",
    "hand_rolls_boundary", "regex_comment_syntax",
]
