"""The percent and character-reference readings of the normaliser.

The principle: inserting an invisible, in ANY encoding, into a string must
never turn a refused string clean, and no decode may narrow a rule.

- The ``%XX`` decode is a switch (``decode_percent``) and its OFF readings
  join the union: a percent-encoded slash beside id digits with an invisible
  inside them (``123<SHY>4567%2F1``) decodes to the ``/`` the id rule stops at
  in every reading that decodes it.
- A backslash written as a reference (``&#92;``, ``&bsol;``) before a slash is
  read as the backslash escape it renders as.
- A reference to a code point the strip stage drops (``&#8203;``, ``&shy;``)
  is dropped, as is its percent-encoded UTF-8.
- A :data:`~coleoid_publishing.grep.normaliser.HIDDEN` reading drops only the
  percent spellings of a stripped code point (or a look-alike) and keeps every
  other ``%XX`` as written; its readings are ADDED.
- A lone ``%AD`` (the soft hyphen's Latin-1 byte) stays as written in every
  base reading, so it still ends a digit run; the reading that drops it is an
  added one beside them.

Every vector is invented (see ``tests/_grep_readings_shared.py``).
"""

from __future__ import annotations

import html.entities
import itertools
import re

import pytest

from coleoid_publishing.grep import encoded_invisible as ei
from coleoid_publishing.grep import normaliser as nm
from coleoid_publishing.grep import runner as gr
from tests._grep_readings_shared import (
    AREAS, CORPUS, ID, NUL, SHAPES, SHY, STRIPPED, T1_VECTORS, VT, area_hits, clear_search_cache, ids,
    load_fake_lists,
)

#: the percent spellings of a slash: one pass, lowercase, two passes, three
PERCENT_SLASHES = ("%2F", "%2f", "%252F", "%25252F")


@pytest.fixture(scope="module")
def lists():
    return load_fake_lists()


@pytest.fixture(autouse=True)
def _fresh_search():
    clear_search_cache()
    yield
    clear_search_cache()


def _numeric_refs(ch: str) -> list[str]:
    code = ord(ch)
    return [f"&#{code};", f"&#{code:07d};", f"&#x{code:X};", f"&#x{code:x};", f"&#X{code:04X};"]


def _named_refs(ch: str) -> list[str]:
    """Every table name for ``ch``, as written with ";", in three cases."""
    names = {k.rstrip(";") for k, v in html.entities.html5.items() if v == ch}
    return sorted({f"&{c};" for n in names for c in (n, n.lower(), n.upper())})


# ---------------------------------------------------------------------------
# the percent decode is a switch; its off readings join the union


@pytest.mark.parametrize("text", [
    f"123{SHY}4567%2F1", f"123{NUL}4567%2F8", f"123{VT}4567%252F8",
    f"Record 123{SHY}4567%2F1 filed.",
])
def test_digits_split_by_an_invisible_before_a_percent_slash_are_refused(lists, text) -> None:
    hits = [h for h in gr.scan(text, lists) if h.entry_id == ID]
    assert hits and all(text[h.start:h.end] == h.matched for h in hits), text


@pytest.mark.parametrize("inv", STRIPPED)
@pytest.mark.parametrize("pct", PERCENT_SLASHES)
def test_digits_before_a_percent_slash_are_refused(lists, inv, pct) -> None:
    assert ID in ids(f"x 123{inv}4567{pct}8 y", lists), (inv, pct)
    # after one, the rule reads a path segment, as after a real slash (its design)
    assert (ID in ids(f"x 8{pct}123{inv}4567 y", lists)) == (ID in ids(f"x 8/123{inv}4567 y", lists))


def test_every_combination_of_the_four_switches_is_scanned() -> None:
    # the 16 on/off combinations first, then the decode_percent=HIDDEN ones after them
    assert set(nm.READINGS[:16]) == set(itertools.product((True, False), repeat=4))
    assert len(nm.READINGS) == len(set(nm.READINGS)) == 24
    # the slash readings first, unchanged: no reference decode, percent decode on
    assert nm.READINGS[:4] == tuple((*s, False, True) for s in nm.SLASH_READINGS)


