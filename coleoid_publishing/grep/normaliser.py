r"""The prohibition grep's draft normaliser.

A draft is scanned raw AND normalised. Normalising is two stages: every code
point a reader cannot see is dropped first, THEN ASCII ``%XX`` escapes are
decoded over that, so an invisible inside an escape (``%<ZWSP>2F``) cannot
stop it decoding. Decoding repeats until nothing changes, at most
:data:`MAX_DECODE_PASSES` times: a doubly encoded ``%252F`` (a URL carried
inside another URL's query) decodes to ``/`` like ``%2F`` does. Dropped:

- every format character (Unicode category Cf) and the other default-ignorable
  code points (:func:`is_invisible`);
- the C0 controls and DEL (``zorbl<NUL>axq``, and the ``%00`` / ``%7F``
  escapes that decode to one, must not scan clean against the literal
  ``zorblaxq``). Tab, line feed and carriage return are KEPT, so whitespace
  and line semantics are what they were (a phrase entry's whitespace run, a
  hit's line number). A ``%XX`` escape that decodes to a dropped control is
  dropped with it;
- the C1 controls U+0080-U+009F, NEL included, exactly like C0: raw, as a
  lone ``%80``-``%9F`` escape (the code point's Latin-1 byte) and as a
  ``%C2%80``-``%C2%9F`` pair (its UTF-8 bytes).

The whitespace-class controls (VT, FF and NEL: :data:`WHITESPACE_CONTROLS`)
are read BOTH ways. Dropping them alone glued the words either side together,
so ``Al<ZWSP>ex<NEL>said`` normalised to ``Alexsaid`` and a word entry for
the name missed it (the raw scan misses it too, for the invisible). A
renderer may show such a control as a line break or as nothing, so the grep
scans the dropped reading (``zorbl<NEL>axq`` still hits ``zorblaxq``) AND the
spaced one, ``normalise(text, spaced=True)``, where each of them, raw or as an
escape, is one space.

A slash look-alike (:data:`SLASH_LOOKALIKES`: division, fraction and
fullwidth slashes, the big and dotted solidus, the combining solidus overlays
and the other single-stroke code points a reader takes for ``/``) is read as
``/`` in the strip stage, both readings, so every rule that needs a slash
sees one (``Area<U+2215>Place`` must not evade a rule for ``Area/Place``).
One code point for one, so raw offsets are unchanged.

A slash a renderer writes for an escape (:func:`_slash_escape_at`) is read as
``/`` in the decode stage, each pass: a Markdown or JSON backslash escape
(``\/``, any run of backslashes before the slash) and an HTML character
reference to ``/`` or to a look-alike (``&#47;``, ``&#x2F;``, any letter case
and leading zeros, the ``;`` optional as a browser reads it; a named one,
:data:`SLASH_REFERENCE_NAMES`, in any case). The named set is derived from
the WHATWG entity table at import (``&dsol;`` and ``&caret;`` spell
look-alikes the strip stage already folds, and a hand-written ``sol|frasl``
let them through). The ``/`` maps back to the whole escape, so a hit still
reports the raw text.

Neither slash reading may narrow a rule: a rule that takes ``/`` as its
boundary (say, a number shape that must not be followed by ``/``) can stop
matching once a look-alike or an escape is read as ``/``, and the invisible
that made the normalised reading necessary defeats the raw scan. So both are
switches (``fold``, ``decode_slashes``) and the grep scans every on/off
combination of them (:data:`SLASH_READINGS`), refusing on the union of hits:
a reading can only add hits.

Two more switches make sure neither decode narrows a rule either
(:data:`READINGS`, every combination of all four; a decode only ADDS a
reading). ``decode_percent``: the ``%XX`` decode can be off, since a rule
that takes ``/`` as its boundary saw ``123<SHY>4567%2F1`` clean in every
reading that decoded it. ``decode_references``: a backslash written as a
reference (``&#92;``, ``&#x5C;``, a named one, :data:`OTHER_REFERENCE_NAMES`)
is read as a backslash, by the backslash escape too (``Area&bsol;/Place``),
and a reference to a code point the strip stage drops (``&#8203;``, ``&shy;``,
``&ZeroWidthSpace;``) is dropped, or a space for a whitespace control in the
spaced reading, as is a percent-encoded UTF-8 character the strip stage drops
(``%E2%80%8B``); a percent-encoded UTF-8 look-alike (``%E2%88%95``) is read
as ``/`` with ``decode_slashes``.

Inserting an invisible, in ANY encoding, must never turn a refused string
clean. ``123%C2%AD4567%2F1`` was clean while ``1234567%2F1`` is refused: the
only reading that dropped the percent-encoded invisible decoded ``%2F`` to
the ``/`` the rule stops at. So ``decode_percent`` has a third value,
:data:`HIDDEN`: only the percent spellings of a code point the strip stage
drops or of a look-alike are decoded (:func:`_hidden_escape_at`: its UTF-8
bytes, a lone control byte, each escape under up to two more levels of
``%25``), and every other ``%XX``, ``%2F`` included, stays as written. Its
readings are ADDED (:data:`READINGS`).

Then enumeration stops: QA kept finding one more COMPOSED spelling
(``%26%23173%3B``, a percent-encoded reference; ``&#37;C2&#37;AD``, a
reference-encoded percent escape) that no reading dropped. ``unwrap``
(:func:`unwrap_hidden`) unwraps every escape token through any composition of
percent levels and numeric and named character references, in either order
and any mix, up to :data:`MAX_DECODE_PASSES` layers
(:mod:`coleoid_publishing.grep.escape_unwrap`); a token that spells only
stripped code points is dropped and every other character stays exactly as
written. :func:`readings` scans every reading of :data:`READINGS` again over
that text when it drops a token, so the reading of the string without the
invisible is always among them. The lone Latin-1 byte of the soft hyphen
(``%AD``), the one stripped code point below U+0100 outside the controls, is
kept as written in the base readings, so it still ends a digit run there;
the reading that drops it and the unwrap are ADDED readings beside them.
:mod:`coleoid_publishing.grep.encoded_invisible` is the fail-closed backstop.
"""


