r"""The encoded-invisible backstop, the layered-encoding rule and the
malformed-numeric-reference rule.

Four QA rounds in a row found one more composition of escapes that spelled an
invisible the readings missed (the last: a partial PERCENT layer over a
numeric reference, ``&#x2%300B;``, which one URL decode turns into
``&#x200B;``). The readings stay; this rule does not try to read the draft
the way they do. It asks one question, fail-closed: does ANY decoding of the
draft spell a stripped code point that was not there as written? If so the
draft is refused, whatever the lists say.

:func:`encoded_spans` explores EVERY sequence of up to :data:`MAX_PASSES`
whole-layer decodes, each a full percent decode (``%XX`` runs as UTF-8, any
other high byte as its Latin-1 code point, so a lone ``%AD`` is the soft
hyphen) or a full character-reference decode (numeric, and every WHATWG name
in any case, as :mod:`coleoid_publishing.grep.escape_unwrap` reads one),
deduplicating states, then two alternating chains to :data:`MAX_PASSES`
passes each. A stripped code point any step spells is recorded. Code points
the strip stage drops are removed as written before the first decode (they
cannot stop an escape decoding, the normaliser's rule) and never count; every
stripped code point a decode produces does, and is reported at the raw span
of the escape it came from.

An earlier version assumed an eager reading (``&#x2`` before ``%30`` is
decoded) can only yield a control. That was false: a semicolon-less
reference read early can yield a VISIBLE character (``&#x20``, ``&#82``,
``&#38``) and consume the reference, and strictly alternating chains then
never reach the invisible. Exploring every order closes that, and
:func:`layered_spans` refuses any NESTED escape outright, invisible or not:
an escape whose decode produces (part of) another one, found on every state
of the same search. That test is syntactic: a numeric reference a decode
assembles counts by its shape (``&#`` then hex or decimal digits, any length
or value, ``;`` optional), so ``&#x&#x38;d4567`` is nested though
``&#x8d4567`` is out of range and no reading decodes it; a named one is any
name in the table.

The search reads the way EAGER decoders do: a semicolon-less reference is
read at once. A semicolon-STRICT decoder (PHP ``html_entity_decode``,
CommonMark, XML readers) skips ``&#82`` in ``&#82&#48;3;``, decodes ``&#48;``
alone and assembles ``&#8203;``, a state the eager search never visits. So
:func:`malformed_spans` refuses, fail-closed, any numeric reference not
terminated by ``;`` and any terminated one whose value is zero, a surrogate
or above U+10FFFF, as written (stripped code points kept) and in every state
of the same search, so one a decode assembles counts too; strict and eager
decoders then read every numeric reference left alike.

Named references still differed: a strict decoder skips the semicolon-less
legacy ``&amp`` in ``&amp&#59;shy;``, decodes ``&#59;`` and assembles
``&amp;shy;``, then ``&shy;``, then U+00AD; ``&amp&#59;sol;`` turns a
slash-separated identifier bare. So the search's decodes are THREE: percent,
EAGER reference, and STRICT reference (:func:`_strict_reference_pass`: only a
``;``-terminated reference, read whole), every sequence to the same bound,
and every state is checked by the three rules and, through
:func:`decoded_readings`, scanned by the grep's own entries on its line
(:data:`CONTEXT` characters each side), as it is and through every normal
reading of it, so a strict path spelling a bare identifier, or a look-alike
slash, is refused like the plain text. And, fail closed, an escape that
decodes to ``;`` (``&#59;``, ``&#x3B;``, ``&semi;``, ``%3B``, or any ``;`` a
decode produced, so nested forms count) directly after a reference-shaped
prefix (``&`` and a name, ``&#`` and digits, ``&#x`` and hex) is a layered
encoding, as written and in every state, when the token it completes is a
REAL reference (numeric, or a name the WHATWG table lists, in any case);
``a&b%3Bc`` completes none. A bare semicolon-less reference (``&region=``,
``&not``, ``Salt &amp Pepper``) and a ``;`` as written after one (``&amp;``)
stay clean.

The search runs one whitespace segment at a time (no escape holds an ASCII
space, tab or line break, and no decode removes one), so its cost is per
segment and the union over segments is exact.

Accepted over-refusal: a post that quotes an encoded invisible on purpose
(``&shy;``, ``%E2%80%8B``, ``&zwj;``), or any nested escape (``100%25``,
``&#37;``, ``&amp;lt;``), must reword. ``&nbsp;`` (U+00A0) and ``%20`` are
visible whitespace, not stripped, so they stay clean. A numeric reference
written without its ``;`` (``&#169``) must add it.

Pure: no I/O. The caller passes the strip stage's own ``is_stripped``.
"""