def test_each_switch_turns_off_only_its_own_decode() -> None:
    text = "a%2Fb&#8203;c&#92;d"
    assert nm.normalise(text)[0] == "a/bc\\d"
    assert nm.normalise(text, decode_percent=False)[0] == "a%2Fbc\\d"
    assert nm.normalise(text, decode_references=False)[0] == "a/b&#8203;c&#92;d"
    assert nm.normalise(text, decode_references=False, decode_percent=True) == nm.normalise(
        text, decode_references=False)


def _percent_off_ids(text: str, lists) -> set[str]:
    """The ids a reading with the percent decode OFF refuses ``text`` for, in
    each slash reading and both whitespace-control readings. Built by
    switching the module's own ``%XX`` reader off, an independent model."""
    saved = nm._escape_at
    nm._escape_at = lambda *_a: None
    try:
        found = set()
        for spaced in (False, True):
            for fold, slashes in nm.SLASH_READINGS:
                norm = nm.normalise(text, spaced=spaced, fold=fold, decode_slashes=slashes)[0]
                found |= {f[0] for f in gr._scan_one(norm, lists)}
        return found
    finally:
        nm._escape_at = saved


#: the sweep's slash spellings: real, escaped, referenced, percent forms
SWEEP_SLASHES = ("/", "\\/", "&#47;", "&#x2F;", "&sol;", "\u2215", *PERCENT_SLASHES, "%5C%2F", "%26%2347%3B")


def test_no_reading_with_the_percent_decode_off_is_narrowed(lists) -> None:
    """Over the id and Area/Place shapes with each slash spelling, on both
    sides, with each stripped code point inside: every entry a percent-off
    reading refuses a string for is refused by the grep."""
    narrowed, count = [], 0
    shapes = ("123{i}4567{s}8", "8{s}123{i}4567", "123{i}4567{s}", "{s}123{i}4567",
              "Exa{i}mple{s}Sampleton", "Zorb{i}land{s}Sampleton", "Quuxia{s}Sam{i}pleton", "Z{i}Q{s}Sampleton")
    for shape, slash, inv in itertools.product(shapes, SWEEP_SLASHES, STRIPPED + ("%00", "%C2%AD")):
        text = "x " + shape.format(i=inv, s=slash) + " y"
        count += 1
        lost = _percent_off_ids(text, lists) - ids(text, lists)
        if lost:
            narrowed.append((repr(text), sorted(lost)))
    assert count > 1000
    assert not narrowed, f"{len(narrowed)} narrowed, first: {narrowed[:10]}"


# ---------------------------------------------------------------------------
# a backslash written as a reference is a backslash


BACKSLASH_REFS = (*_numeric_refs("\\"), *_named_refs("\\"))


def test_the_backslash_names_are_derived_from_the_table() -> None:
    names = {k for k, v in html.entities.html5.items() if v == "\\"}
    assert names <= nm.OTHER_REFERENCE_NAMES
    assert "bsol;" in names  # the floor (&Backslash; is U+2216, set minus, not a backslash)


@pytest.mark.parametrize("ref", BACKSLASH_REFS)
def test_a_referenced_backslash_before_a_slash_is_refused(lists, ref) -> None:
    for run in (f"{ref}/", f"\\{ref}/", f"{ref}\\/", f"{ref}{ref}/", f"{ref}&#47;", f"{ref}&#x2F;"):
        for prefix in (*AREAS, "zq"):
            text = f"TZ={prefix}{run}Sampleton\n"
            hits = area_hits(text, lists)
            assert len(hits) == 1 and ref in hits[0].matched, text


@pytest.mark.parametrize("text", ["Zorbland&#92;/Sampleton", "Zorbland&bsol;/Sampleton"])
def test_a_reference_backslash_escape_before_a_slash_is_refused(lists, text) -> None:
    assert len(area_hits(text, lists)) == 1


def test_a_referenced_backslash_alone_is_read_as_one() -> None:
    assert nm.normalise("C:&#92;dir&bsol;file")[0] == "C:\\dir\\file"
    assert nm.normalise("C:&#92;dir", decode_references=False)[0] == "C:&#92;dir"