from __future__ import annotations

import html.entities
import itertools
import re
import unicodedata
from collections.abc import Iterator

from coleoid_publishing.grep import escape_unwrap

# Invisible inside a rendered word: every format character (Unicode category
# Cf: zero-width, bidi marks/embeddings/isolates, invisible operators, soft
# hyphen, BOM, tags) by CATEGORY, so a code point no hand list named is still
# dropped; plus the default-ignorable code points that are not Cf (combining
# grapheme joiner, Hangul fillers, Khmer inherent vowels, Mongolian variation
# selectors, variation selectors, the reserved FFF0-FFF8 and E0000-E0FFF).
_IGNORABLE_RANGES = (
    (0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F),
    (0x2065, 0x2065), (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFFA0, 0xFFA0),
    (0xFFF0, 0xFFF8), (0xE0000, 0xE0FFF),
)
#: The C0 controls the normaliser keeps: tab, line feed, carriage return.
KEPT_CONTROLS = frozenset("\t\n\r")
#: Controls that are whitespace (Unicode White_Space) yet not kept: vertical
#: tab, form feed, NEL. Dropped in the plain reading, a space in the spaced one.
WHITESPACE_CONTROLS = frozenset("\x0b\x0c\x85")
#: Code points read as ``/``: the single-stroke slashes (Unicode names
#: with SLASH or SOLIDUS, not reverse, not doubled or tripled, not a slash
#: inside another shape, not a letter or a musical sign) plus the
#: single-stroke confusables of ``/`` whose names do not say so. NOT the same
#: concept as ``lookalike_escape.LOOKALIKES``: that set is what a
#: Unicode NORMALIZATION turns into ``& # % ; / \``, derived and refused outright;
#: this one is what a READER sees as a slash, read as ``/``. They share only
#: U+FF0F, and neither is derivable from the other.
SLASH_LOOKALIKES = frozenset(
    "\u0337\u0338"  # combining short / long solidus overlay
    "\u1735"  # Philippine single punctuation
    "\u2041"  # caret insertion point
    "\u2044"  # fraction slash
    "\u2215"  # division slash
    "\u2571"  # box drawings light diagonal upper right to lower left
    "\u27cb"  # mathematical rising diagonal
    "\u29f6\u29f8"  # solidus with overbar, big solidus
    "\u2e4a"  # dotted solidus
    "\u2f03"  # Kangxi radical slash
    "\u3033"  # vertical kana repeat mark upper half
    "\u31d3"  # CJK stroke sp
    "\uff0f"  # fullwidth solidus
    "\U0001d23a"  # Greek instrumental notation symbol-47
    "\U0001f67c"  # very heavy solidus
)
#: The named HTML references that spell a slash: every
#: name in the WHATWG table (:data:`html.entities.html5`) whose value is ``/``
#: or a look-alike, DERIVED here, never written down. A name is kept as the
#: table spells it, so ``;`` is required unless the table also lists the name
#: without it, as a browser reads it.
SLASH_REFERENCE_NAMES = frozenset(
    name for name, value in html.entities.html5.items() if value == "/" or value in SLASH_LOOKALIKES
)
#: How many times ``%XX`` decoding is applied at most: enough
#: for a doubly encoded ``%252F`` and one more level; deeper is declared residue.
MAX_DECODE_PASSES = 3
#: ``(fold, decode_slashes)`` for every reading the grep scans: the
#: reading with both on first, then the one with no escape decode, then
#: the one with no look-alike fold, then the one with neither.
SLASH_READINGS = ((True, True), (True, False), (False, True), (False, False))
#: The ``decode_percent`` value that decodes only the percent spellings of a
#: stripped code point or a look-alike.
HIDDEN = "hidden"
#: ``(fold, decode_slashes, decode_references, decode_percent)`` for every
#: reading the grep scans: every combination, the four slash
#: readings (no reference decode, percent decode on) first, then
#: every combination with ``decode_percent`` :data:`HIDDEN`.
READINGS = tuple(
    (*slash, references, percent)
    for percent, references in itertools.product((True, False, HIDDEN), (False, True))
    for slash in SLASH_READINGS
)


