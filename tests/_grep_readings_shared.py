"""Shared fixtures and vectors for the reading and decode-search test suites.

Every list these suites load is the FICTIONAL pair in ``tests/fixtures/grep2/``
(loaded explicitly, never through the environment), and every vector is an
invented shape: the area words ``Zorbland``, ``Quuxia`` and ``ZQ``, the place
words ``Sampleton``, ``Exampleville`` and ``Example_Town``, and test numbers
such as ``1234567``. None names a real place, person, host or number.

The two rules most vectors aim at:

- ``fake-area-place``: an ``Area/Place`` shape that needs a REAL ``/``. A slash
  written as a look-alike, an escape or a reference must still be read as one.
- ``fake-id-number``: 7 to 10 digits, not touching a letter, a digit or a ``/`` on either
  side. A rule that takes ``/`` as its boundary: reading an escape as ``/``
  can NARROW it, so the grep must scan the readings without each decode too.
"""

from __future__ import annotations

from pathlib import Path

from coleoid_publishing.grep import encoded_invisible as ei
from coleoid_publishing.grep import runner as gr

GREP2 = Path(__file__).resolve().parent / "fixtures" / "grep2"
GREP2_PRIVATE = GREP2 / "private.yaml"

AREA = "fake-area-place"
ID = "fake-id-number"
#: the invented area words of the Area/Place rule
AREAS = ("Zorbland", "Quuxia", "ZQ")

ZWSP, SHY, NUL, VT = "\u200b", "\u00ad", "\x00", "\x0b"

#: one code point of each class the strip stage drops: Cf (zero-width space,
#: soft hyphen, BOM, word joiner, LRM, a tag), the non-Cf default ignorables
#: (CGJ, a variation selector, a Hangul filler), C0, DEL, C1, the whitespace
#: controls
STRIPPED = ("\u200b", "\u00ad", "\ufeff", "\u2060", "\u200e", "\U000e0041",
            "\u034f", "\ufe0f", "\u3164", "\x00", "\x01", "\x7f", "\x80", "\x85", "\x0b", "\x0c")
#: every stripped class above plus the C1 end, a bidi override and a
#: variation selector from the supplement
CLASSES = (*STRIPPED, "\x9f", "\u202e", "\U000e0100")

#: every render-layer slash escape: a backslash escape (one or more
#: backslashes) and the HTML references, decimal / hex, any case, zero-padded,
#: ";" optional, and references to a look-alike
ESCAPES = (
    "\\/", "\\\\/", "\\\\\\/",
    "&#47;", "&#047;", "&#0000047;", "&#47",
    "&#x2F;", "&#x2f;", "&#X2F;", "&#X2f;", "&#x002F;", "&#x0002f;", "&#x2F",
    "&sol;", "&Sol;", "&SOL;", "&frasl;", "&FRASL;",
    "&#8725;", "&#x2215;", "&#xFF0F;", "&#x2044;",
)
#: a hex reference with no ";" takes every hex digit after it, as a browser
#: does, so before a place starting A-F it is another character, not "/"
OPEN_HEX = "&#x2F"

#: where an invisible goes: inside id digits before the slash, at both edges
#: of the digits, and inside an Area/Place shape on either side of the slash
SHAPES = ("x 123{i}4567{s}1 y", "x 123{i}4567{s}12 y", "x {i}1234567{s}8 y", "x 1234567{i}{s}8 y",
          "TZ=Zorb{i}land{s}Sampleton\n", "TZ=Zorbland{s}Sample{i}ton\n", "TZ=Z{i}Q{s}Sampleton\n")

