"""The grep's draft normaliser and the readings the runner scans: invisible
and control code points, percent and character-reference decoding, slash
readings, and how every hit maps back to the raw line, column and span.

Lists are FICTIONAL (``tests/fixtures/grep1/``). Invisible code points are
written as escapes so this file shows none raw.
"""

from __future__ import annotations

import unicodedata

import pytest

from coleoid_publishing.grep import encoded_invisible as ei
from coleoid_publishing.grep import escape_unwrap as eu
from coleoid_publishing.grep import lookalike_escape as le
from coleoid_publishing.grep import normaliser as nm
from coleoid_publishing.grep import runner as gr
from tests._grep_support import (  # noqa: F401 -- grep1_lists is autouse
    BASE,
    WITH_PROJECT,
    entry,
    grep1_lists,
    ids,
    put_list,
    refuses,
)

CODENAME = entry("fx-codename").pattern  # a case-insensitive word entry
RELATIVE = entry("fx-relative").pattern  # a case-sensitive two-word entry


def _every_cf_code_point() -> list[str]:
    return [chr(c) for c in range(0x110000) if unicodedata.category(chr(c)) == "Cf"]


def _every_non_cf_ignorable() -> list[str]:
    return [chr(c) for lo, hi in gr._IGNORABLE_RANGES for c in range(lo, hi + 1)
            if unicodedata.category(chr(c)) != "Cf"]


def _handle_hits(text: str) -> list[tuple[int, int, str]]:
    return [(h.line, h.col, h.matched) for h in gr.scan(text, BASE) if h.entry_id == "fx-handle"]


# ---- invisibles inside a word -------------------------------------------------


@pytest.mark.parametrize("invisible", ["\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad"],
                         ids=lambda c: f"U+{ord(c):04X}")
def test_an_invisible_character_inside_a_word_still_hits(invisible):
    hidden = CODENAME[:3] + invisible + CODENAME[3:]
    hits = gr.scan(f"line one\nthe {hidden} queue", WITH_PROJECT)
    assert ids(hits) == ["fx-codename"]
    assert (hits[0].line, hits[0].col, hits[0].matched) == (2, 5, hidden)
    assert "fx-relative" in ids(gr.scan(RELATIVE[:1] + invisible + RELATIVE[1:] + " called", WITH_PROJECT))


# The loops below scan thousands of drafts, so they use the one entry under
# test alone (the same compiled regex), not the whole list.
_CODENAME_ONLY = gr.LoadedLists((entry("fx-codename"),), (), ())
_DIR_ONLY = gr.LoadedLists((entry("fx-private-dir"),), (), ())


def _hits_mid_word(invisible: str) -> bool:
    hidden = CODENAME[:3] + invisible + CODENAME[3:]
    hits = gr.scan(f"line one\nthe {hidden} queue", _CODENAME_ONLY)
    return len(hits) == 1 and (hits[0].line, hits[0].col, hits[0].matched) == (2, 5, hidden)


def test_every_format_character_in_this_pythons_unicodedata_inside_a_word_still_hits():
    cf = _every_cf_code_point()
    assert len(cf) >= 150, f"unicodedata {unicodedata.unidata_version} lists only {len(cf)} Cf code points"
    assert [f"U+{ord(ch):04X}" for ch in cf if not _hits_mid_word(ch)] == []


def test_every_non_format_default_ignorable_inside_a_word_still_hits():
    rest = _every_non_cf_ignorable()
    assert len(rest) > 4000  # E0000-E0FFF alone is 4096 minus its Cf members
    assert [f"U+{ord(ch):04X}" for ch in rest if not _hits_mid_word(ch)] == []


@pytest.mark.parametrize("code", [
    0x200E, 0x200F, 0x202A, 0x202B, 0x202C, 0x202D, 0x202E, 0x2066, 0x2067, 0x2068, 0x2069,
    0x2061, 0x2062, 0x2063, 0x2064, 0x034F, 0xFE00, 0xFE0F, 0xE0100, 0xE01EF,
    0xE0000, 0xE0001, 0xE0020, 0xE0041, 0xE007F,
], ids=lambda c: f"U+{c:04X}")
def test_bidi_marks_invisible_operators_and_tags_hit_in_words_names_and_paths(code):
    invisible = chr(code)
    assert _hits_mid_word(invisible)
    assert "fx-relative" in ids(gr.scan(RELATIVE[:1] + invisible + RELATIVE[1:] + " called", WITH_PROJECT))
    assert "fx-private-dir" in ids(gr.scan(f"see /srv/exa{invisible}mple-private/x", WITH_PROJECT))


def test_normalise_keeps_visible_text_untouched():
    text = "a b-c\td\né́ 中 א 1.5% x_y"
    assert gr.normalise(text)[0] == text