def is_invisible(ch: str) -> bool:
    if unicodedata.category(ch) == "Cf":
        return True
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _IGNORABLE_RANGES)


def is_dropped_control(ch: str) -> bool:
    """A C0 control (U+0000-U+001F), DEL or a C1 control (U+0080-U+009F),
    other than tab, LF and CR."""
    code = ord(ch)
    return (code < 0x20 or 0x7F <= code <= 0x9F) and ch not in KEPT_CONTROLS


def is_stripped(ch: str) -> bool:
    """Does the normaliser drop ``ch``?"""
    return is_invisible(ch) or is_dropped_control(ch)


def invisible_code_point(value: str) -> str | None:
    """``U+XXXX NAME`` of the first code point in ``value`` no normalised
    draft can hold, else None: one the draft normaliser strips
    (:func:`is_stripped`), or a lone surrogate (a ``\\uD8xx`` escape in YAML;
    a UTF-8 draft never decodes to one). Such a pattern or span can never
    match."""
    for ch in value:
        if is_stripped(ch) or unicodedata.category(ch) == "Cs":
            fallback = "CONTROL" if is_dropped_control(ch) else "UNNAMED" if is_invisible(ch) else "SURROGATE"
            return f"U+{ord(ch):04X} {unicodedata.name(ch, fallback)}"
    return None


