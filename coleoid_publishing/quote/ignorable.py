"""Two Unicode properties the quote match needs and Python's ``unicodedata``
does not expose: Default_Ignorable_Code_Point and Bidi_Control.

DEFAULT_IGNORABLE_CODE_POINT is derived the way Unicode's own
DerivedCoreProperties.txt derives it:

    Other_Default_Ignorable_Code_Point
  + Cf (format characters)
  + Variation_Selector
  - White_Space
  - FFF9..FFFB (interlinear annotation format characters)
  - 13430..1343F (Egyptian hieroglyph format characters)
  - Prepended_Concatenation_Mark

Cf and White_Space come from the running Python (``unicodedata.category``,
``str.isspace``); the three PropList tables below do not exist in Python and
are transcribed from PropList.txt of Unicode :data:`TABLES_VERSION`. A test
checks every entry against ``unicodedata`` and fails when Python's Unicode
version moves, so the tables are re-checked, never silently stale.

BIDI_CONTROL (PropList.txt Bidi_Control) is derived from ``unicodedata``
alone: the explicit embedding, override and isolate controls (bidi classes
LRE RLE LRO RLO PDF LRI RLI FSI PDI) and the default-ignorable format characters
with a strong bidi class (the marks LRM, RLM and ALM).

DRAWN (:func:`drawn`): the
default-ignorable characters a browser DRAWS with width. Default_Ignorable
means "shown as nothing when a font has no glyph for it", not "invisible", and
browsers draw some of them: the Hangul fillers U+115F, U+1160, U+3164 and
U+FFA0 as a wide blank gap (measured in Chrome: ``now<U+3164>here`` is wider
than ``now here``), the shorthand format controls U+1BCA0..U+1BCA3 as a visible
glyph. HarfBuzz exempts exactly these eight from hiding. Derived, not
hand-listed alone: a Default_Ignorable_Code_Point whose general category is
not Cf, Mn, Me, Cc or Cn (unassigned: no font has a glyph for it and HarfBuzz
hides every one; measured zero-width in Chrome), that is not a variation
selector or CGJ; PLUS the shorthand format controls (Cf). The quote match
reads a drawn character as a WORD BOUNDARY and never removes it.

BLANK (:func:`blank`): the
whitespace a reader sees as BLANK. Every Unicode White_Space character is drawn
as empty space but one: U+1680 OGHAM SPACE MARK, which the Unicode Standard
gives a visible glyph (a horizontal stroke; the system default sans draws it as
a dash). It is not blank: the quote split takes it as a drawn non-space
character, kept inside its word. White_Space comes from the running Python
(``str.isspace``, which adds the C0 information separators U+001C..U+001F); a
test scans every one.
"""

from __future__ import annotations

import functools
import sys
import unicodedata

TABLES_VERSION = "15.0.0"

OTHER_DEFAULT_IGNORABLE = ((0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x2065, 0x2065),
                           (0x3164, 0x3164), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0xE0000, 0xE0000),
                           (0xE0002, 0xE001F), (0xE0080, 0xE00FF), (0xE01F0, 0xE0FFF))
VARIATION_SELECTOR = ((0x180B, 0x180D), (0x180F, 0x180F), (0xFE00, 0xFE0F), (0xE0100, 0xE01EF))
PREPENDED_CONCATENATION_MARK = ((0x0600, 0x0605), (0x06DD, 0x06DD), (0x070F, 0x070F),
                                (0x0890, 0x0891), (0x08E2, 0x08E2), (0x110BD, 0x110BD),
                                (0x110CD, 0x110CD))
NOT_IGNORABLE_FORMAT = ((0xFFF9, 0xFFFB), (0x13430, 0x1343F))
SHORTHAND_FORMAT_CONTROLS = ((0x1BCA0, 0x1BCA3),)
CGJ = "\u034f"
# the White_Space characters with a visible glyph: Unicode closes the set at one code point
DRAWN_SPACES = frozenset("\u1680")
_HIDDEN_CATEGORIES = frozenset({"Cf", "Mn", "Me", "Cc", "Cn"})

_EXPLICIT = frozenset({"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"})


def _in(c: str, ranges) -> bool:
    o = ord(c)
    return any(a <= o <= b for a, b in ranges)


@functools.lru_cache(maxsize=None)
def default_ignorable(c: str) -> bool:
    """Unicode Default_Ignorable_Code_Point: invisible, and shown as nothing
    when a font has no glyph for it."""
    if c.isspace() or _in(c, NOT_IGNORABLE_FORMAT) or _in(c, PREPENDED_CONCATENATION_MARK):
        return False
    return (unicodedata.category(c) == "Cf" or _in(c, OTHER_DEFAULT_IGNORABLE)
            or _in(c, VARIATION_SELECTOR))


def blank(c: str) -> bool:
    """Whitespace a reader sees as blank: White_Space but a drawn space
    (:data:`DRAWN_SPACES`, see BLANK above)."""
    return c.isspace() and c not in DRAWN_SPACES


@functools.lru_cache(maxsize=None)
def drawn(c: str) -> bool:
    """A default-ignorable character a browser draws with width (a gap or a
    glyph): a word boundary, never removed (see DRAWN above)."""
    if not default_ignorable(c):
        return False
    if _in(c, SHORTHAND_FORMAT_CONTROLS):
        return True
    return (unicodedata.category(c) not in _HIDDEN_CATEGORIES and c != CGJ
            and not _in(c, VARIATION_SELECTOR))


def drawn_code_points() -> frozenset[str]:
    """Every drawn character. Only Other_Default_Ignorable_Code_Point and the
    shorthand format controls can hold one (Cf and the variation selectors are
    hidden by definition), so only those ranges are scanned; a test checks the
    result against a scan of every code point."""
    ranges = OTHER_DEFAULT_IGNORABLE + SHORTHAND_FORMAT_CONTROLS
    return frozenset(chr(o) for a, b in ranges for o in range(a, b + 1) if drawn(chr(o)))


@functools.lru_cache(maxsize=None)
def bidi_control(c: str) -> bool:
    """Unicode Bidi_Control: a character that changes the ORDER a reader sees
    text in, so removing it would change what the page shows."""
    b = unicodedata.bidirectional(c)
    return b in _EXPLICIT or (unicodedata.category(c) == "Cf" and default_ignorable(c)
                              and b in ("L", "R", "AL"))


def all_code_points():
    return (chr(i) for i in range(sys.maxunicode + 1) if not 0xD800 <= i <= 0xDFFF)


def holds_bidi_control(text: str) -> bool:
    return any(bidi_control(c) for c in set(text))