def test_every_code_point_the_normaliser_strips_is_refused_in_a_pattern():
    """The load guard and the normaliser share one predicate: whatever
    normalise() drops from a pattern, the guard names."""
    for ch in _every_cf_code_point() + _every_non_cf_ignorable():
        pattern = f"gloam{ch}wick"
        assert gr.normalise(pattern)[0] == "gloamwick"
        assert gr.invisible_code_point(pattern) == f"U+{ord(ch):04X} {unicodedata.name(ch, 'UNNAMED')}"


# ---- percent decoding, mapped back to the raw span ----------------------------


@pytest.mark.parametrize("text,entry_id", [
    ("file://%2Fsrv%2Fexample-private%2Fnotes", "fx-private-dir"),
    ("file://%2fsrv%2fexample-private%2fnotes", "fx-private-dir"),
    ("mail someone%40mail.example.test now", "fx-email-any"),
])
def test_a_percent_encoded_span_still_hits_at_its_raw_position(text, entry_id):
    hits = [h for h in gr.scan(text, WITH_PROJECT) if h.entry_id == entry_id]
    assert len(hits) == 1
    assert text[hits[0].start:hits[0].end] == hits[0].matched
    assert hits[0].col == hits[0].start + 1


def test_a_span_that_hits_raw_is_reported_once_not_twice():
    # %25 is a nested escape start: refused outright by its own rule, once
    assert ids(gr.scan(f"{CODENAME} at 100%25 and a\u200bb", WITH_PROJECT)) == ["fx-codename", "layered-encoding"]


def test_normalise_keeps_a_raw_offset_for_every_character():
    norm, starts, ends = gr.normalise("a%2Fb\u200bc%zz%4")
    assert norm == "a/bc%zz%4"
    assert len(starts) == len(ends) == len(norm)
    assert (starts[1], ends[1]) == (1, 4) and starts[3] == 6


# ---- an invisible inside a percent escape still decodes -----------------------

_INVISIBLES_FOR_ESCAPES = _every_cf_code_point() + [chr(c) for c in (0x034F, 0xFE0F, 0xE0100, 0x3164)]


def test_every_invisible_between_percent_and_either_hex_digit_still_hits():
    missed = []
    for ch in _INVISIBLES_FOR_ESCAPES:
        for text in (f"see %{ch}2Fsrv%2Fexample-private%2Fx", f"see %2{ch}Fsrv%2Fexample-private%2Fx",
                     f"see %2Fsrv%{ch}2Fexample-private%2Fx"):
            hits = gr.scan(text, _DIR_ONLY)
            if len(hits) != 1 or text[hits[0].start:hits[0].end] != hits[0].matched or hits[0].start != 4:
                missed.append(f"U+{ord(ch):04X} in {text!r}")
    assert missed == []


def test_an_invisible_inside_each_escape_still_hits():
    z = "\u200b"
    assert "fx-private-dir" in ids(gr.scan(f"path %{z}2Fsrv%{z}2Fexample-private%{z}2Fx", WITH_PROJECT))
    assert "fx-private-dir" in ids(gr.scan(f"x%2{z}Fsrv%2{z}Fexample-private%2{z}F", WITH_PROJECT))
    assert "fx-codename" in ids(gr.scan(f"x%{z}2F{CODENAME}", WITH_PROJECT))


def test_normalise_decodes_after_stripping_and_maps_through_both_passes():
    norm, starts, ends = gr.normalise("a%\u200b2Fb%2\u2060Fc")
    assert norm == "a/b/c"
    assert (starts[1], ends[1]) == (1, 5) and (starts[3], ends[3]) == (6, 10)
    assert len(starts) == len(ends) == len(norm)


# ---- C0 controls and DEL are stripped -------------------------------------------


@pytest.mark.parametrize("glue", ["\x00", "\x01", "\x1b", "\x7f", "\x0b", "%00", "%7F", "%1b", "\x00%7f"])
def test_a_control_or_del_inside_a_literal_still_hits_at_the_raw_span(glue):
    assert _handle_hits(f"the handle zorbl{glue}axq here\n") == [(1, 12, f"zorbl{glue}axq")]


@pytest.mark.parametrize("glue", ["\t", "\n", "\r", "%09", "%0A", "%0d"])
def test_tab_lf_and_cr_keep_their_semantics(glue):
    """Not stripped: a whitespace control still separates two words, so the
    glued literal does not hit."""
    assert "fx-handle" not in ids(gr.scan(f"zorbl{glue}axq\n", BASE))


