r"""Compositional unwrap of escape tokens.

Three QA rounds in a row found one more COMPOSED spelling of an invisible (a
percent-encoded HTML reference, ``%26%23173%3B``; a reference-encoded percent
escape, ``&#37;C2&#37;AD``) that the normaliser's enumerated readings missed.
This module reads escapes by composition instead: :func:`decode_layer` undoes
ONE layer of every escape it can see (``%XX`` runs as UTF-8, a lone Latin-1
byte of a hidden code point, numeric and named character references from the
WHATWG table), and :func:`hidden_spans` applies it again over its own output,
up to ``passes`` times (then once more for a lone Latin-1 byte), mapping every
decoded character back to the span of the input it came from. A span whose
characters all decode to hidden code points, at any layer, is a hidden TOKEN;
everything else stays as written.

:func:`spellings` is the inverse of one layer: every spelling of a character
:func:`decode_layer` reads, so a generator built from it cannot omit a
spelling the code handles.

Pure: no I/O, no import of the normaliser (it passes its own ``is_stripped``).
"""


from __future__ import annotations

import html.entities
import re
from collections.abc import Callable

#: Every named reference in the WHATWG table, lowercased (a browser's table
#: is case-sensitive; the grep reads a name the table lacks in any case, as the
#: normaliser's derived sets already do: ``&SHY;``). A name in the table reads
#: as the table says; for any other case the all-lowercase name wins.
NAMED = {}
for _name, _value in sorted(html.entities.html5.items(), key=lambda kv: kv[0] != kv[0].lower()):
    NAMED.setdefault(_name.lower(), _value)
del _name, _value
#: A hex digit, in either case: the one spelling every grammar below uses.
HEX = "[0-9A-Fa-f]"
#: THE ``%XX`` escape grammar: the byte is group 1. The
#: normaliser's ``_escape_at`` and the encoded-invisible search read with it.
ESCAPE = re.compile(rf"%({HEX}{{2}})")
#: THE numeric character-reference grammar, after the ``&``:
#: ``#`` then hex digits (group 1) or decimal digits (group 2), any length and
#: any value (a reader decides what a value means). The normaliser's
#: ``_CHAR_REF`` and the encoded-invisible rules build on it.
NUMERIC_BODY = rf"#(?:[xX]({HEX}+)|([0-9]+))"
#: A whole numeric reference: ``&``, :data:`NUMERIC_BODY`, and the ``;`` if
#: written (group 3; ``;`` optional, as a browser reads one).
NUMERIC = re.compile("&" + NUMERIC_BODY + "(;?)")
#: A named reference's shape after the ``&`` (any name, in the table or not).
NAME_BODY = "[A-Za-z][A-Za-z0-9]*"
_NUMERIC = NUMERIC
_NAME = re.compile(f"&({NAME_BODY})(;?)")


def escape_bytes(text: str, i: int) -> list[int]:
    """The bytes of the run of ``%XX`` escapes starting at ``text[i]``."""
    out = []
    while (m := ESCAPE.match(text, i)) is not None:
        out.append(int(m.group(1), 16))
        i = m.end()
    return out



def utf8_at(data: list[int], k: int) -> tuple[str, int] | None:
    """``(character, byte count)`` of the one UTF-8 sequence ``data[k:]``
    starts with (an ASCII byte, or a valid lead C2-F4 and its continuation
    bytes), else None. THE UTF-8 step of every percent decoder in the grep
   : this module's, the encoded-invisible search's and the
    normaliser's; they differ only in what they do with a None."""
    lead = data[k]
    if lead < 0x80:
        return chr(lead), 1
    if not 0xC2 <= lead <= 0xF4:
        return None
    size = 2 if lead < 0xE0 else 3 if lead < 0xF0 else 4
    try:
        return bytes(data[k : k + size]).decode("utf-8"), size
    except UnicodeDecodeError:
        return None


def _percent_at(text: str, i: int, hidden: Callable[[str], bool], lone: bool) -> tuple[int, str] | None:
    """``(length, value)`` of the first character a ``%XX`` run at
    ``text[i]`` spells: an ASCII byte or a whole UTF-8 sequence, or with
    ``lone`` only a lone Latin-1 byte of a hidden code point (``%AD``
    like ``%85``); else None. A lone high byte stays as written while layers
    are undone, so a later layer can still join it to bytes another escape
    spells (``%c&#x64;%8f`` is U+034F, not ``%cd`` and a dropped ``%8f``).

    The OTHER percent decoder, ``encoded_invisible._percent_pass``, differs
    on purpose: it is a WHOLE-layer decode, so it reads every
    byte that is not valid UTF-8 as its Latin-1 code point at once (``%C3``
    alone is U+00C3 there, as written here). This one feeds the unwrap
    reading, which drops only hidden tokens and must keep every other
    character as written; both share :func:`escape_bytes` and
    :func:`utf8_at`, and the reference reader :func:`reference_at`."""
    data = escape_bytes(text, i)
    if not data:
        return None
    found = utf8_at(data, 0)
    if lone:
        return (3, chr(data[0])) if found is None and hidden(chr(data[0])) else None
    return (3 * found[1], found[0]) if found is not None else None