from __future__ import annotations

import bisect
import functools
import re
from collections.abc import Callable

from coleoid_publishing.grep import escape_unwrap

ENTRY_ID = "encoded-invisible"
CATEGORY = "encoded-invisible"
REASON = "an encoded invisible character; reword the draft"
LAYERED_ENTRY_ID = "layered-encoding"
LAYERED_CATEGORY = "layered-encoding"
LAYERED_REASON = "layered encoding; write the character plainly"
MALFORMED_ENTRY_ID = "malformed-numeric-reference"
MALFORMED_CATEGORY = "malformed-numeric-reference"
MALFORMED_REASON = "a malformed numeric reference; write the character plainly"
#: The search bound: every sequence of up to eight whole-layer decodes (each
#: a full percent decode or a full reference decode, in any order), and the
#: two alternating chains to eight passes (sixteen decodes) each.
MAX_PASSES = 8
#: The characters of the line kept as written on each side of a decoded
#: segment when the grep's own rules scan it: a list entry is a
#: short token, and a bound keeps a long line from costing its length per state.
CONTEXT = 256
#: No escape holds one and no decode removes one: the search's segment ends.
_SEPARATORS = frozenset(" \t\n\r")

_ESCAPE = escape_unwrap.ESCAPE  # the one %XX grammar
#: A numeric reference by its SHAPE, any length or value: the
#: nested test is syntactic, so ``&#x8d4567`` or ``&#xd800;`` that a decode
#: assembles is an escape even though no reading decodes it. Its parts are hex digits, decimal digits and the terminating ``;`` if written:
#: the one numeric grammar, :data:`escape_unwrap.NUMERIC`.
_NUMERIC_SHAPE = _NUMERIC_PARTS = escape_unwrap.NUMERIC
_REFERENCE_BODY = f"(?:{escape_unwrap.NUMERIC_BODY}|{escape_unwrap.NAME_BODY})"
#: A reference only a semicolon-strict decoder reads: ``;``-terminated.
_STRICT_SHAPE = re.compile(f"&{_REFERENCE_BODY};")
#: A reference-shaped prefix and what completes it for a strict decoder:
#: an escape of ``;`` (any case, leading zeros, ``;`` optional), or a ``;``.
#: The name is group ``name`` (only a REAL one counts).
_COMPLETED = re.compile(f"&(?:{escape_unwrap.NUMERIC_BODY}|(?P<name>{escape_unwrap.NAME_BODY}))"
                        r"(?P<end>&#(?:[xX]0*3[bB](?![0-9A-Fa-f])|0*59(?![0-9]));?|&(?i:semi);|%3[bB]|;)")

# A character with the raw span it came from, and whether a decode produced it.
_Char = tuple[str, int, int, str]  # kind: "" as written, "P" or "R" decoded