def test_a_hit_after_a_stripped_control_keeps_its_line():
    hits = gr.scan("one\x00\ntwo\nzorbl\x1faxq\n", BASE)
    assert [(h.entry_id, h.line, h.col) for h in hits] == [("fx-handle", 3, 1)]


def test_a_pattern_holding_a_control_exits_2_naming_the_code_point(tmp_path, monkeypatch):
    body = ("version: 1\nentries:\n  - {id: ctl, category: identity, kind: literal, case_sensitive: false,"
            ' pattern: "gloam\\u0001wick", note: n}\n')
    error = refuses(tmp_path, put_list(tmp_path, monkeypatch, "project", body)).error
    assert "entry #1" in error and "U+0001" in error and "gloam" not in error and "ctl" not in error, error


# ---- C1 controls (U+0080-U+009F) are stripped like C0 ------------------------------


@pytest.mark.parametrize("glue", [
    "\x80", "\x85", "\x9f", "\x85\x00",          # raw (NEL is U+0085)
    "%80", "%85", "%9F", "%9f",                  # the Latin-1 byte as an escape
    "%C2%85", "%c2%80", "%C2%9F",                # the UTF-8 pair
])
def test_a_c1_control_inside_a_literal_still_hits_at_the_raw_span(glue):
    assert _handle_hits(f"the handle zorbl{glue}axq here\n") == [(1, 12, f"zorbl{glue}axq")]


@pytest.mark.parametrize("ch", [chr(c) for c in range(0x80, 0xA0)], ids=lambda c: f"U+{ord(c):04X}")
def test_every_c1_control_is_stripped(ch):
    assert nm.is_stripped(ch)
    assert nm.normalise(f"a{ch}b")[0] == "ab"


@pytest.mark.parametrize("text", ["a\xa0b", "a%A0b", "a%C2%A0b", "a%C2b", "a%C3%85b", "a%E2%80%8Bb",
                                  "a%F0%9F%98%80b"])
def test_what_is_not_a_c1_control_is_kept(text):
    """NBSP (U+00A0), a %C2 not followed by a C1 byte, and the continuation
    bytes of a percent-encoded multi-byte character are not dropped. With the
    reference decode on, the percent-encoded UTF-8 of a code point the strip
    stage drops (``%E2%80%8B``, a zero-width space) is dropped too; with it
    off every one is kept as written."""
    assert nm.normalise(text, decode_references=False)[0] == text
    assert nm.normalise(text)[0] == ("ab" if text == "a%E2%80%8Bb" else text)


@pytest.mark.parametrize("spelling", ["\\u0085", "\\x85", "\\x9F"])
def test_a_pattern_holding_a_c1_control_exits_2_naming_the_code_point(tmp_path, monkeypatch, spelling):
    body = ("version: 1\nentries:\n  - {id: c1, category: identity, kind: literal, case_sensitive: false,"
            f' pattern: "gloam{spelling}wick", note: n}}\n')
    error = refuses(tmp_path, put_list(tmp_path, monkeypatch, "project", body)).error
    code = "U+0085" if "85" in spelling else "U+009F"
    assert "c1" in error and code in error and "gloam" not in error, error


# ---- percent decoding repeats until stable, up to a bound -----------------------


@pytest.mark.parametrize("glue", ["%2500", "%257F", "%2585", "%25C2%2585", "%252500"])
def test_a_doubly_or_triply_encoded_control_still_hits_at_the_raw_span(glue):
    assert _handle_hits(f"the handle zorbl{glue}axq here\n") == [(1, 12, f"zorbl{glue}axq")]


def test_a_doubly_encoded_path_hits():
    hits = [h for h in gr.scan("see ?next=%252Fsrv%252Fexample-private%252Fx here\n", WITH_PROJECT)
            if h.entry_id == "fx-private-dir"]
    assert [(h.line, h.col, h.matched) for h in hits] == [(1, 11, "%252Fsrv%252Fexample-private%252F")]


def test_decoding_stops_at_the_bound():
    """Encoded four times is past MAX_DECODE_PASSES (3): declared residue."""
    assert nm.MAX_DECODE_PASSES == 3
    assert nm.normalise("a%25252500b")[0] == "a%00b"
    assert nm.normalise("a%252500b")[0] == "ab"


def test_repeated_decoding_maps_every_character_to_its_raw_span():
    text = "x%2541y"
    norm, starts, ends = nm.normalise(text)
    assert norm == "xAy"
    assert [text[s:e] for s, e in zip(starts, ends)] == ["x", "%2541", "y"]


# ---- one grammar per concept -------------------------------------------------------