#: The named HTML references read as a backslash or as a code point the strip
#: stage drops, derived from the WHATWG table like
#: :data:`SLASH_REFERENCE_NAMES`.
OTHER_REFERENCE_NAMES = frozenset(
    name for name, value in html.entities.html5.items() if value == "\\" or (len(value) == 1 and is_stripped(value))
)
_NAMED_VALUES = {
    name.rstrip(";").lower(): value
    for name, value in html.entities.html5.items()
    if name in SLASH_REFERENCE_NAMES | OTHER_REFERENCE_NAMES
}
# An HTML character reference: numeric, decimal or hex (digits taken
# greedily, as a browser does, ";" optional; the one numeric grammar,
# escape_unwrap.NUMERIC_BODY), or a named one from either
# derived set in any letter case, the longest name first.
_CHAR_REF = re.compile(
    "&(?:" + escape_unwrap.NUMERIC_BODY + r";?|(?i:("
    + "|".join(re.escape(n) for n in sorted(SLASH_REFERENCE_NAMES | OTHER_REFERENCE_NAMES, key=lambda n: (-len(n), n)))
    + ")))"
)


def _strip_invisibles(text: str, spaced: bool = False, fold: bool = True) -> tuple[str, list[int]]:
    """``text`` without stripped code points (with ``spaced``, a whitespace
    control becomes a space instead), with ``fold`` each slash look-alike
    read as ``/``, and each kept character's raw offset."""
    kept = [(i, " " if spaced and ch in WHITESPACE_CONTROLS else "/" if fold and ch in SLASH_LOOKALIKES else ch)
            for i, ch in enumerate(text)
            if " " <= ch <= "~" or not is_stripped(ch) or (spaced and ch in WHITESPACE_CONTROLS)]
    return "".join(ch for _, ch in kept), [i for i, _ in kept]


def _escape_at(text: str, i: int) -> int | None:
    """The byte a ``%XX`` escape at ``text[i]`` spells, else None (the one
    ``%XX`` grammar, :data:`escape_unwrap.ESCAPE`)."""
    m = escape_unwrap.ESCAPE.match(text, i)
    return int(m.group(1), 16) if m is not None else None


def _is_slash(code: int) -> bool:
    return code == 0x2F or (code <= 0x10FFFF and chr(code) in SLASH_LOOKALIKES)


def _reference_at(text: str, i: int) -> tuple[int, int] | None:
    """``(length, code point)`` of an HTML character reference at ``text[i]``
    (numeric, or a name from either derived set), else None."""
    m = _CHAR_REF.match(text, i) if text[i] == "&" else None
    if m is None:
        return None
    if m.group(3) is not None:
        return m.end() - i, ord(_NAMED_VALUES[m.group(3).rstrip(";").lower()])
    digits, base = (m.group(1), 16) if m.group(1) else (m.group(2), 10)
    digits = digits.lstrip("0") or "0"
    return (m.end() - i, int(digits, base)) if len(digits) <= 8 else None


def _backslash_at(text: str, i: int, references: bool) -> int | None:
    """The length of a backslash at ``text[i]``: ``\\``, or with
    ``references`` one written as a reference, else None."""
    if text[i] == "\\":
        return 1
    ref = _reference_at(text, i) if references else None
    return ref[0] if ref is not None and ref[1] == 0x5C else None


def _slash_escape_at(text: str, i: int, references: bool = False) -> int | None:
    """The length of a render-layer escape for a slash at ``text[i]``, else
    None: backslashes then ``/``, or a character reference to ``/`` or a
    look-alike. With ``references`` a backslash may be written as a
    reference and the slash after the run may be a reference too."""
    j, n = i, len(text)
    while j < n and (width := _backslash_at(text, j, references)) is not None:
        j += width
    if j > i:
        if j < n and text[j] == "/":
            return j + 1 - i
        ref = _reference_at(text, j) if references and j < n else None
        return j + ref[0] - i if ref is not None and _is_slash(ref[1]) else None
    ref = _reference_at(text, i)
    return ref[0] if ref is not None and _is_slash(ref[1]) else None


