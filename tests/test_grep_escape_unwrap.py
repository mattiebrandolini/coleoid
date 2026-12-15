"""The compositional escape unwrap (:mod:`coleoid_publishing.grep.escape_unwrap`).

An escape token is unwrapped through any composition of percent levels and
character references, in either order and any mix, and dropped when it
spells only stripped code points; every other character stays exactly as
written. The test is structural too: a generator composes every spelling the
unwrap reads (:func:`escape_unwrap.spellings`, never a hand list) to depth 3
around every stripped class, and checks the principle: an invisible in ANY
encoding never turns a refused string clean.

A lone Latin-1 percent byte of a stripped code point below U+0100 (the soft
hyphen's ``%AD``) is read like the C1 range's.

Every vector is invented (see ``tests/_grep_readings_shared.py``).
"""

from __future__ import annotations

import html.entities
import itertools
import random

import pytest

from coleoid_publishing.grep import encoded_invisible as ei
from coleoid_publishing.grep import escape_unwrap as eu
from coleoid_publishing.grep import normaliser as nm
from coleoid_publishing.grep import runner as gr
from tests._grep_readings_shared import AREA, CLASSES, ID, QA_PAIRS, SHAPES, clear_search_cache, ids, load_fake_lists

SEED = 20260


@pytest.fixture(scope="module")
def lists():
    return load_fake_lists()


@pytest.fixture(autouse=True)
def _fresh_search():
    clear_search_cache()
    yield
    clear_search_cache()


#: how many mixed layers the generator drew and how many it re-drew because
#: the mix was not one layer a decoder could undo (see _layer)
DRAWS = {"mixed": 0, "redrawn": 0}


def _layer(text: str, rng: random.Random, mix: bool) -> str:
    """One encoding layer over ``text``: every character (or, with ``mix``,
    each one at random) replaced by one of its derived spellings. A mixed
    layer that one decode does not undo (``&#00`` left raw before an escaped
    ``7`` reads as ``&#00``, a reference on its own, in a browser too) hides
    nothing that way and is re-drawn; a full layer always undoes."""
    for _ in range(20):
        out = "".join(ch if mix and rng.random() < 0.4 else rng.choice(eu.spellings(ch, nm.is_stripped))
                      for ch in text)
        if not mix or "".join(v for v, *_x in eu.decode_layer(out, nm.is_stripped)) == text:
            DRAWS["mixed"] += mix
            return out
        DRAWS["redrawn"] += 1
    return _layer(text, rng, mix=False)


def compose(ch: str, rng: random.Random, depth: int) -> str:
    """``ch`` under ``depth`` encoding layers: the first spells the character
    itself, each later one re-spells every (or, mixed, some) character of the
    layer before, so percent and reference layers nest in either order."""
    text = rng.choice(eu.spellings(ch, nm.is_stripped)) if depth else ch
    for _ in range(depth - 1):
        text = _layer(text, rng, mix=rng.random() < 0.5)
    return text


def _slashes(rng: random.Random) -> list[str]:
    """Every slash spelling: raw, the escapes and references the slash decode
    reads, one and two percent levels, a look-alike, and two composed ones."""
    return ["/", "\\/", "&#47;", "&#x2F;", "&sol;", "%2F", "%252F", "\u2215",
            compose("/", rng, 2), compose("\u2215", rng, 2)]


# ---------------------------------------------------------------------------
# the generator


def test_spellings_are_every_shape_the_unwrap_reads() -> None:
    """Each derived spelling decodes, in one layer, to its character, for
    every character the table names, every stripped class and ASCII; and
    every reading shape of decode_layer has a spelling (numeric decimal and
    hex, named, percent UTF-8, lone Latin-1 byte)."""
    chars = {v for v in html.entities.html5.values() if len(v) == 1} | set(CLASSES) | {chr(c) for c in range(32, 127)}
    bad = []
    for ch in chars:
        for spelling in eu.spellings(ch, nm.is_stripped):
            layers = [eu.decode_layer(spelling, nm.is_stripped, lone) for lone in (False, True)]
            if [(ch, True)] not in [[(v, d) for v, _s, _e, d in layer] for layer in layers]:
                bad.append((ch, spelling, layers))
    assert not bad, bad[:5]
    shy = eu.spellings("\u00ad", nm.is_stripped)
    assert {"&#173;", "&#xAD;", "&shy;", "&shy", "&SHY;", "%C2%AD", "%AD", "%ad"} <= set(shy)
    assert "%E9" not in eu.spellings("\u00e9", nm.is_stripped)  # a visible lone byte is not read


