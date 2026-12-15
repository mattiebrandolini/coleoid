"""The slash readings: look-alike slashes, render-layer slash escapes and the
named references that spell a slash, and the union of readings that keeps
either from narrowing a rule.

- A slash look-alike (division, fraction or fullwidth slash, big solidus, and
  every other single-stroke slash) is read as ``/``, one code point for one,
  so every rule that needs a slash sees one.
- A Markdown or JSON backslash-escaped slash and an HTML character reference
  to a slash (or to a look-alike) are read as ``/``, and the ``/`` maps back
  to the whole raw escape.
- The named references are DERIVED from the WHATWG entity table, never a
  hand list.
- A rule that takes ``/`` as its boundary can stop matching once a
  look-alike or an escape is read as ``/``; the grep scans every on/off
  combination of the two readings and refuses on the union, so a reading only
  ever adds hits.

Every vector is invented (see ``tests/_grep_readings_shared.py``).
"""

from __future__ import annotations

import html.entities
import itertools
import sys
import unicodedata

import pytest

from coleoid_publishing.grep import normaliser as nm
from coleoid_publishing.grep import runner as gr
from tests._grep_readings_shared import (
    AREA, AREAS, ESCAPES, ID, OPEN_HEX, ZWSP, area_hits, clear_search_cache, ids, load_fake_lists,
)

#: four common look-alikes: division slash, fraction slash, fullwidth solidus, big solidus
NAMED = ("\u2215", "\u2044", "\uff0f", "\u29f8")
#: code points whose Unicode name says slash or solidus but which are NOT read
#: as one slash, each with why
NOT_A_SLASH = {
    "/": "the slash itself",
    "\u20eb": "a double overlay, read as //",
    "\u2298": "a slash inside a circle",
    "\u233f": "an APL symbol, a slash with a bar",
    "\u2341": "an APL symbol, a slash inside a box",
    "\u27c9": "a superset sign",
    "\u29c4": "a slash inside a square",
    "\u29c5": "a reverse slash inside a square",
    "\u2a0f": "an integral sign",
    "\u2afb": "a triple slash",
    "\u2afd": "a double slash",
    "\ua718": "a modifier letter",
    "\U0001d194": "a musical sign", "\U0001d195": "a musical sign",
    "\U0001d199": "a musical sign", "\U0001d1a9": "a musical sign",
    "\U0001f10d": "a zero with a slash",
    "\U000e002f": "an invisible tag (the normaliser strips it)",
}
LOOKALIKES = tuple(sorted(nm.SLASH_LOOKALIKES))
#: every slash encoding: a real slash, each escape, each look-alike, and the
#: percent forms (one and two passes)
ENCODINGS = ("/", *ESCAPES, *LOOKALIKES, "%2F", "%5C%2F", "%5C/", "%26%2347%3B", "%252F")
#: one or more of each class of code point the normaliser strips and an
#: escape that decodes to one
INVISIBLES = ("\u200b", "\u00ad", "\ufeff", "\u2060", "\u200e", "\U000e0041", "\u034f", "\ufe0f",
              "\u3164", "\x00", "\x01", "\x7f", "\x80", "\x85", "\x0b", "\x0c", "%00", "%C2%80")
#: one vector per regex entry of the fictional base list (literal and word
#: entries use their own pattern text); each hits its entry when written plainly
REGEX_VECTORS = {
    "fake-area-place": "Zorbland/Sampleton",
    "fake-id-number": "1234567",
    "fake-home-path": "~/zorbdir",
}

#: every table name whose value is "/" or a look-alike, derived as the code must
TABLE_NAMES = sorted(k for k, v in html.entities.html5.items() if v == "/" or v in nm.SLASH_LOOKALIKES)
#: each name as a reference ending in ";", in the cases a page may write it
NAMED_REFS = sorted({f"&{c};" for k in TABLE_NAMES
                     for c in (k.rstrip(";"), k.rstrip(";").lower(), k.rstrip(";").upper(),
                               k.rstrip(";").title())})


@pytest.fixture(scope="module")
def lists():
    return load_fake_lists()


@pytest.fixture(autouse=True)
def _fresh_search():
    clear_search_cache()
    yield
    clear_search_cache()


def _reads_as_slash_before(esc: str, follower: str) -> bool:
    return not (esc == OPEN_HEX and follower in "0123456789abcdefABCDEF")