def _utf8_escape_at(text: str, i: int) -> tuple[int, str] | None:
    """``(length, character)`` of the ``%XX`` escapes at ``text[i]`` that are
    the UTF-8 bytes of one multi-byte character, else None (the shared UTF-8
    step, :func:`escape_unwrap.utf8_at`)."""
    data = escape_unwrap.escape_bytes(text, i)
    found = escape_unwrap.utf8_at(data, 0) if data and data[0] >= 0x80 else None
    return (3 * found[1], found[0]) if found is not None else None


# One ``%XX`` escape under up to MAX_DECODE_PASSES - 1 more levels of ``%25``
# (``%AD``, ``%25AD``, ``%2525AD``), and a high one ending just before a point.
_DEEP_ESCAPE = re.compile(r"%%((?:25){0,%d})(%s{2})" % (MAX_DECODE_PASSES - 1, escape_unwrap.HEX))
# A superset of where _hidden_escape_at can read: an escape of a control byte
# or of a UTF-8 lead byte at any of its depths.
_HIDDEN_ESCAPE_HINT = re.compile(
    r"%%(?:25){0,%d}(?:[0-1][0-9A-Fa-f]|7[Ff]|[89CcDdEeFf][0-9A-Fa-f])" % (MAX_DECODE_PASSES - 1))
# A lone Latin-1 escape of a stripped code point outside the C1 range (only
# the soft hyphen's), at any depth: the reading that drops it is an added one.
_LONE_LATIN1_HINT = re.compile(r"%%(?:25){0,%d}[Aa][Dd]" % (MAX_DECODE_PASSES - 1))
_HIGH_ESCAPE_BEFORE = re.compile(r"%%(?:25){0,%d}[89A-Fa-f][0-9A-Fa-f]\Z" % (MAX_DECODE_PASSES - 1))


def _hidden_escape_at(text: str, i: int, lone_latin1: bool = False) -> tuple[int, str] | None:
    """``(length, character)`` of a percent spelling at ``text[i]`` of a
    stripped code point or a look-alike, each byte one escape under up to
    two more levels of ``%25``: its UTF-8 bytes, a lone escape of a dropped
    control below ``%80`` (``%0B``) or a lone ``%80``-``%9F`` (a C1 control's
    Latin-1 byte, lone meaning not after another high escape); else None. A
    lone ``%AD`` stays as written here unless
    ``lone_latin1``: the reading that drops it, kept as an ADDED reading."""
    m = _DEEP_ESCAPE.match(text, i)
    if m is None:
        return None
    lead = int(m.group(2), 16)
    dropped = is_stripped if lone_latin1 else is_dropped_control
    lone = not _HIGH_ESCAPE_BEFORE.search(text[max(0, i - 7) : i])
    if lead < 0x80 or ((lead <= 0x9F or dropped(chr(lead))) and lone):
        return (m.end() - i, chr(lead)) if dropped(chr(lead)) else None
    if not 0xC2 <= lead <= 0xF4:
        return None
    data, j = [lead], m.end()
    for _ in range(1 if lead < 0xE0 else 2 if lead < 0xF0 else 3):
        m = _DEEP_ESCAPE.match(text, j)
        if m is None:
            return None
        data.append(int(m.group(2), 16))
        j = m.end()
    try:
        ch = bytes(data).decode("utf-8")
    except UnicodeDecodeError:
        return None
    return (j - i, ch) if is_stripped(ch) or ch in SLASH_LOOKALIKES else None


