"""The Default_Ignorable_Code_Point and Bidi_Control sets are derived the way
Unicode derives them and checked against the running Python's unicodedata (and
against an independent implementation when one is installed); the DRAWN class
(default-ignorables a browser draws with width) is derived and pinned to a table."""

import unicodedata

import pytest

from coleoid_publishing.quote import ignorable

ALL = list(ignorable.all_code_points())
DI = {c for c in ALL if ignorable.default_ignorable(c)}
BIDI = {c for c in ALL if ignorable.bidi_control(c)}

# The default-ignorables a browser draws with width: "now<c>here" renders wider than "nowhere"
# for each of these, and HarfBuzz exempts exactly these eight from hiding. Every other
# default-ignorable, including the unassigned ones, renders with zero width.
BOUNDARY = {
    0x115F: "HANGUL CHOSEONG FILLER (Lo)",
    0x1160: "HANGUL JUNGSEONG FILLER (Lo)",
    0x3164: "HANGUL FILLER (Lo)",
    0xFFA0: "HALFWIDTH HANGUL FILLER (Lo)",
    0x1BCA0: "SHORTHAND FORMAT LETTER OVERLAP (Cf)",
    0x1BCA1: "SHORTHAND FORMAT CONTINUING OVERLAP (Cf)",
    0x1BCA2: "SHORTHAND FORMAT DOWN STEP (Cf)",
    0x1BCA3: "SHORTHAND FORMAT UP STEP (Cf)",
}
FILLERS = {chr(o) for o in (0x115F, 0x1160, 0x3164, 0xFFA0)}


def _cps(ranges):
    return [chr(i) for a, b in ranges for i in range(a, b + 1)]


def test_tables_match_the_running_unicode_version():
    # the three PropList tables are transcribed for TABLES_VERSION; when Python's
    # Unicode moves, re-check them against that version's PropList.txt
    assert unicodedata.unidata_version == ignorable.TABLES_VERSION


def test_proplist_tables_agree_with_unicodedata():
    # every Variation_Selector is a nonspacing mark
    assert {unicodedata.category(c) for c in _cps(ignorable.VARIATION_SELECTOR)} == {"Mn"}
    # Other_Default_Ignorable: CGJ and the Khmer inherent vowels (Mn), the Hangul
    # fillers (Lo), the rest unassigned (Cn) -- never Cf, which the derivation adds itself
    cats = {c: unicodedata.category(c) for c in _cps(ignorable.OTHER_DEFAULT_IGNORABLE)}
    assert {cats[c] for c in "͏឴឵"} == {"Mn"}
    assert {cats[c] for c in "ᅟᅠㅤﾠ"} == {"Lo"}
    assert set(cats.values()) == {"Mn", "Lo", "Cn"}
    # Prepended_Concatenation_Mark and the excluded format ranges are format characters
    assert {unicodedata.category(c) for c in _cps(ignorable.PREPENDED_CONCATENATION_MARK)} == {"Cf"}
    assert {unicodedata.category(c) for c in _cps(ignorable.NOT_IGNORABLE_FORMAT)} == {"Cf"}


def test_the_derivation():
    cf = {c for c in ALL if unicodedata.category(c) == "Cf"}
    expected = (cf | set(_cps(ignorable.OTHER_DEFAULT_IGNORABLE)) | set(_cps(ignorable.VARIATION_SELECTOR)))
    expected -= {c for c in ALL if c.isspace()}
    expected -= set(_cps(ignorable.NOT_IGNORABLE_FORMAT)) | set(_cps(ignorable.PREPENDED_CONCATENATION_MARK))
    assert DI == expected
    if unicodedata.unidata_version == "15.0.0":
        assert len(DI) == 4174  # DerivedCoreProperties.txt 15.0.0: Default_Ignorable_Code_Point total


@pytest.mark.parametrize("c", ["​", "­", "⁠", "﻿", "͏", "︎", "️",
                               "\U000e0100", "ᅟ", "ᅠ", "ㅤ", "ﾠ", "᠋", "᠎",
                               "᠏", "\U000e0001", "\U000e0041", "⁥", "឴"])
def test_named_invisibles_are_default_ignorable(c):
    assert ignorable.default_ignorable(c)


@pytest.mark.parametrize("c", [" ", "a", "؀", "۝", "￹", "\U00013430", "́", " "])
def test_visible_or_excluded_characters_are_not(c):
    assert not ignorable.default_ignorable(c)


def test_bidi_control_is_the_twelve_unicode_lists():
    assert BIDI == set("؜‎‏‪‫‬‭‮⁦⁧⁨⁩")
    assert BIDI <= DI


def test_holds_bidi_control():
    assert ignorable.holds_bidi_control("a ‮52‬ b")
    assert not ignorable.holds_bidi_control("a ​52 b")
    assert not ignorable.holds_bidi_control("")


def test_against_an_independent_implementation():
    regex = pytest.importorskip("regex")
    assert DI == {c for c in ALL if regex.match(r"\p{Default_Ignorable_Code_Point}", c)}
    assert BIDI == {c for c in ALL if regex.match(r"\p{Bidi_Control}", c)}


# --- the DRAWN class: derived, and pinned to the table ------------------------------------------

def test_the_derived_drawn_class_is_exactly_the_render_table():
    scanned = {ord(c) for c in DI if ignorable.drawn(c)}
    assert scanned == set(BOUNDARY)
    assert {ord(c) for c in ignorable.drawn_code_points()} == set(BOUNDARY)
    assert not any(ignorable.drawn(c) for c in ALL if not ignorable.default_ignorable(c))


def test_the_literal_category_rule_catches_the_fillers_and_nothing_hidden():
    # every default-ignorable whose category is not Cf/Mn/Me/Cc, not a variation selector or
    # CGJ: the four Lo fillers, PLUS the unassigned (Cn) code points. Those are hidden (zero
    # width in a browser, hidden by HarfBuzz), so making them boundaries would split
    # im<U+2065>possible: the drawn class leaves Cn out
    literal = {c for c in DI if unicodedata.category(c) not in ("Cf", "Mn", "Me", "Cc")
               and c != ignorable.CGJ and not ignorable._in(c, ignorable.VARIATION_SELECTOR)}
    assert {c for c in literal if unicodedata.category(c) == "Lo"} == FILLERS
    assert {unicodedata.category(c) for c in literal - FILLERS} == {"Cn"}
    assert not any(ignorable.drawn(c) for c in literal - FILLERS)


def test_every_white_space_character_is_blank_but_the_ogham_space_mark():
    spaces = [c for c in ALL if c.isspace()]
    assert [c for c in spaces if not ignorable.blank(c)] == [" "]
    assert ignorable.DRAWN_SPACES == frozenset(" ")
    assert not any(ignorable.blank(c) for c in ALL if not c.isspace())