def test_the_numeric_reference_grammar_has_one_copy():
    assert ei._NUMERIC_SHAPE is eu.NUMERIC and ei._NUMERIC_PARTS is eu.NUMERIC
    assert eu.NUMERIC_BODY in nm._CHAR_REF.pattern
    assert eu.NUMERIC_BODY in ei._STRICT_SHAPE.pattern and eu.NUMERIC_BODY in ei._COMPLETED.pattern


def test_the_percent_escape_grammar_has_one_copy():
    assert ei._ESCAPE is eu.ESCAPE
    assert not hasattr(nm, "_HEX")
    assert [nm._escape_at("a%2fb%g1%", i) for i in range(9)] == [None, 0x2F, None, None, None, None, None, None, None]


def test_the_two_percent_engines_differ_only_on_a_byte_that_is_not_utf8():
    """Two decode engines on purpose, sharing one byte reader and one UTF-8
    step: the whole-layer decode falls back to Latin-1, the unwrap layer keeps
    such a byte as written."""
    chars = [(c, i, i + 1, "") for i, c in enumerate("%C3x%C3%A9")]
    whole = "".join(c[0] for c in ei._percent_pass(chars)[0])
    unwrap = "".join(v for v, *_x in eu.decode_layer("%C3x%C3%A9", nm.is_stripped))
    assert whole == "Ãxé"
    assert unwrap == "%C3xé"
    assert eu.utf8_at([0xC3], 0) is None and eu.utf8_at([0xC3, 0xA9], 0) == ("é", 2)


def test_the_two_lookalike_tables_share_only_the_fullwidth_solidus():
    assert nm.SLASH_LOOKALIKES & le.LOOKALIKES == {"／"}


# ---- decoded states are read through the normal readings ---------------------------


@pytest.mark.parametrize("text", ["TZ=Placeholdia&amp&#59;#x2215;New_Town",
                                  "TZ=Placeholdia&amp&#59;#8260;New_Town",
                                  "TZ=Placeholdia&amp&#x3B;#x2215;New_Town"])
def test_a_strict_path_to_a_lookalike_slash_hits_a_rule_that_needs_a_slash(text):
    assert "fx-zone-name" in ids(gr.scan(text, BASE))


def test_a_percent_encoded_bsol_reference_before_a_slash_reads_as_a_slash():
    text = "Placeholdia%2526bsol%253B/New_Town"  # three percent passes leave &bsol;/ for the last one
    assert nm._backslash_at("&bsol;/", 0, True) == 6
    assert nm.normalise(text)[0] == "Placeholdia/New_Town"
    assert "Placeholdia/New_Town" in {r[0] for r in nm.readings(text)}


# ---- an encoded ';' is refused only when it completes a real reference --------------


@pytest.mark.parametrize("text", ["a&b%3Bc", "?x=1&y%3B2", "a&b&#59;c", "q=1&zz%3b", "&foo&#x3B;bar"])
def test_an_encoded_semicolon_completing_no_real_reference_is_clean(text):
    assert gr.scan(text, BASE) == []


@pytest.mark.parametrize("text", ["&amp&#59;shy;", "&amp&#59;sol;", "&amp&#59;#8203;", "&amp&#59;#47;",
                                  "&amp&#59;zwj;", "&AMP&#59;shy;", "&amp%3Bshy;", "&#38%3Bshy%3B",
                                  "x &lt%3B y", "x &#65%3B y", "x &#x41&#59; y", "x &Sol&semi; y"])
def test_an_encoded_semicolon_completing_a_real_reference_still_refuses(text):
    assert "layered-encoding" in ids(gr.scan(text, BASE))


@pytest.mark.parametrize("code", range(0x80, 0xA0), ids=lambda c: f"{c:#x}")
def test_a_c1_numeric_reference_stays_refused(code):
    """Decoders disagree on the C1 numeric references, so they stay refused."""
    for text in (f"x &#{code}; y", f"x &#x{code:x}; y", f"x &#X{code:X}; y"):
        assert "encoded-invisible" in ids(gr.scan(text, BASE)), text


def test_an_encoded_hash_stays_refused():
    assert gr.scan("x %23 y", BASE)


def test_the_declared_residue_is_what_the_code_does():
    """A rule that takes '/' then a digit as no boundary: the plain shape is
    clean by design, an invisible spelled as percent-encoded UTF-8 cannot turn
    the refused spelling clean, and escape syntaxes no Markdown renderer
    decodes (JS ``%u``, CSS ``\\2F``) are declared residue."""
    assert gr.scan("x 1234567/1 y", BASE) == []
    assert {"fx-record-number", "encoded-invisible"} <= set(ids(gr.scan("x 123%C2%AD4567%2F1 y", BASE)))
    assert gr.scan("x 123%u00AD4567%2F1 y", BASE) == []
    assert gr.scan("TZ Placeholdia\\2F New_Town here", BASE) == []