def test_no_composed_invisible_turns_a_refused_string_clean(lists, monkeypatch) -> None:
    """The property, generated: for every shape x slash spelling x stripped
    class, the invisible under random compositions of depth 1, 2 and 3
    (fixed seed). Every entry the string without it is refused for, the
    string with it is refused for too.

    The work per scan is bounded by the pass limit, not by a clock: each scan
    reads its text in both whitespace readings, and each reading unwraps with
    at most MAX_DECODE_PASSES layers plus the lone-byte step, so no
    composition makes a scan decode more. Each state the decode search
    decodes is read the same way, so the bound is per reading source: the
    draft and each of those states.

    One residue is accepted, never silently: a loss the encoded-invisible
    backstop refuses at the invisible's own raw span (the string is still
    refused, fail-closed). Whole-layer decodes run over the whole segment, so
    when the invisible and a composed slash need decode orders that conflict,
    no single sequence decodes both (see
    test_conflicting_decode_orders_fall_to_the_backstop)."""
    rng = random.Random(SEED)
    lost, backstopped, count, refused = [], [], 0, 0
    draws = dict(DRAWS)  # this test's own draws: other tests compose too
    layers, most = [0], 0
    decode_layer = eu.decode_layer

    def counted(*args, **kwargs):
        layers[0] += 1
        return decode_layer(*args, **kwargs)

    monkeypatch.setattr(eu, "decode_layer", counted)
    for shape in SHAPES:
        for slash in _slashes(rng):
            bare = ids(shape.format(i="", s=slash), lists)
            refused += bool(bare)
            if not bare:
                continue
            for ch in CLASSES:
                for depth in (1, 2, 3):
                    count += 1
                    text = shape.format(i=compose(ch, rng, depth), s=slash)
                    layers[0] = 0
                    missing = bare - ids(text, lists)
                    sources = 1 + len(ei.decoded_readings(text, nm.is_stripped))
                    most = max(most, -(-layers[0] // sources))
                    if missing:
                        start = len(shape[:shape.index("{i}")].format(s=slash))
                        if _backstop_refuses(text, start, start + len(text) - len(shape.format(i="", s=slash)), lists):
                            backstopped.append(text)
                        else:
                            lost.append((text, sorted(missing)))
    mixed, redrawn = DRAWS["mixed"] - draws["mixed"], DRAWS["redrawn"] - draws["redrawn"]
    assert refused >= len(SHAPES) * 8 and count > 1500
    assert mixed > 300 and redrawn < mixed  # mostly undoable mixes
    assert 0 < most <= 2 * (nm.MAX_DECODE_PASSES + 1), most
    assert not lost, f"{len(lost)} turned clean, first: {lost[:6]}"
    assert len(backstopped) <= count // 100, backstopped[:6]  # a rare residue, not a pattern


def _backstop_refuses(text: str, start: int, end: int, lists) -> bool:
    """Does the encoded-invisible rule refuse ``text`` at a span overlapping
    ``text[start:end]``?"""
    return any(h.entry_id == ei.ENTRY_ID and h.start < end and h.end > start for h in gr.scan(text, lists))


#: an LRM under two mixed layers (reference, then percent) and a division
#: slash under two layers that need percent, reference, percent
CONFLICTING_INVISIBLE = "%E2&PERCNT;&#X000038;0&percnt;&#56;E"
CONFLICTING_SLASH = "%25&#0069;%32&#37;%38&#0056;&#37;&#x39;&#X000035;"


def test_conflicting_decode_orders_fall_to_the_backstop(lists) -> None:
    """Declared residue, pinned. The bare string's composed slash is read by
    the decode search and the Area/Place rule refuses it. With the invisible
    beside it, a percent pass first reads the invisible's lone ``%E2`` as
    U+00E2, and a reference pass first leaves the slash's last byte a lone
    ``%95`` (a C1 control), so no whole-layer sequence spells both and the
    Area/Place entry is lost. The draft is NOT clean: the encoded-invisible
    backstop refuses the invisible at its raw span, and the layered-encoding
    rule refuses the nested escapes."""
    bare = f"TZ=ZQ{CONFLICTING_SLASH}Sampleton\n"
    text = f"TZ=Z{CONFLICTING_INVISIBLE}Q{CONFLICTING_SLASH}Sampleton\n"
    assert AREA in ids(bare, lists)
    found = ids(text, lists)
    assert AREA not in found  # the residue: flip this when the search reads both
    start = len("TZ=Z")
    assert _backstop_refuses(text, start, start + len(CONFLICTING_INVISIBLE), lists)
    assert ei.LAYERED_ENTRY_ID in found


@pytest.mark.parametrize("text, bare", QA_PAIRS)
def test_composed_spellings_of_an_invisible_are_refused(lists, text, bare) -> None:
    want = ids(bare, lists)
    assert want, bare
    assert want <= ids(text, lists), text
    assert all(text[h.start:h.end] == h.matched for h in gr.scan(text, lists))


def test_the_generator_needs_the_unwrap(lists, monkeypatch) -> None:
    """With the unwrap off (and the decode search's scan of its decoded
    states, which reads them too) composed vectors are clean, so the property
    above is not carried by some other reading."""
    monkeypatch.setattr(nm, "unwrap_hidden", lambda *_a: None)
    monkeypatch.setattr(ei, "decoded_readings", lambda *_a: [])
    assert ID not in ids("x 123%26%23173%3B4567%2F1 y", lists)
    assert not ids("TZ=Zorb&#37;C2&#37;ADland/Sampleton\n", lists) & ids("TZ=Zorbland/Sampleton\n", lists)


# ---------------------------------------------------------------------------
# the unwrap itself


def test_a_token_is_dropped_and_everything_else_stays_as_written() -> None:
    text = "a%26%23173%3Bb%2Fc&#37;C2&#37;ADd%41&amp;e"
    norm, starts, ends = nm.normalise(text, unwrap=True, decode_percent=False, decode_references=False,
                                      decode_slashes=False)
    assert norm == "ab%2Fcd%41&amp;e"
    assert [text[s:e] for s, e in zip(starts, ends)] == list(norm)


def test_a_visible_spelling_is_never_dropped() -> None:
    for text in ("%C3%AD", "&#233;", "%26amp%3B", "%2526%2523%25341%253B", "&#37;41", "%E2%88%95", "&percnt;2F"):
        assert nm.unwrap_hidden((text, list(range(len(text))))) is None, text


def test_depth_is_bounded_by_the_pass_limit() -> None:
    """Three layers unwrap; a fourth is past MAX_DECODE_PASSES (declared residue)."""
    rng = random.Random(1)
    three = "%2526%2523173%253B"  # &#173; percent-encoded, then its % again
    assert eu.hidden_spans(three, nm.is_stripped, nm.MAX_DECODE_PASSES) == [(0, len(three), "\u00ad")]
    four = "%252526%252523173%25253B"
    assert eu.hidden_spans(four, nm.is_stripped, nm.MAX_DECODE_PASSES) == []
    assert eu.hidden_spans(compose("\u200b", rng, 3), nm.is_stripped, nm.MAX_DECODE_PASSES)


def test_an_invisible_inside_an_escape_does_not_stop_it() -> None:
    text = "%C2&#8203;%AD"  # a ZWSP reference between the two UTF-8 bytes
    assert [(s, e, set(v)) for s, e, v in eu.hidden_spans(text, nm.is_stripped, 3)] == [
        (0, len(text), {"\u200b", "\u00ad"})]


def test_spaced_reads_a_whitespace_control_token_as_one_space() -> None:
    text = "ab%26%2311%3Bcd"
    assert nm.normalise(text, unwrap=True, decode_percent=False, spaced=True)[0] == "ab cd"
    assert nm.normalise(text, unwrap=True, decode_percent=False)[0] == "abcd"


def test_readings_add_the_unwrapped_ones_only_when_a_token_drops() -> None:
    plain = "1234567%2F1&amp;"
    assert nm.unwrap_hidden((plain, list(range(len(plain))))) is None
    assert len(list(nm.readings(plain))) <= len(nm.READINGS)  # no token: no unwrapped readings
    text = "123%26%23173%3B4567%2F1"
    got = {r[0] for r in nm.readings(text)}
    assert "1234567%2F1" in got and "1234567/1" in got


@pytest.mark.parametrize("pieces", [("123", "%26%23173%3B", "%AD", "&#37;C2&#37;AD", "%2F", "&sol;", "4", "\u200b")])
def test_the_unwrapped_readings_match_normalise(pieces) -> None:
    """readings() over the unwrap equals normalise(unwrap=True) per reading."""
    for a, b, c in itertools.product(pieces, repeat=3):
        text = a + b + c
        for spaced in (False, True):
            got = {r[0] for r in nm.readings(text, spaced=spaced)}
            full = {nm.normalise(text, spaced=spaced, fold=f, decode_slashes=s, decode_references=r,
                                 decode_percent=p, unwrap=u)[0]
                    for f, s, r, p in nm.READINGS for u in (False, True)}
            assert not full - got - {text}, (text, full - got)