def _percent_pass(chars: list[_Char]) -> tuple[list[_Char], bool]:
    """Every ``%XX`` run decoded once: a valid UTF-8 sequence as its
    character, any other byte as its Latin-1 code point.

    The OTHER percent decoder, ``escape_unwrap.decode_layer``, differs on
    purpose: it leaves a byte that is not valid UTF-8 as written
    (unless, in its last step, it is a lone Latin-1 byte of a hidden code
    point), because it feeds the unwrap reading, which must keep every
    character it does not drop exactly as written. This pass is a whole-layer
    decode for the fail-closed search, so it reads every byte the way a
    Latin-1-fallback URL decoder would. Both share the byte reader and the
    UTF-8 step (:func:`escape_unwrap.escape_bytes`, :func:`escape_unwrap.utf8_at`)."""
    text = "".join(c[0] for c in chars)
    out: list[_Char] = []
    i, n, changed = 0, len(chars), False
    while i < n:
        data = escape_unwrap.escape_bytes(text, i)
        if not data:
            out.append(chars[i])
            i += 1
            continue
        k = 0
        while k < len(data):
            value, size = escape_unwrap.utf8_at(data, k) or (chr(data[k]), 1)
            start, end = i + 3 * k, i + 3 * (k + size)
            out.append((value, chars[start][1], chars[end - 1][2], "P"))
            k += size
        i, changed = i + 3 * len(data), True
    return out, changed


def _strict_reference_at(text: str, i: int) -> tuple[int, str] | None:
    """A reference only a semicolon-STRICT decoder reads: numeric
    or named, terminated by ``;``, read whole; a semicolon-less one (``&amp``
    in ``&amp&#59;shy;``) is left as written."""
    m = _STRICT_SHAPE.match(text, i)
    found = escape_unwrap.reference_at(text, i) if m is not None else None
    return found if found is not None and found[0] == m.end() - i else None


def _reference_pass(chars: list[_Char], reader=escape_unwrap.reference_at) -> tuple[list[_Char], bool]:
    """Every character reference ``reader`` reads decoded once (EAGER by
    default)."""
    text = "".join(c[0] for c in chars)
    out: list[_Char] = []
    i, n, changed = 0, len(chars), False
    while i < n:
        found = reader(text, i) if text[i] == "&" else None
        if found is None:
            out.append(chars[i])
            i += 1
            continue
        width, value = found
        out.extend((ch, chars[i][1], chars[i + width - 1][2], "R") for ch in value)
        i, changed = i + width, True
    return out, changed


def _strict_reference_pass(chars: list[_Char]) -> tuple[list[_Char], bool]:
    """Every ``;``-terminated reference decoded once, as PHP
    ``html_entity_decode`` or CommonMark does."""
    return _reference_pass(chars, _strict_reference_at)


#: The search's whole-layer decodes: percent, eager and strict references.
_DECODES = (_percent_pass, _reference_pass, _strict_reference_pass)


def _nested(chars: list[_Char], text: str) -> list[tuple[int, int]]:
    """Raw spans of every escape in one state that an earlier decode helped
    spell: a ``%XX`` or a character reference holding a decoded
    character, and, outright, a decoded ``%`` or ``#``, an ``&`` a percent
    decode produced, or a decoded ``&`` directly before ``#``. The test is
    syntactic: a numeric reference counts by its shape, whatever
    its value (above U+10FFFF, a surrogate, more than 8 digits), though no
    reading decodes it; a named one is any name in the table."""
    out = []
    for i, (ch, s, e, kind) in enumerate(chars):
        width = 0
        if kind and (ch in "%#" or ch == "&" and (kind == "P" or text.startswith("#", i + 1))):
            width = 1
        elif ch == "%" and _ESCAPE.match(text, i):
            width = 3
        elif ch == "&" and (m := _NUMERIC_SHAPE.match(text, i)) is not None:
            width = m.end() - i
        elif ch == "&" and (found := escape_unwrap.reference_at(text, i)) is not None:
            width = found[0]
        if width and any(c[3] for c in chars[i : i + width]):
            out.append((s, max(c[2] for c in chars[i : i + width])))
    return out