# ---------------------------------------------------------------------------
# a referenced or percent-encoded stripped code point is dropped


def _encoded(ch: str) -> list[str]:
    """``ch`` as each numeric reference, each table name and its
    percent-encoded UTF-8 when that is more than one byte."""
    out = [*_numeric_refs(ch), *_named_refs(ch)]
    data = ch.encode("utf-8")
    if len(data) > 1:
        out.append("".join(f"%{b:02X}" for b in data))
    return out


def test_the_invisible_names_are_derived_from_the_table() -> None:
    names = {k for k, v in html.entities.html5.items() if len(v) == 1 and nm.is_stripped(v)}
    assert names <= nm.OTHER_REFERENCE_NAMES
    assert {"shy;", "ZeroWidthSpace;", "zwj;", "zwnj;", "lrm;", "rlm;"} <= names  # the floor


@pytest.mark.parametrize("ch", STRIPPED)
def test_a_referenced_invisible_beside_a_slash_is_refused(lists, ch) -> None:
    missed = []
    for enc in _encoded(ch):
        for slash in ("/", "&#x2F;", "&sol;", "\\/"):
            for prefix in ("Zorbland", "Quuxia", "ZQ", "zq"):
                for shape in (f"{prefix}{enc}{slash}Sampleton", f"{prefix}{slash}{enc}Sampleton",
                              f"{prefix[:1]}{enc}{prefix[1:]}{slash}Sampleton", f"{prefix}{slash}Sample{enc}ton"):
                    text = f"TZ={shape}\n"
                    if not area_hits(text, lists):  # a whitespace control reads two ways: two spans
                        missed.append(text)
    assert not missed, missed[:5]


@pytest.mark.parametrize("text", ["Zorbland&#x2F;&#8203;Sampleton", "Zorbland&#8203;&#x2F;Sampleton",
                                  "Zorbland/&ZeroWidthSpace;Sampleton", "Zorbland/%E2%80%8BSampleton"])
def test_an_encoded_invisible_beside_a_slash_is_refused(lists, text) -> None:
    assert len(area_hits(text, lists)) == 1


@pytest.mark.parametrize("ch", STRIPPED)
def test_digits_split_by_a_referenced_invisible_are_refused(lists, ch) -> None:
    for enc in _encoded(ch):
        assert ID in ids(f"x 123{enc}4567 y", lists), enc


# ---------------------------------------------------------------------------
# the HIDDEN reading: every encoding of an invisible, before every slash


def _percent(ch: str, depth: int) -> list[str]:
    """``ch``'s percent spellings with ``depth`` extra ``25`` per escape: its
    UTF-8 bytes and, for a C1 control, its lone Latin-1 byte."""
    pre = "%" + "25" * depth
    spellings = ["".join(f"{pre}{b:02X}" for b in ch.encode("utf-8"))]
    if 0x80 <= ord(ch) <= 0x9F:
        spellings.append(f"{pre}{ord(ch):02X}")
    return spellings


def _encodings(ch: str) -> list[str]:
    """``ch`` raw, as a decimal, hex and named reference, percent-encoded and
    double-percent-encoded."""
    code = ord(ch)
    names = sorted(k for k, v in html.entities.html5.items() if v == ch and k.endswith(";"))
    return [ch, f"&#{code};", f"&#x{code:X};", *(f"&{n}" for n in names[:1]), *_percent(ch, 0), *_percent(ch, 1)]


#: every spelling of the slash after the digits: raw, escaped, referenced
#: (decimal, hex, named), percent (both cases), double and triple percent, a
#: look-alike raw, referenced and percent-encoded
SLASHES = ("/", "\\/", "&#47;", "&#x2F;", "&sol;", "%2F", "%2f", "%252F", "%25252F",
           "\u2215", "&#x2215;", "%E2%88%95")