def _hidden_at(text: str, i: int, percent: bool) -> tuple[int, str] | None:
    """``(length, character)`` of an encoded backslash or stripped code point
    at ``text[i]``: a character reference to either, or (with
    ``percent``) the percent-encoded UTF-8 of a stripped code point or a
    look-alike; else None. The :data:`HIDDEN` reading's percent spellings are
    :func:`_hidden_escape_at`'s."""
    ref = _reference_at(text, i)
    if ref is not None and ref[1] <= 0x10FFFF and (ref[1] == 0x5C or is_stripped(chr(ref[1]))):
        return ref[0], chr(ref[1])
    utf8 = _utf8_escape_at(text, i) if percent else None
    if utf8 is not None and (is_stripped(utf8[1]) or utf8[1] in SLASH_LOOKALIKES):
        return utf8
    return None


def _decode_percent(
    text: str, spaced: bool = False, decode_slashes: bool = True, references: bool = True,
    percent: bool | str = True, lone_latin1: bool = False,
) -> tuple[str, list[int], list[int]]:
    """``text`` with ASCII ``%XX`` escapes (with ``percent`` True; with
    :data:`HIDDEN` only those :func:`_hidden_escape_at` reads) and (with ``decode_slashes``)
    render-layer slash escapes (:func:`_slash_escape_at`) decoded once (one decoding to a
    dropped control is dropped), and each output character's start and end
    offsets in ``text``. With ``references``, an encoded backslash or
    stripped code point is decoded too (:func:`_hidden_at`). A C1 control's escapes are dropped too: the pair
    ``%C2%80``-``%C2%9F`` (its UTF-8 bytes) and a lone ``%80``-``%9F`` (its
    Latin-1 byte; a lone ``%AD`` stays as written unless
    ``lone_latin1``, the dropping reading, an ADDED one), lone meaning it does not follow a kept ``%80``-``%FF``
    escape, so the continuation bytes of a percent-encoded multi-byte
    character (``%C3%85``, ``%E2%80%8B``) stay as written (declared residue; with
    ``references`` one that spells a stripped code point or a look-alike is
    decoded). With ``spaced``, an escape spelling a whitespace control (``%0B``,
    ``%0C``, a lone ``%85``, ``%C2%85``) decodes to one space instead."""
    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    i, n = 0, len(text)
    after_high = False  # the previous output was a kept %80-%FF escape
    while i < n:
        if text[i] not in "\\&%":  # no escape starts here: kept as written
            out.append(text[i])
            starts.append(i)
            ends.append(i + 1)
            i += 1
            after_high = False
            continue
        width = _slash_escape_at(text, i, references) if decode_slashes else None
        if width is not None:  # a renderer shows a slash here
            out.append("/")
            starts.append(i)
            ends.append(i + width)
            i += width
            after_high = False
            continue
        hidden = _hidden_at(text, i, percent is True) if references else None
        if hidden is None and percent == HIDDEN:
            hidden = _hidden_escape_at(text, i, lone_latin1)
        if hidden is not None:  # a backslash, a look-alike or a dropped code point, encoded
            width, ch = hidden
            if ch in SLASH_LOOKALIKES:
                ch = "/" if decode_slashes else ch
            elif is_stripped(ch):
                ch = " " if spaced and ch in WHITESPACE_CONTROLS else ""
            if ch:
                out.append(ch)
                starts.append(i)
                ends.append(i + width)
            i += width
            after_high = False
            continue
        code = _escape_at(text, i) if percent is True else None
        if code == 0xC2 and i + 3 < n:
            second = _escape_at(text, i + 3)
            if second is not None and 0x80 <= second <= 0x9F:
                if spaced and chr(second) in WHITESPACE_CONTROLS:
                    out.append(" ")
                    starts.append(i)
                    ends.append(i + 6)
                i += 6  # the UTF-8 spelling of a C1 control: dropped (or a space)
                after_high = False
                continue
        dropped = is_stripped if lone_latin1 else is_dropped_control
        if code is not None and (code < 0x80 or ((0x80 <= code <= 0x9F or dropped(chr(code))) and not after_high)):
            if spaced and chr(code) in WHITESPACE_CONTROLS:
                out.append(" ")
                starts.append(i)
                ends.append(i + 3)
            elif not dropped(chr(code)):
                out.append(chr(code))
                starts.append(i)
                ends.append(i + 3)
            i += 3
            after_high = False
            continue
        if code is not None:  # a kept high escape: its 3 characters stay as written
            out.extend(text[i : i + 3])
            starts.extend((i, i + 1, i + 2))
            ends.extend((i + 1, i + 2, i + 3))
            i += 3
            after_high = True
            continue
        out.append(text[i])
        starts.append(i)
        ends.append(i + 1)
        i += 1
        after_high = False
    return "".join(out), starts, ends