#: composed spellings of an invisible, each with the string it hides one in
QA_PAIRS = [
    ("x 123%26%23173%3B4567%2F1 y", "x 1234567%2F1 y"),
    ("x 123%26shy%3B4567%2F1 y", "x 1234567%2F1 y"),
    ("x 123%26SHY%3B4567%2F1 y", "x 1234567%2F1 y"),
    ("x 123%26%23x00AD%3B4567%2F1 y", "x 1234567%2F1 y"),
    ("x 123%26ZeroWidthSpace%3B4567%2F1 y", "x 1234567%2F1 y"),
    ("x 123%26#173;4567%2F1 y", "x 1234567%2F1 y"),
    ("x 123&%23173;4567%2F1 y", "x 1234567%2F1 y"),
    ("TZ=Zorb&#37;C2&#37;ADland/Sampleton\n", "TZ=Zorbland/Sampleton\n"),
    ("TZ=Zorb&percnt;C2&percnt;ADland/Sampleton\n", "TZ=Zorbland/Sampleton\n"),
    ("TZ=Zorb%C2&#37;ADland/Sampleton\n", "TZ=Zorbland/Sampleton\n"),
    ("TZ=Z&#37;C2&#37;ADQ%2FSampleton\n", "TZ=ZQ%2FSampleton\n"),
    # the lone Latin-1 byte of the soft hyphen
    ("TZ=Z%ADorbland/Sampleton\n", "TZ=Zorbland/Sampleton\n"),
    ("TZ=Zorbland%AD/Sampleton\n", "TZ=Zorbland/Sampleton\n"),
    ("TZ=Z%ADQ/Sampleton\n", "TZ=ZQ/Sampleton\n"),
    ("TZ=Z%adQ/Sampleton\n", "TZ=ZQ/Sampleton\n"),
    ("TZ=Z%25ADQ/Sampleton\n", "TZ=ZQ/Sampleton\n"),
    ("x 123%AD4567%2F1 y", "x 1234567%2F1 y"),
    # a lone high byte waits for the last step: %c + &#x64; + %8f is U+034F (%CD%8F)
    ("x 123%c&#x64;%8f4567%2F1 y", "x 1234567%2F1 y"),
]

#: encoded left boundaries before an id, then a lone Latin-1 byte at every
#: encoding level
LEFTS = ("id%3D", "x%20", "x ", "id%253D")
RUNS = (("1234567890", "1"), ("123456789", "12"), ("%31%32%33%34%35%36%37%38%39%30", "1"))
#: every lone Latin-1 byte the strip stage drops (the C1 range and the soft
#: hyphen), and a few visible ones
BYTES = (*range(0x80, 0xA0), 0xAD, 0xA0, 0xC3, 0xE9, 0xFF)
LEVELS = ("%{:02X}", "%{:02x}", "%25{:02X}", "%2525{:02X}")
CORPUS = [left + run + level.format(b) + tail
          for left in LEFTS for run, tail in RUNS for b in BYTES for level in LEVELS]
#: a lone soft-hyphen byte after the longest id: dropping it would fuse the
#: digits past ten
T1_VECTORS = ("id%3D1234567890%AD1", "x%201234567890%AD1", "x%20123456789%AD12",
              "%31%32%33%34%35%36%37%38%39%30%AD1", "id%3D1234567890%ad1", "id%3D1234567890%25AD1",
              "id%3D1234567890%2525AD1")

#: a percent layer that completes a numeric reference to an invisible
MODULE_INTERFACE = ("Zorbland/&#x2%300B;Sampleton", "Zorbland/&#173%3BSampleton", "Zorbland/&#x200B%3BSampleton",
                    "Z&#x2%300B;Q/Sampleton", "123&#x2%300B;4567%2F1", "123&#173%3B4567%2F1",
                    "123&#x2%300B;4567", "12345&AMP;&#x23;x180e&#00037;3B67.")

#: ordinary prose, URLs and single-layer entities: clean of every rule
ORDINARY = (
    "Plain prose: 100% sure, 50 % off, R&D at AT&T, Q&A, rock & roll.",
    "A link https://example.org/a%20b%2Fc/d%2Fe?x=1&y=2&z=%3D and caf%C3%A9 %E2%80%99 %0A %09.",
    "Markdown & HTML: <b>&amp; &lt; &gt; &quot; &#39; &mdash; &ndash; &hellip; &copy;2024 &eacute; &#8217;</b>",
    "Non-breaking: a&nbsp;b &#160; &#xA0; %C2%A0 and &para; &sect; &not; &deg;",
)
#: ordinary URLs with ``&param=`` and bare semicolon-less named references
CLEAN_URLS = ("https://example.org/p?a=1&region=xx&not=2&copy=3&lang=en", "a &region b &not c &copy d &amp e",
              "https://example.org/?q=a&b=2;c=3", "Tom &amp Jerry; AT&T; R&D; a&b;c", "x &amp; y &lt;b&gt; &semi; ok",
              "see https://example.org/a?b=1&c=%3Bd", "a&reg=1&para=2&sect=3&times=4", "&#169; 2026 &mdash; ok")


def load_fake_lists() -> gr.LoadedLists:
    """The fictional base and private list of ``tests/fixtures/grep2``."""
    return gr.load_lists(lists_dir=GREP2, private_path=GREP2_PRIVATE)


def ids(text: str, lists) -> set[str]:
    return {h.entry_id for h in gr.scan(text, lists)}


def area_hits(text: str, lists) -> list[gr.Hit]:
    return [h for h in gr.scan(text, lists) if h.entry_id == AREA]


def clear_search_cache() -> None:
    """The decode search is cached by text: a test that patches one of its
    internals needs a fresh one, before and after."""
    ei._search.cache_clear()