def _refused_with_raw(text: str, ref: str, lists) -> bool:
    hits = area_hits(text, lists)
    return len(hits) == 1 and ref in hits[0].matched


# ---------------------------------------------------------------------------
# slash look-alikes


def test_the_common_look_alikes_are_slashes() -> None:
    assert set(NAMED) <= nm.SLASH_LOOKALIKES


@pytest.mark.parametrize("spaced", [False, True])
def test_each_look_alike_is_read_as_a_slash_one_for_one(spaced) -> None:
    for ch in LOOKALIKES:
        norm, starts, ends = nm.normalise(f"ab{ch}cd", spaced=spaced)
        assert norm == "ab/cd", f"U+{ord(ch):04X}"
        assert starts == [0, 1, 2, 3, 4] and ends == [1, 2, 3, 4, 5]


def test_every_single_stroke_slash_unicode_names_is_read_as_one() -> None:
    """Every code point whose name says SLASH or SOLIDUS (not reverse) is read
    as a slash, or is named in NOT_A_SLASH with why."""
    unread = []
    for code in range(sys.maxunicode + 1):
        name = unicodedata.name(chr(code), "")
        if ("SLASH" in name or "SOLIDUS" in name) and "REVERSE" not in name and "BACKSLASH" not in name:
            if chr(code) not in nm.SLASH_LOOKALIKES and chr(code) not in NOT_A_SLASH:
                unread.append(f"U+{code:04X} {name}")
    assert not unread, unread
    assert not nm.SLASH_LOOKALIKES & set(NOT_A_SLASH)


@pytest.mark.parametrize("prefix", AREAS)
def test_an_area_place_written_with_each_look_alike_hits_once(lists, prefix) -> None:
    missed = []
    for ch in LOOKALIKES:
        for text in (f"The clock runs on {prefix}{ch}Exampleville time.\n", f"TZ={prefix}{ch}Example_Town\n",
                     f"({prefix}{ch}Example_Region{ch}Example_Town)\n"):
            hits = area_hits(text, lists)
            if len(hits) != 1 or ch not in hits[0].matched:  # the hit maps back to the raw look-alike
                missed.append((f"U+{ord(ch):04X}", text))
    assert not missed, missed[:5]


def test_a_look_alike_beside_an_invisible_or_an_escape_still_hits(lists) -> None:
    assert len(area_hits("TZ=Quuxia\u200b\u2215Exampleville\n", lists)) == 1
    assert len(area_hits("TZ=Quuxia\u2044\u200bExampleville\n", lists)) == 1
    assert len(area_hits("TZ=Zorbland\uff0f%45xampleville\n", lists)) == 1


@pytest.mark.parametrize("text", [
    "A ratio of 3\u22154 and the either\u2044or choice.\n",
    "Pick one and\uff0for the other.\n",
    "Config lives under etc\u29f8 on most systems, as in etc\u2215hosts.\n",
    "An us\u2215them framing.\n",
])
def test_ordinary_words_around_a_look_alike_stay_clean(lists, text) -> None:
    assert area_hits(text, lists) == []


# ---------------------------------------------------------------------------
# render-layer slash escapes


@pytest.mark.parametrize("spaced", [False, True])
@pytest.mark.parametrize("esc", ESCAPES)
def test_each_escape_is_read_as_one_slash_mapped_to_the_whole_escape(esc, spaced) -> None:
    norm, starts, ends = nm.normalise(f"ab{esc}yz", spaced=spaced)
    assert norm == "ab/yz"
    assert starts[2] == 2 and ends[2] == 2 + len(esc)
    assert starts[3] == 2 + len(esc)


@pytest.mark.parametrize("esc", [e for e in ESCAPES if e != OPEN_HEX])
@pytest.mark.parametrize("prefix", AREAS + ("zorbland", "QUUXIA", "zQ"))
def test_every_area_place_written_with_each_escape_is_refused(lists, prefix, esc) -> None:
    missed = []
    for text in (f"The clock runs on {prefix}{esc}Exampleville time.\n", f"TZ={prefix}{esc}Example_Town\n",
                 f"`{prefix}{esc}Exampleville`\n", f"({prefix}{esc}Example_Region{esc}Example_Town)\n",
                 f"on {prefix.lower()}{esc}exampleville time.\n"):
        hits = area_hits(text, lists)
        if len(hits) != 1 or esc not in hits[0].matched:  # the hit maps back to the raw escape
            missed.append(text)
    assert not missed, missed[:5]