def normalise(
    text: str,
    *,
    spaced: bool = False,
    fold: bool = True,
    decode_slashes: bool = True,
    decode_references: bool = True,
    decode_percent: bool | str = True,
    unwrap: bool = False,
    lone_latin1: bool = False,
) -> tuple[str, list[int], list[int]]:
    """``text`` normalised in two stages (see the module docstring): strip,
    then decode until stable (at most :data:`MAX_DECODE_PASSES` passes).
    ``spaced`` is the second reading: whitespace controls become one space.
    ``fold`` reads a slash look-alike as ``/``; ``decode_slashes`` reads a
    render-layer slash escape as ``/``; ``decode_references`` reads an
    encoded backslash or stripped code point; ``decode_percent``
    decodes ``%XX``, or with :data:`HIDDEN` only the percent spellings
    of a stripped code point or a look-alike; ``unwrap`` first drops
    every escape token that some composition of escapes spells as only
    stripped code points (:func:`unwrap_hidden`). The grep scans
    every combination (:data:`READINGS`, each without and with ``unwrap``);
    ``lone_latin1`` reads a lone ``%AD`` as dropped, an added reading
    beside the one that keeps it.
    Returns, for each normalised character, the raw offsets it starts at and
    ends before (every pass's map composed), so a hit maps back to the raw
    span, stripped code points inside it included."""
    stripped = _strip_invisibles(text, spaced, fold)
    mapped = unwrap_hidden(stripped, spaced) if unwrap else None
    if mapped is None:
        mapped = stripped[0], list(stripped[1]), [r + 1 for r in stripped[1]]
    return _decode(mapped, spaced, decode_slashes, decode_references, decode_percent, lone_latin1)


def unwrap_hidden(
    stripped: tuple[str, list[int]], spaced: bool = False, spans: list[tuple[int, int, str]] | None = None,
) -> tuple[str, list[int], list[int]] | None:
    """A strip stage's output with every hidden escape TOKEN dropped and each kept character's raw start and end offsets; None when there
    is none. A token is a span that :func:`escape_unwrap.hidden_spans` unwraps,
    through any composition of percent levels and character references in
    either order and any mix, up to :data:`MAX_DECODE_PASSES` layers, to only
    stripped code points (with ``spaced``, one holding a whitespace control
    is one space). Every other character stays exactly as written. ``spans``
    are the tokens when already found (the fold does not move them)."""
    text, raw_of = stripped
    if spans is None and "%" not in text and "&" not in text:
        return None
    if spans is None:
        spans = escape_unwrap.hidden_spans(text, is_stripped, MAX_DECODE_PASSES)
    if not spans:
        return None
    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    i = 0
    for start, end, value in [*spans, (len(text), len(text), "")]:
        out.extend(text[i:start])
        starts.extend(raw_of[i:start])
        ends.extend(r + 1 for r in raw_of[i:start])
        if spaced and end > start and any(ch in WHITESPACE_CONTROLS for ch in value):
            out.append(" ")
            starts.append(raw_of[start])
            ends.append(raw_of[end - 1] + 1)
        i = end
    return "".join(out), starts, ends