def _completed(chars: list[_Char], text: str) -> list[tuple[int, int]]:
    """Raw spans of every reference-shaped prefix (``&`` and a name, ``&#``
    and digits, ``&#x`` and hex) directly followed by an escape that decodes
    to ``;`` (``&#59;``, ``&#x3B;``, ``&semi;``, ``%3B``) or by a ``;`` a decode
    produced: a strict decoder reads the escape and completes the
    reference (``&amp&#59;shy;`` is ``&amp;shy;``), which no eager reading sees.
    Only a REAL reference counts: a numeric one, or a name the
    WHATWG table lists with ``;`` in any case; ``a&b%3Bc`` and
    ``?x=1&y%3B2`` complete no reference a decoder reads, so they stay clean."""
    out = []
    for m in _COMPLETED.finditer(text):
        if m.group("end") == ";" and not chars[m.start("end")][3]:
            continue  # a ';' as written: an ordinary terminated reference
        if m.group("name") is not None and m.group("name").lower() + ";" not in escape_unwrap.NAMED:
            continue  # no decoder reads '&b;': the completed token is not a reference
        out.append((chars[m.start()][1], max(c[2] for c in chars[m.start() : m.end()])))
    return out


def _is_malformed(m: re.Match) -> bool:
    """A numeric reference no semicolon-strict decoder and no eager one read
    alike: no ``;``, or a value of zero, a surrogate or above
    U+10FFFF. Leading zeros are dropped before the length test, so a long
    run of digits is never converted (and ``&#0000039;`` stays valid)."""
    if not m.group(3):
        return True
    digits, base = (m.group(1), 16) if m.group(1) is not None else (m.group(2), 10)
    digits = digits.lstrip("0")
    if not digits or len(digits) > (6 if base == 16 else 7):
        return True
    value = int(digits, base)
    return value > 0x10FFFF or 0xD800 <= value <= 0xDFFF


def _malformed(chars: list[_Char], text: str) -> list[tuple[int, int]]:
    """Raw spans of every malformed numeric reference in one state."""
    return [(chars[m.start()][1], max(c[2] for c in chars[m.start() : m.end()]))
            for m in _NUMERIC_PARTS.finditer(text) if _is_malformed(m)]


def _explore(segment: list[_Char], is_stripped: Callable[[str], bool], invisible: set, nested: set,
             malformed: set, states: dict) -> None:
    """Every sequence of up to :data:`MAX_PASSES` whole-layer decodes of one
    segment, each a percent, an EAGER or a STRICT reference decode
   , deduplicated by state, then two alternating chains
    (percent first, reference first, eager and strict) to ``MAX_PASSES``
    passes each, so no span the alternating chains find is lost. Each state's
    nested escapes and encoded semicolons completing a reference go to
    ``nested``, each decoded stripped code point to ``invisible``, and
    every state's malformed numeric references, the first included, to
    ``malformed``. Every decoded state goes to ``states``, keyed
    by its text, for the grep's own rules."""

    def step(chars: list[_Char], decode) -> tuple[list[_Char], bool]:
        chars, changed = decode(chars)
        invisible.update((s, e) for ch, s, e, kind in chars if kind and is_stripped(ch))
        chars = [c for c in chars if not is_stripped(c[0])]
        if changed:
            text = "".join(c[0] for c in chars)
            nested.update(_nested(chars, text))
            nested.update(_completed(chars, text))
            malformed.update(_malformed(chars, text))
            states.setdefault(text, chars)
        return chars, changed

    first = "".join(c[0] for c in segment)
    malformed.update(_malformed(segment, first))
    nested.update(_completed(segment, first))
    frontier, seen = [segment], {tuple(segment)}
    for _ in range(MAX_PASSES):
        following = []
        for chars in frontier:
            for decode in _DECODES:
                after, changed = step(chars, decode)
                if changed and (key := tuple(after)) not in seen:
                    seen.add(key)
                    following.append(after)
        frontier = following
    for order in ((_percent_pass, _reference_pass), (_reference_pass, _percent_pass),
                  (_percent_pass, _strict_reference_pass), (_strict_reference_pass, _percent_pass)):
        chars = segment
        for _ in range(MAX_PASSES):
            changed = False
            for decode in order:
                chars, step_changed = step(chars, decode)
                changed |= step_changed
            if not changed:  # neither decode changes anything: the fixpoint
                break