@pytest.mark.parametrize("prefix", AREAS)
def test_an_open_hex_reference_is_a_slash_unless_a_hex_digit_follows(lists, prefix) -> None:
    assert len(area_hits(f"TZ={prefix}{OPEN_HEX}Sampleville\n", lists)) == 1
    assert nm.normalise(f"{prefix}{OPEN_HEX}Example")[0] == f"{prefix}{OPEN_HEX}Example"  # U+2FE, as a browser reads it


def test_every_place_after_each_escape_hits_unless_an_open_hex_swallows_it(lists) -> None:
    missed = []
    for esc in ESCAPES:
        for place in ("Sampleton", "Exampleville", "example_town", "Bravo", "dune"):
            if not _reads_as_slash_before(esc, place[0]):
                continue
            text = f"on Zorbland{esc}{place} time.\n"
            if len(area_hits(text, lists)) != 1:
                missed.append(text)
    assert not missed, missed[:5]


def test_the_escapes_compose_with_percent_escapes_and_invisibles(lists) -> None:
    assert nm.normalise("ab%26%2347%3Byz")[0] == "ab/yz"  # a percent-encoded reference
    assert nm.normalise("ab%5C/yz")[0] == "ab/yz"  # a percent-encoded backslash
    assert nm.normalise("ab&#4\u200b7;yz")[0] == "ab/yz"  # an invisible inside the reference
    assert nm.normalise("ab\\\u200b/yz")[0] == "ab/yz"
    assert nm.normalise("ab\\\u2215yz")[0] == "ab/yz"  # a backslash before a look-alike
    assert len(area_hits("TZ=Zorbland%26%23x2F%3BExampleville\n", lists)) == 1


@pytest.mark.parametrize("text", [
    "x&amp;#47;y",  # a rendered page shows the text "&#47;", not a slash
    "x&sol y", "x&#46;y", "x&#4x", "x&#;y", "x&#x;y", "x&#99999999999999999999;y",
    "x&#x2Fcd",  # hex digits run on, as a browser reads them: U+2FCD, not a slash
    "a\\b and c\\",
])
def test_what_is_not_a_slash_escape_stays_as_written(text) -> None:
    norm = nm.normalise(text)[0]
    assert norm.count("/") == text.count("/"), norm


@pytest.mark.parametrize("text", [
    "Pick one and\\/or the other; either&#47;or; a ratio of 3&#47;4.\n",
    "The input&sol;output split stays simple, client&#x2F;server too.\n",
    "Config lives under etc&#47; on most systems, as in etc\\/hosts.\n",
    "An us&#47;them framing, or Us\\/Them as a title.\n",
    "A path segment &#47;12&#47; and a date 12&#47;25&#47;2026.\n",
])
def test_ordinary_words_around_an_escaped_slash_stay_clean(lists, text) -> None:
    assert area_hits(text, lists) == []


def test_a_rule_that_needs_a_slash_sees_the_decoded_one(lists) -> None:
    found = ids("See ~&#47;zorbdir and \\/srv\\/zorbq-private\\/x.\n", lists)
    assert {"fake-home-path", "fake-private-dir"} <= found


def test_a_rule_that_takes_a_slash_as_its_boundary_is_never_narrowed(lists) -> None:
    """The id rule treats a "/" next to the digits as a path, so the fold or
    the decode alone would narrow it when an invisible also sits in the
    digits; the grep scans the readings without them too and refuses on the
    union. A real "/" stays clean: that is the rule's design."""
    assert ID in ids("ID \u22151234567 here\n", lists)
    assert ID in ids("ID &#47;1234567 here\n", lists)
    assert ID in ids("ID \u221512\u200b34567 here\n", lists)
    assert ID in ids("ID &#47;12\u200b34567 here\n", lists)
    assert ID not in ids("ID /12\u200b34567 here\n", lists)  # a real slash: by design


# ---------------------------------------------------------------------------
# the named references, derived from the entity table


def test_the_derived_set_holds_the_known_slash_names() -> None:
    assert {n.rstrip(";") for n in nm.SLASH_REFERENCE_NAMES} >= {"sol", "frasl", "dsol", "caret"}


def test_the_named_set_is_the_entity_table_filtered_by_the_slash_set() -> None:
    assert sorted(nm.SLASH_REFERENCE_NAMES) == TABLE_NAMES