def _reference_at(text: str, i: int) -> tuple[int, str] | None:
    """``(length, value)`` of a character reference at ``text[i]``: numeric
    (digits greedy, ``;`` optional) or any WHATWG name in any case, with
    ``;`` or, where the table lists the name without it, the longest such
    prefix (as a browser reads ``&shy4567``); else None."""
    m = _NUMERIC.match(text, i)
    if m is not None:
        digits = (m.group(1) or m.group(2)).lstrip("0") or "0"
        code = int(digits, 16 if m.group(1) else 10) if len(digits) <= 8 else -1
        ok = 0 <= code <= 0x10FFFF and not 0xD800 <= code <= 0xDFFF
        return (m.end() - i, chr(code)) if ok else None
    m = _NAME.match(text, i)
    if m is None:
        return None
    exact, name = m.group(1), m.group(1).lower()
    for table, key in ((html.entities.html5, exact), (NAMED, name)):  # the table's own case first
        if m.group(2) and key + ";" in table:
            return m.end() - i, table[key + ";"]
    for k in range(len(name), 0, -1):
        for table, key in ((html.entities.html5, exact[:k]), (NAMED, name[:k])):
            if key in table:
                return k + 1, table[key]
    return None


#: The one reference reader, shared with the encoded-invisible backstop.
reference_at = _reference_at


def decode_layer(text: str, hidden: Callable[[str], bool], lone: bool = False) -> list[tuple[str, int, int, bool]]:
    """``text`` with one layer of escapes undone, as ``(value, start, end,
    decoded)`` pieces in order, each the span of ``text`` it came from. With
    ``lone``, ONLY lone Latin-1 bytes of hidden code points are decoded (the
    last step of :func:`hidden_spans`); a valid UTF-8 run is stepped over."""
    pieces = []
    i, n = 0, len(text)
    while i < n:
        if text[i] == "%":
            found = _percent_at(text, i, hidden, lone)
            if found is None and lone and (whole := _percent_at(text, i, hidden, False)) is not None:
                pieces.extend((ch, i + k, i + k + 1, False) for k, ch in enumerate(text[i : i + whole[0]]))
                i += whole[0]
                continue
        else:
            found = _reference_at(text, i) if text[i] == "&" and not lone else None
        if found is None:
            pieces.append((text[i], i, i + 1, False))
            i += 1
        else:
            pieces.append((found[1], i, i + found[0], True))
            i += found[0]
    return pieces


def hidden_spans(text: str, hidden: Callable[[str], bool], passes: int) -> list[tuple[int, int, str]]:
    """Every ``(start, end, value)`` span of ``text`` that some composition of
    up to ``passes`` layers of escapes (:func:`decode_layer`, in any order and
    mix) decodes to only hidden code points, merged where they overlap. A
    hidden character found at one layer is removed before the next, so it
    cannot stop the escape around it decoding (the strip stage's rule)."""
    chars = [(ch, i, i + 1) for i, ch in enumerate(text)]
    found: list[tuple[int, int, str]] = []
    steps = [False] * passes + [True]  # every layer, then the lone Latin-1 bytes left
    for lone in steps:
        if not any(ch in "%&" for ch, _s, _e in chars):
            break
        layer = decode_layer("".join(ch for ch, _s, _e in chars), hidden, lone)
        if not any(decoded for *_x, decoded in layer):
            continue
        kept = []
        for value, s, e, decoded in layer:
            start, end = chars[s][1], chars[e - 1][2]
            if decoded and value and all(hidden(ch) for ch in value):
                found.append((start, end, value))
            else:
                kept.extend((ch, start, end) for ch in value)
        chars = kept
    merged: list[tuple[int, int, str]] = []
    for start, end, value in sorted(found):
        if merged and start < merged[-1][1]:
            s, e, v = merged[-1]
            merged[-1] = (s, max(e, end), v + value)
        else:
            merged.append((start, end, value))
    return merged


def spellings(ch: str, hidden: Callable[[str], bool]) -> list[str]:
    """Every one-layer spelling of ``ch`` that :func:`decode_layer` reads as
    ``ch`` (one of each shape): decimal and hex references (hex in both cases,
    and zero-padded), every WHATWG name for it (with ``;``, without where the
    table allows, and upper-cased), its UTF-8 bytes percent-encoded in both
    cases, and its lone Latin-1 byte where that is read (a hidden code point
    from U+0080 to U+00FF). Built from the table and the byte rules alone, so a
    reader that forgets a shape fails the round trip instead of silently
    generating less."""
    code = ord(ch)
    out = [f"&#{code};", f"&#00{code};", f"&#x{code:X};", f"&#x{code:x};", f"&#X{code:06X};"]
    for name, value in html.entities.html5.items():
        if value == ch:
            out.append(f"&{name}")
            upper = name.upper()
            if name.endswith(";") and upper not in html.entities.html5 and NAMED[upper.lower()] == ch:
                out.append(f"&{upper}")
    data = ch.encode("utf-8")
    out += ["".join(f"%{b:02X}" for b in data), "".join(f"%{b:02x}" for b in data)]
    if 0x80 <= code <= 0xFF and hidden(ch):
        out += [f"%{code:02X}", f"%{code:02x}"]
    return list(dict.fromkeys(out))  # from the table and the byte rules, never filtered by the reader


__all__ = ["ESCAPE", "HEX", "NAMED", "NAME_BODY", "NUMERIC", "NUMERIC_BODY", "decode_layer", "escape_bytes",
           "hidden_spans", "reference_at", "spellings", "utf8_at"]