def test_no_invisible_in_any_encoding_turns_a_refused_string_clean(lists) -> None:
    """For every stripped class x every encoding of it x every slash spelling
    x every shape: every entry the string WITHOUT the invisible is refused
    for, the string WITH it is refused for too."""
    lost, count, refused = [], 0, 0
    for shape, slash in itertools.product(SHAPES, SLASHES):
        bare = ids(shape.format(i="", s=slash), lists)
        refused += bool(bare)
        for ch in STRIPPED:
            for enc in _encodings(ch):
                count += 1
                text = shape.format(i=enc, s=slash)
                missing = bare - ids(text, lists)
                if missing:
                    lost.append((text, sorted(missing)))
    assert count > 5000 and refused > len(SHAPES) * len(SLASHES) // 2  # the bare strings are mostly refused
    assert not lost, f"{len(lost)} turned clean, first: {lost[:10]}"


@pytest.mark.parametrize("text", [
    "123%C2%AD4567%2F1", "12345%E2%80%8B67%2F1", "123%0B4567%2F1", "123%E2%81%A04567%2F8",
    "123%EF%BB%BF4567%2F8", "123%E2%80%8B4567%252F1", "x 123%C2%AD4567%2F12 y",
])
def test_a_percent_encoded_invisible_in_the_digits_is_refused(lists, text) -> None:
    hits = [h for h in gr.scan(text, lists) if h.entry_id == ID]
    assert hits and all(text[h.start:h.end] == h.matched for h in hits), text


def test_the_hidden_reading_drops_only_encoded_invisibles() -> None:
    text = "123%C2%AD45%25E2%2580%258B67%2F1&#8203;%41"
    assert nm.normalise(text, decode_percent=nm.HIDDEN)[0] == "1234567%2F1%41"
    assert nm.normalise(text, decode_percent=nm.HIDDEN, decode_references=False)[0] == "1234567%2F1&#8203;%41"
    # a percent-encoded look-alike is a slash there only with the escape decode, like the other readings
    assert nm.normalise("a%E2%88%95b", decode_percent=nm.HIDDEN)[0] == "a/b"
    assert nm.normalise("a%E2%88%95b", decode_percent=nm.HIDDEN, decode_slashes=False)[0] == "a\u2215b"


def test_the_hidden_readings_are_added_after_the_sixteen() -> None:
    """The hidden readings are added; the sixteen on/off readings are the
    same switches in the same order (a decode only ADDS a reading)."""
    assert nm.READINGS[:16] == tuple(
        (*s, references, percent)
        for percent, references in itertools.product((True, False), (False, True))
        for s in nm.SLASH_READINGS)
    assert set(nm.READINGS[16:]) == {(*s, references, nm.HIDDEN)
                                     for s in nm.SLASH_READINGS for references in (False, True)}


# ---------------------------------------------------------------------------
# a reference backslash inside a backslash run, at the decode pass limit

PASS_LIMIT_VECTOR = "Zorbland%2526bsol%253B/Sampleton"


def test_a_reference_backslash_in_a_run_at_the_pass_limit_is_refused(lists) -> None:
    """``%2526bsol%253B`` decodes to ``&bsol;`` only in the last pass, where
    only the run reader (``_backslash_at``'s reference branch) reads it with
    the ``/`` after it as an escaped slash."""
    text = PASS_LIMIT_VECTOR
    hits = [h for h in gr.scan(text, lists) if h.matched == text]
    assert hits, gr.scan(text, lists)
    assert nm._backslash_at("&bsol;/", 0, True) == len("&bsol;")
    assert nm._backslash_at("&#92;/", 0, True) == len("&#92;")
    assert nm._backslash_at("&bsol;/", 0, False) is None


def test_the_pass_limit_vector_needs_the_run_reader(lists, monkeypatch) -> None:
    """With the run reader's reference branch a no-op the vector is clean: no
    other reading refuses it, so the pin above is not vacuous. (The
    layered-encoding rule refuses its nested ``%2526`` outright, and the
    decode search reads its decoded state through the backslash-run reading
    too; both are disabled here so the mutant still shows.)"""
    monkeypatch.setattr(nm, "_backslash_at", lambda text, i, references: 1 if text[i] == "\\" else None)
    monkeypatch.setattr(ei, "layered_spans", lambda *_a: [])
    monkeypatch.setattr(ei, "decoded_readings", lambda *_a: [])
    assert not gr.scan(PASS_LIMIT_VECTOR, lists)