def _decode(
    mapped: tuple[str, list[int], list[int]], spaced: bool, decode_slashes: bool, references: bool,
    percent: bool | str, lone_latin1: bool = False,
) -> tuple[str, list[int], list[int]]:
    """The decode stage of :func:`normalise` over a strip stage's output (the
    text, each character's raw start and end offsets)."""
    current, raw_start, raw_end = mapped
    for _ in range(MAX_DECODE_PASSES):
        decoded, starts, ends = _decode_percent(current, spaced, decode_slashes, references, percent, lone_latin1)
        if decoded == current:
            break
        raw_start = [raw_start[s] for s in starts]
        raw_end = [raw_end[e - 1] for e in ends]
        current = decoded
    return current, raw_start, raw_end


def readings(text: str, *, spaced: bool = False) -> Iterator[tuple[str, list[int], list[int]]]:
    """:func:`normalise` of ``text`` in every reading of :data:`READINGS`,
    each strip stage computed once, then every reading of
    :data:`READINGS` again over the text :func:`unwrap_hidden` leaves, when
    it drops a token (otherwise that text is the strip stage's and every one
    of those readings was yielded already). A reading whose switch has nothing to
    decode (no ``%`` for ``decode_percent`` off or :data:`HIDDEN`; no ``&``
    and no ``%`` for ``decode_references`` on, no ``&`` when ``%`` is not
    decoded in full) is the same text as one yielded already and is skipped.
    So is a :data:`HIDDEN` reading when the percent-off reading with the same
    other switches holds no escape :func:`_hidden_escape_at` could read: the
    two decodes are the same until the first such escape, which the
    percent-off decode then keeps as written. When a base holds a
    lone Latin-1 escape of a stripped code point outside the C1 range
    (:data:`_LONE_LATIN1_HINT`, the soft hyphen's ``%AD``), its readings that
    decode percent (in full or :data:`HIDDEN`) are yielded again with that byte
    read as dropped, BESIDE the reading that keeps it."""
    stripped = {}
    for fold in (True, False):
        stripped[fold] = _strip_invisibles(text, spaced, fold)
    bases = [{fold: (s[0], s[1], [r + 1 for r in s[1]]) for fold, s in stripped.items()}]
    spans = escape_unwrap.hidden_spans(stripped[True][0], is_stripped, MAX_DECODE_PASSES) if (
        "%" in text or "&" in text) else []
    unwrapped = {fold: unwrap_hidden(s, spaced, spans) for fold, s in stripped.items()} if spans else {}
    if unwrapped and None not in unwrapped.values():  # the fold moves no character: one search serves both
        bases.append(unwrapped)
    for base in bases:
        has_percent = "%" in base[True][0]
        has_ref = "&" in base[True][0]
        percent_off = {}
        for fold, slashes, references, percent in READINGS:
            if (percent is not True and not has_percent) or (
                    references and not has_ref and (percent is not True or not has_percent)):
                continue
            if percent == HIDDEN and not _HIDDEN_ESCAPE_HINT.search(percent_off[fold, slashes, references]):
                continue
            reading = _decode(base[fold], spaced, slashes, references, percent)
            if percent is False:
                percent_off[fold, slashes, references] = reading[0]
            yield reading
        if _LONE_LATIN1_HINT.search(base[True][0]):
            for fold, slashes, references, percent in READINGS:
                if percent is not False:
                    yield _decode(base[fold], spaced, slashes, references, percent, lone_latin1=True)


__all__ = [
    "HIDDEN", "KEPT_CONTROLS", "MAX_DECODE_PASSES", "OTHER_REFERENCE_NAMES", "READINGS", "SLASH_LOOKALIKES", "SLASH_READINGS",
    "SLASH_REFERENCE_NAMES",
    "WHITESPACE_CONTROLS", "invisible_code_point",
    "is_dropped_control", "is_invisible",
    "is_stripped", "normalise", "readings", "unwrap_hidden",
]