@pytest.mark.parametrize("ref", NAMED_REFS)
def test_each_named_reference_is_one_slash_mapped_to_the_whole_reference(ref) -> None:
    norm, starts, ends = nm.normalise(f"ab{ref}yz")
    assert norm == "ab/yz"
    assert starts[2] == 2 and ends[2] == 2 + len(ref)


@pytest.mark.parametrize("ref", NAMED_REFS)
@pytest.mark.parametrize("prefix", AREAS)
def test_every_derived_name_in_an_area_place_shape_is_refused(lists, prefix, ref) -> None:
    missed = [t for t in (f"TZ={prefix}{ref}Exampleville\n", f"The clock runs on {prefix}{ref}Example_Town time.\n",
                          f"`{prefix.lower()}{ref}exampleville`\n")
              if not _refused_with_raw(t, ref, lists)]
    assert not missed, missed


@pytest.mark.parametrize("text", ["x&dsol y", "x&dsolz", "a&caretaker", "x&amp;dsol;y", "x&caret y"])
def test_a_name_without_its_semicolon_or_inside_another_word_stays_as_written(text) -> None:
    assert nm.normalise(text)[0] == text


def _refs_for(ch: str) -> list[str]:
    """Every reference that spells ``ch``: decimal, hex in both cases, named."""
    code = ord(ch)
    named = [f"&{k.rstrip(';')};" for k, v in html.entities.html5.items() if v == ch]
    return [f"&#{code};", f"&#{code}", f"&#x{code:X};", f"&#x{code:x};", *named]


@pytest.mark.parametrize("ch", sorted(nm.SLASH_LOOKALIKES | {"/"}), ids=lambda c: f"U+{ord(c):04X}")
def test_every_look_alike_as_any_reference_makes_an_area_place_refused(lists, ch) -> None:
    missed = [(prefix, ref) for ref in _refs_for(ch) for prefix in ("Zorbland", "ZQ", "zq")
              if not _refused_with_raw(f"TZ={prefix}{ref}Sampleville\n", ref, lists)]
    assert not missed, missed


def test_every_look_alike_with_a_name_in_the_table_is_reached_by_a_named_reference() -> None:
    named = {v for k, v in html.entities.html5.items() if v in nm.SLASH_LOOKALIKES}
    for ch in named:
        assert any(html.entities.html5[n] == ch for n in nm.SLASH_REFERENCE_NAMES), f"U+{ord(ch):04X}"


# ---------------------------------------------------------------------------
# the readings are a union: no slash reading narrows a rule


def _older_reading_ids(text: str, lists, *, fold: bool) -> set[str]:
    """The entry ids a grep WITHOUT the slash decode (and, without ``fold``,
    without the look-alike fold too) refuses ``text`` for: the raw scan plus
    the normalised one, both whitespace-control readings. Built by switching
    the module's own decode, reference reader and fold off, not by the
    keywords, so it is an independent model of the narrower grep."""
    saved = nm._slash_escape_at, nm.SLASH_LOOKALIKES, nm._hidden_at
    nm._slash_escape_at = lambda *_a: None
    nm._hidden_at = lambda *_a: None
    if not fold:
        nm.SLASH_LOOKALIKES = frozenset()
    try:
        found = {f[0] for f in gr._scan_one(text, lists)}
        for spaced in (False, True):
            norm = nm.normalise(text, spaced=spaced)[0]
            found |= {f[0] for f in gr._scan_one(norm, lists)}
        return found
    finally:
        nm._slash_escape_at, nm.SLASH_LOOKALIKES, nm._hidden_at = saved


@pytest.mark.parametrize("text", [
    f"Student record 12{ZWSP}34567&#47;8 filed.",
    f"12{ZWSP}34567\\/8",
    f"&#47;12{ZWSP}34567",
])
def test_digits_split_by_an_invisible_beside_an_escaped_slash_are_refused_raw(lists, text) -> None:
    hits = [h for h in gr.scan(text, lists) if h.entry_id == ID]
    assert hits, text
    assert any(h.matched == f"12{ZWSP}34567" and text[h.start:h.end] == h.matched for h in hits)