def test_the_percent_invisible_vector_needs_the_hidden_reading(lists, monkeypatch) -> None:
    """The unwrap reading reads it too, so both are switched off for the mutant."""
    monkeypatch.setattr(nm, "_hidden_escape_at", lambda *_a: None)
    monkeypatch.setattr(nm, "unwrap_hidden", lambda *_a: None)
    assert ID not in ids("123%C2%AD4567%2F1", lists)


def test_the_skips_never_drop_a_distinct_reading() -> None:
    """readings() yields every distinct text of normalise() over READINGS:
    its skips (no %, no &, no hidden escape after the percent-off decode)
    only drop a reading identical to one it yields."""
    lost = []
    pieces = ("123", "4567", "%2F", "%C2%AD", "%25C2%25AD", "%0B", "%85", "%C3%85", "&#8203;", "&bsol;", "\\",
              "/", "\u200b", "%C&shy;2%AD", "%&#8203;E2%80%8B", "%E2%88%95", "%41", "x")
    for a, b, c in itertools.product(pieces, repeat=3):
        text = a + b + c
        for spaced in (False, True):
            got = {r[0] for r in nm.readings(text, spaced=spaced)}
            full = {nm.normalise(text, spaced=spaced, fold=f, decode_slashes=s, decode_references=r,
                                 decode_percent=p)[0] for f, s, r, p in nm.READINGS}
            if full - got - {text}:
                lost.append((text, spaced, full - got - {text}))
    assert not lost, lost[:5]


# ---------------------------------------------------------------------------
# a lone soft-hyphen byte still ends a digit run in every base reading

#: an id named only by dropping the lone %AD in a percent-on reading (a
#: composed ZWSP before 67890 stays partly encoded there)
LONE_BYTE_AFTER_TOKEN = "id%3D12345&#X&#0048;0&#0050;0&#48;%42;67890%AD1"
#: the id digits fused with the digits after the byte, past ten
FUSED = re.compile(r"12345678901|12345678912")


@pytest.mark.parametrize("text", T1_VECTORS)
def test_a_lone_soft_hyphen_byte_after_the_longest_id_is_refused(lists, text) -> None:
    assert ID in ids(text, lists), text


def test_only_the_added_readings_drop_a_lone_soft_hyphen_byte() -> None:
    """Every reading of READINGS (both whitespace readings) keeps a lone %AD
    as written, so the digits never fuse; only the ADDED readings (the
    unwrap, and the lone-byte reading kept beside the base ones) drop it."""
    for text in T1_VECTORS:
        for spaced, (fold, slashes, refs, percent) in itertools.product((False, True), nm.READINGS):
            norm = nm.normalise(text, spaced=spaced, fold=fold, decode_slashes=slashes,
                                decode_references=refs, decode_percent=percent)[0]
            assert not FUSED.search(norm), (text, spaced, fold, slashes, refs, percent)
        assert any(FUSED.search(r[0]) for r in nm.readings(text)), text
        assert FUSED.search(nm.normalise(text, lone_latin1=True)[0]), text  # the added reading, still scanned


def test_the_lone_byte_reading_is_kept_beside_the_base_ones(lists) -> None:
    """A refusal that comes from dropping a lone %AD in the percent-on
    reading (an invisible token earlier in the same id) still names the id."""
    text = LONE_BYTE_AFTER_TOKEN
    assert ID in ids(text, lists)
    assert any(FUSED.search(r[0]) or "678901" in r[0] for r in nm.readings(text))


def test_a_visible_latin_1_byte_still_ends_the_digit_run(lists) -> None:
    """A lone byte the strip stage keeps (or the soft hyphen's) ends the id
    in some reading."""
    for text in CORPUS:
        level_byte = int(text[-4:-2] if text.endswith("12") else text[-3:-1], 16)
        if level_byte >= 0xA0:
            assert ID in ids(text, lists), text