def _merge(found: set[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in sorted(found):  # an eager and a late reading of one escape are one hit
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


@functools.lru_cache(maxsize=4)
def _search(text: str, is_stripped: Callable[[str], bool]) -> tuple[list, ...]:
    """``(invisible, nested, malformed)`` raw spans of ``text``, each merged,
    and the decoded readings. The draft
    is searched one whitespace-separated segment at a time: no escape spans
    an ASCII space, tab or line break and no decode removes one, so every
    whole-text decode sequence is that same sequence on each segment, and the
    union over segments is exact (and the cost stays per segment). The
    malformed test also reads the raw text as written, stripped code points
    kept. Each decoded state of a segment is a reading of its line, up
    to :data:`CONTEXT` characters of it on each side as written (stripped
    code points removed), with every character's raw span."""
    invisible: set[tuple[int, int]] = set()
    nested: set[tuple[int, int]] = set()
    malformed = {m.span() for m in _NUMERIC_PARTS.finditer(text) if _is_malformed(m)}
    readings: list[tuple[str, list[int], list[int]]] = []
    if "%" in text or "&" in text:
        written = [(ch, i, i + 1, "") for i, ch in enumerate(text) if not is_stripped(ch)]
        breaks, start = [j for j, c in enumerate(written) if c[0] == "\n"], 0
        for k, c in enumerate([*written, (" ", len(text), len(text), "")]):
            if c[0] not in _SEPARATORS:
                continue
            segment = written[start:k]
            if any(ch in "%&" for ch, *_x in segment):
                states: dict[str, list[_Char]] = {}
                _explore(segment, is_stripped, invisible, nested, malformed, states)
                at = bisect.bisect_left(breaks, start)  # the segment's line: [before, after)
                before, after = breaks[at - 1] + 1 if at else 0, breaks[at] if at < len(breaks) else len(written)
                before, after = max(before, start - CONTEXT), min(after, k + CONTEXT)
                for chars in states.values():
                    line = [*written[before:start], *chars, *written[k:after]]
                    readings.append(("".join(c[0] for c in line), [c[1] for c in line], [c[2] for c in line]))
            start = k + 1
    return _merge(invisible), _merge(nested), _merge(malformed), readings


def encoded_spans(text: str, is_stripped: Callable[[str], bool]) -> list[tuple[int, int]]:
    """Every raw ``(start, end)`` span of ``text`` that some sequence of
    whole-layer decodes spells as a stripped code point not written there,
    in order, overlapping spans merged."""
    return list(_search(text, is_stripped)[0])


def layered_spans(text: str, is_stripped: Callable[[str], bool]) -> list[tuple[int, int]]:
    """Every raw ``(start, end)`` span of ``text`` holding a NESTED escape
   : one whose decode, in some sequence of whole-layer
    decodes, produces (part of) another escape. In order, merged."""
    return list(_search(text, is_stripped)[1])


def malformed_spans(text: str, is_stripped: Callable[[str], bool]) -> list[tuple[int, int]]:
    """Every raw ``(start, end)`` span of ``text`` holding a malformed numeric
    reference: one with no ``;``, or a value of zero, a surrogate
    or above U+10FFFF, as written or in any state of the same search (so an
    assembled one counts too). In order, merged."""
    return list(_search(text, is_stripped)[2])


def decoded_readings(text: str, is_stripped: Callable[[str], bool]) -> list[tuple[str, list[int], list[int]]]:
    """``(reading, raw_start, raw_end)`` for every state the search decodes,
    strict as well as eager: the state in its line, up to
    :data:`CONTEXT` characters on each side as written, with each character's raw span (``raw_end`` exclusive), for the
    grep's own rules to scan, so a decode that spells a bare zone or id is
    refused like the raw text would be."""
    return list(_search(text, is_stripped)[3])


__all__ = ["CATEGORY", "CONTEXT", "ENTRY_ID", "LAYERED_CATEGORY", "LAYERED_ENTRY_ID", "LAYERED_REASON",
           "MALFORMED_CATEGORY", "MALFORMED_ENTRY_ID", "MALFORMED_REASON", "MAX_PASSES", "REASON", "decoded_readings",
           "encoded_spans", "layered_spans", "malformed_spans"]