@pytest.mark.parametrize("enc", ESCAPES + LOOKALIKES)
@pytest.mark.parametrize("inv", ("\u200b", "\x00", "\x85"))
def test_digits_beside_an_escaped_or_look_alike_slash_are_refused_on_both_sides(lists, enc, inv) -> None:
    digits = f"12{inv}34567"
    following = f"Record {digits}{enc}8 filed.\n"
    assert ID in ids(following, lists), following
    if enc == OPEN_HEX:
        return  # before a digit it is another, longer reference: not a slash
    preceding = f"Record {enc}{digits} filed.\n"
    if enc.endswith("/"):
        # a backslash escape ends in a real "/", which the rule reads as a path
        # in every reading: clean by the rule's design, with or without the decode
        assert ID not in ids(preceding, lists)
        assert ID not in _older_reading_ids(preceding, lists, fold=True)
        return
    assert ID in ids(preceding, lists), preceding


def test_every_combination_of_the_two_slash_readings_is_scanned() -> None:
    assert set(nm.SLASH_READINGS) == set(itertools.product((True, False), repeat=2))
    assert nm.SLASH_READINGS[0] == (True, True)


def test_each_switch_turns_off_only_its_own_reading() -> None:
    text = f"a\u2215b&#47;c\\/d%2Fe{ZWSP}f"
    assert nm.normalise(text)[0] == "a/b/c/d/ef"
    assert nm.normalise(text, decode_slashes=False)[0] == "a/b&#47;c\\/d/ef"
    assert nm.normalise(text, fold=False)[0] == "a\u2215b/c/d/ef"
    assert nm.normalise(text, fold=False, decode_slashes=False)[0] == "a\u2215b&#47;c\\/d/ef"


def test_a_hit_from_a_narrower_reading_maps_to_the_raw_text(lists) -> None:
    text = f"x 12{ZWSP}34567&#x2F;9 y"
    hit = next(h for h in gr.scan(text, lists) if h.entry_id == ID)
    assert (hit.start, hit.end, hit.matched) == (2, 10, f"12{ZWSP}34567")


def _base_vectors(lists) -> dict[str, str]:
    out = {}
    for entry in lists.entries:
        if not str(entry.source).endswith(gr.GLOBAL_FILE):
            continue
        out[entry.id] = REGEX_VECTORS[entry.id] if entry.kind == "regex" else entry.pattern
    return out


def test_every_base_rule_has_a_vector_that_hits_it(lists) -> None:
    vectors = _base_vectors(lists)
    assert vectors.keys() == {e.id for e in lists.entries if str(e.source).endswith(gr.GLOBAL_FILE)}
    for entry_id, vector in vectors.items():
        assert entry_id in ids(f"see {vector} here\n", lists), entry_id


def _variants(vector: str):
    """The sweep corpus for one vector: each encoding placed before, after and
    (for a vector holding "/") instead of the slash, beside nothing, a digit
    or a letter, with an invisible inside the vector (rotating through
    INVISIBLES and three positions, so the raw scan cannot carry the hit)."""
    sides = ("", "8", "a")
    k = 0
    for enc in ENCODINGS:
        shapes = [f"{p}{enc}{vector}" for p in sides] + [f"{vector}{enc}{q}" for q in sides]
        shapes += [f"{p}{enc}{vector}{enc}{q}" for p in sides for q in sides]
        if "/" in vector:
            shapes.append(vector.replace("/", enc))
        for shape in shapes:
            inv = INVISIBLES[k % len(INVISIBLES)]
            at_vector = shape.index(vector) if vector in shape else 0
            cut = at_vector + (1, len(vector) // 2, len(vector) - 1)[(k // len(INVISIBLES)) % 3]
            k += 1
            yield f"x {shape} y"
            yield f"x {shape[:cut]}{inv}{shape[cut:]} y"


def test_no_string_a_narrower_grep_refuses_is_clean(lists) -> None:
    """Over every base rule's vector with each slash encoding and each
    invisible: every entry the grep without the slash decode (or without the
    decode and the fold) refuses a string for, the grep refuses it for too.
    No accepted-narrowing table: any narrowing fails."""
    narrowed = []
    count = 0
    for entry_id, vector in sorted(_base_vectors(lists).items()):
        for text in _variants(vector):
            count += 1
            now = ids(text, lists)
            for fold in (True, False):
                lost = _older_reading_ids(text, lists, fold=fold) - now
                if lost:
                    narrowed.append((entry_id, "no decode" if fold else "no decode, no fold", repr(text),
                                     sorted(lost)))
    assert count > 3_000
    assert not narrowed, f"{len(narrowed)} narrowed, first: {narrowed[:10]}"
