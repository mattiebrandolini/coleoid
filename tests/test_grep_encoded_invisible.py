"""The decode search (:mod:`coleoid_publishing.grep.encoded_invisible`) and its
three fail-closed rules.

- ``encoded-invisible``, the backstop: any stripped code point that some
  sequence of up to eight whole-layer decodes (percent, eager reference,
  strict reference, in any order) spells, and that was not there as written,
  refuses the draft at the raw span of the escape it came from.
- ``layered-encoding``: any NESTED escape (one whose decode produces part of
  another escape, a numeric reference counted by its shape whatever its
  value) is refused outright, and so is an escape of ``;`` completing a
  reference-shaped prefix that names a real reference.
- ``malformed-numeric-reference``: a numeric reference with no ``;``, or a
  value of zero, a surrogate or above U+10FFFF, as written or in any decoded
  state, is refused (an eager and a semicolon-strict decoder read it
  differently).
- Every decoded state, strict as well as eager, is scanned by the grep's own
  list entries in its line, so a strict path to a bare Area/Place is refused
  by the entry itself.

Ordinary prose, URLs and single-layer entities stay clean of all three.

Every vector is invented (see ``tests/_grep_readings_shared.py``); the
oracles are the standard library's own decoders, independent of the reader.
"""

from __future__ import annotations

import html
import html.entities
import itertools
import random
import re
import string
import urllib.parse

import pytest

from coleoid_publishing.grep import encoded_invisible as ei
from coleoid_publishing.grep import escape_unwrap as eu
from coleoid_publishing.grep import normaliser as nm
from coleoid_publishing.grep import runner as gr
from tests._grep_readings_shared import (
    AREA, CLASSES, CLEAN_URLS, ID, MODULE_INTERFACE, ORDINARY, QA_PAIRS, T1_VECTORS, clear_search_cache, ids,
    load_fake_lists,
)

INVISIBLE = ei.ENTRY_ID
LAYERED = ei.LAYERED_ENTRY_ID
MALFORMED = ei.MALFORMED_ENTRY_ID
SEED = 20260


@pytest.fixture(scope="module")
def lists():
    return load_fake_lists()


@pytest.fixture(autouse=True)
def _fresh_search():
    """The search is cached by text; a patched internal needs a fresh one."""
    clear_search_cache()
    yield
    clear_search_cache()


def _decodes(text: str) -> set[str]:
    return {urllib.parse.unquote(text), urllib.parse.unquote(text, encoding="latin-1"), html.unescape(text)}


def _depth(text: str, limit: int = 8) -> int | None:
    """The fewest standard whole-layer decodes (URL in UTF-8 or Latin-1,
    HTML), in any order, that spell a stripped code point ``text`` lacks as
    written; None within ``limit``. Independent of the reader."""
    frontier, raw = {text}, set(text)
    for depth in range(1, limit + 1):
        frontier = {d for t in frontier for d in _decodes(t)}
        if any(nm.is_stripped(ch) and ch not in raw for t in frontier for ch in t):
            return depth
    return None


def _nest(levels: int) -> str:
    """``&#173;`` under ``levels`` percent layers of its own escape characters."""
    text = "&#173;"
    for _ in range(levels):
        text = text.replace("%", "%25").replace("&", "%26").replace("#", "%23").replace(";", "%3B")
    return text


# ---------------------------------------------------------------------------
# the backstop: any decoding that spells an invisible


@pytest.mark.parametrize("text", MODULE_INTERFACE)
def test_a_percent_layer_completing_a_reference_to_an_invisible_is_refused(lists, text) -> None:
    hits = [h for h in gr.scan(text, lists) if h.entry_id == INVISIBLE]
    assert hits, text
    for h in hits:
        assert h.matched == text[h.start:h.end] and h.category == ei.CATEGORY
        assert h.matched.startswith("&")  # the raw escape, not the text around it


def test_the_decode_search_alone_carries_them(lists, monkeypatch) -> None:
    """With the backstop, the layered and malformed rules and the scan of the
    decoded states off, the first seven are clean: the normaliser's readings
    alone do not refuse them."""
    monkeypatch.setattr(ei, "encoded_spans", lambda *_a: [])
    monkeypatch.setattr(ei, "layered_spans", lambda *_a: [])
    monkeypatch.setattr(ei, "malformed_spans", lambda *_a: [])
    monkeypatch.setattr(ei, "decoded_readings", lambda *_a: [])
    assert not any(ids(text, lists) for text in MODULE_INTERFACE[:7])


@pytest.mark.parametrize("text", [t for t, _bare in QA_PAIRS] + list(T1_VECTORS))
def test_every_composed_vector_trips_the_backstop(lists, text) -> None:
    assert INVISIBLE in ids(text, lists), text


def _pct(ch: str) -> str:
    return "".join(f"%{b:02X}" for b in ch.encode("utf-8"))


def _ref(ch: str, rng: random.Random) -> str:
    return rng.choice((f"&#{ord(ch)};", f"&#x{ord(ch):X};", f"&#{ord(ch)}", f"&#x{ord(ch):x}"))


def _partial(text: str, rng: random.Random, kind: str) -> str:
    """One layer that re-spells only SOME characters of ``text`` (at least
    one), all in one kind: percent, or character reference."""
    picks = [rng.random() < 0.5 for _ in text]
    picks[rng.randrange(len(text))] = True
    return "".join((_pct(ch) if kind == "%" else _ref(ch, rng)) if p else ch for ch, p in zip(text, picks))


def _oracle(text: str, ch: str, steps: int) -> bool:
    """Do standard decoders (URL in UTF-8 or Latin-1, HTML), applied one at
    a time in any order, ever spell ``ch`` (``text`` has none as written)?"""
    frontier = {text}
    for _ in range(steps):
        frontier = {f(t) for t in frontier for f in (urllib.parse.unquote, html.unescape,
                                                     lambda s: urllib.parse.unquote(s, encoding="latin-1"))}
        if any(ch in t for t in frontier):
            return True
    return False


def test_a_partial_layer_in_any_order_trips_the_backstop(lists) -> None:
    """The first layer is a derived spelling, then one or two PARTIAL layers
    (percent-encode some characters of a reference, reference-encode some of
    a percent escape), never re-drawn by the reader; each token is kept only
    if standard decoders spell the invisible, and then must be refused at its
    raw span."""
    rng = random.Random(SEED)
    checked = 0
    for ch in CLASSES:
        for _ in range(12):
            token = rng.choice(eu.spellings(ch, nm.is_stripped))
            for _layer in range(rng.choice((1, 2))):
                token = _partial(token, rng, rng.choice("%&"))
            for left, right in (("x 123", "4567%2F1 y"), ("TZ=Zorb", "land/Sampleton\n")):
                text = left + token + right
                if not _oracle(text, ch, 4):  # in context: "&#x66" before "4567" is not "f"
                    continue
                hits = [h for h in gr.scan(text, lists) if h.entry_id == INVISIBLE]
                assert any(h.start < len(left) + len(token) and h.end > len(left) for h in hits), (ch, text)
                checked += 1
    assert checked >= len(CLASSES) * 8, checked  # most tokens are real ones in both contexts


@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_prose_urls_and_entities_stay_clean_of_the_backstop(lists, text) -> None:
    """``&nbsp;`` is visible whitespace (U+00A0 is not in the stripped set),
    so it is not an encoded invisible."""
    assert not nm.is_stripped("\xa0")
    assert INVISIBLE not in ids(text, lists), gr.scan(text, lists)


def test_the_fixpoint_is_bounded_and_overlaps_merge() -> None:
    three = "%2526%2523173%253B"  # a reference under three percent levels
    assert ei.encoded_spans("a" + three + "b", nm.is_stripped) == [(1, 1 + len(three))]
    assert ei.MAX_PASSES == 8
    assert ei.encoded_spans(_nest(8), nm.is_stripped)  # a percent level per pass: within the bound
    assert ei.encoded_spans(_nest(9), nm.is_stripped) == []  # past it (declared residue)
    assert ei.encoded_spans("&#x2%300B;", nm.is_stripped) == [(0, 10)]  # eager and late read: one span
    assert ei.encoded_spans("a\u200bb &amp;", nm.is_stripped) == []  # an invisible as written is the readings' job


def test_both_orders_are_decoded() -> None:
    """A reference read before the percent decode joins its hex digits to
    them (``&#xAD%41`` is U+00AD then ``%41`` as HTML; percent first it is
    ``&#xADA``), and a percent escape read before the reference decode
    completes it (``&#x2%300B;``); a lone Latin-1 byte is its code point."""
    assert ei.encoded_spans("x &#xAD%41 y", nm.is_stripped) == [(2, 7)]
    assert ei.encoded_spans("x &#x2%300B; y", nm.is_stripped) == [(2, 12)]
    assert ei.encoded_spans("x %AD y %85 %E2%AD", nm.is_stripped) == [(2, 5), (8, 11), (15, 18)]


def test_the_refusal_names_the_reason(lists, tmp_path) -> None:
    text = "A post with a soft&#173%3Bhyphen.\n"
    rendered = gr.render_text(gr.Result(gr.EXIT_HITS, gr.scan(text, lists), []), tmp_path / "draft.md")
    assert ei.REASON in rendered and "encoded-invisible" in rendered


# ---------------------------------------------------------------------------
# deeper compositions: eager references that read a visible character, and
# terminators several percent layers deep

#: an eager reference that reads a visible character first
EAGER_VISIBLE = [
    ("id%3D12345%2526#x20%252530B;67890", "id%3D1234567890"),
    ("TZ=Zorb%2526#82%2525303land/Sampleton", "TZ=Zorbland/Sampleton"),
    ("TZ=Zorb%2526#65%25253279land/Sampleton", "TZ=Zorbland/Sampleton"),
    ("x 12345%2526#x20%2525252530B;67890 y", "x 1234567890 y"),
]
#: depth-4 whole-layer encodings: a terminator two percent layers deep
DEPTH_4 = [
    ("id%3D12345&#38%253Bshy%253B67890", "id%3D1234567890"),
    ("TZ=Zorb&amp%253Bshy%253Bland/Sampleton", "TZ=Zorbland/Sampleton"),
    ("TZ=Zorb&#38%253Bshy%253Bland/Sampleton", "TZ=Zorbland/Sampleton"),
    ("x 123&AMP%253Bzwnj%253B4567%5C1", "x 1234567%5C1"),
]
#: oracle-confirmed (encoded, bare) pairs, each with the order of URL (u) and
#: HTML (h) decodes that reaches the invisible
ORACLE_PAIRS = [
    ("id x 1234&#37%253Be2&#x25%253B81&#37%253Ba0567890 y", "id x 1234567890 y"),  # uuhu
    ("x 123&AMP%253Bzwnj%253B4567%5C1", "x 1234567%5C1"),  # uuhh
    ("x 123%&#50;6%&#50;&#51;%7&#56;%33%3&#49;%&#50;5%&#51;&#51;%3&#54;%25%&#51;&#51;%34%3B4567&#92;1",
     "x 1234567&#92;1"),  # huuh
    ("id%3D12345&#&#37;58&percnt;320&percnt;3&#x25;30&percnt;4&percnt;35;67890", "id%3D1234567890"),  # huuh
    ("id%3D12345&#x25%253Bf0&#37%253B9d&#x25%253B85&#x25%253Bb367890", "id%3D1234567890"),  # uuhu
    ("id%3D12345&#38%253Bshy%253B67890", "id%3D1234567890"),  # uuhh
    ("TZ=Zorb%26%61%6D%70%25%33%42%23%58%41%44%25%33%42land%2fSampleton", "TZ=Zorbland%2fSampleton"),  # uuhh
    ("TZ=Zorb%26%41%4D%50%25%33%42%23%58%46%45%46%46%25%33%42land&#x2F;Sampleton",
     "TZ=Zorbland&#x2F;Sampleton"),  # uuhh
    ("TZ=Zorb%26%23%26%23%38%38%25%33%42%32%26%23%34%38%25%33%42%30%42%25%33%42land&#x2F;Sampleton",
     "TZ=Zorbland&#x2F;Sampleton"),  # uuhh
    ("TZ=Zorbland%%45&#50%%33%42%&#%356%3%42%30%&#%365%3%42%45%252FSampleton",
     "TZ=Zorbland%252FSampleton"),  # uuhu
    ("TZ=Zorbland%26%41%4D%50%25%33%42%23%38%32%33%38&#47;Sampleton", "TZ=Zorbland&#47;Sampleton"),  # uuhh
    ("TZ=Zorbland&%41%4D%50%3%42#%782%300%63%3B&#x2F;Sampleton", "TZ=Zorbland&#x2F;Sampleton"),  # uuhh
    ("TZ=Zorbland%2F%26%61%6D%70%25%33%42%23%78%36%31%63%25%33%42Sampleton", "TZ=Zorbland%2FSampleton"),  # uuhh
    ("TZ=Zorbland%2f&%41%4DP%%33%42#x3%34f%%33%42Sampleton", "TZ=Zorbland%2fSampleton"),  # uuhh
    ("Quuxia&#38%253B#8294&#47;Sampleton", "Quuxia&#47;Sampleton"),  # uuhh
    ("Quuxia&#&#120%%33%42fe&#%310%32%%33B%66%3%42&#x2F;Sampleton", "Quuxia&#x2F;Sampleton"),  # uuhh
    ("Quuxia&percnt%253Be2&#x25%253B81&#37%253Ba6\u2215Sampleton", "Quuxia\u2215Sampleton"),  # uuhu
    ("x ZQ/&#%7%38f%65%%%33%33%%33%30%66;Sampleton y", "x ZQ/Sampleton y"),  # uuuh
    ("x ZQ%252F%26%26num%3B37%3BEF%26%26num%3Bx25%3BBB%26percnt%3BBFSampleton y",
     "x ZQ%252FSampleton y"),  # uhhu
    ("x ZQ&#x2F;%25&#67%253BD%25&#56%253BFSampleton y", "x ZQ&#x2F;Sampleton y"),  # uuhu
    ("x ZQ%26%2347%3B&#x25;26&percnt;23&#x25;38&#x25;32&#x25;25&#x25;33&#37;30&#x25;25&#37;33&percnt;33Sampleton y",
     "x ZQ%26%2347%3BSampleton y"),  # huuh
    ("x ZQ%26%2347%3B&#37%253BE3&#x25%253B85&#37%253BA4Sampleton y", "x ZQ%26%2347%3BSampleton y"),  # uuhu
    ("x ZQ\u2215%26%23%78%32%35%25%33%42%45%32%26%23%33%37%25%33%42%38%31%26%23%78%32%35%25%33%42%41%36Sampleton y",
     "x ZQ\u2215Sampleton y"),  # uuhu
]
DEEP = EAGER_VISIBLE + DEPTH_4 + ORACLE_PAIRS

#: every vector above, the composed pairs and the lone-byte ones
ALL_VECTORS = list(dict.fromkeys([*(t for t, _b in QA_PAIRS), *MODULE_INTERFACE, *T1_VECTORS,
                                  *(t for t, _b in DEEP)]))
#: those whose invisible takes more than one layer to reach: the nested ones
NESTED = [t for t in ALL_VECTORS if (_depth(t) or 0) >= 2]


def test_the_deep_vectors_reach_an_invisible_and_their_bare_forms_are_refused(lists) -> None:
    """Not vacuous: each pinned pair is a real encoding of an invisible in a
    refused id or Area/Place (the oracle, re-run here)."""
    for text, bare in DEEP:
        assert _depth(text) is not None, text
        assert ids(bare, lists) & {ID, AREA}, bare
    assert len(ORACLE_PAIRS) == 23 and len(NESTED) >= len(DEEP)


# ---------------------------------------------------------------------------
# nested encodings are refused outright


@pytest.mark.parametrize("text", NESTED)
def test_every_nested_vector_is_refused_by_the_layered_rule_alone(lists, text, monkeypatch) -> None:
    monkeypatch.setattr(ei, "encoded_spans", lambda *_a: [])
    hits = [h for h in gr.scan(text, lists) if h.entry_id == LAYERED]
    assert hits, text
    for h in hits:
        assert h.category == ei.LAYERED_CATEGORY and h.matched == text[h.start:h.end] and h.matched


@pytest.mark.parametrize("text", ["%2526", "%25", "%26amp;", "%23", "&#37;", "&percnt;", "&#38;#x41;", "&amp;#173;",
                                  "&#35;", "&num;", "&#x2%300B;", "&%61mp;", "%%32%30", "&amp;shy;", "&#38%3Bshy%3B"])
def test_each_nested_shape_is_refused_at_its_raw_span(text) -> None:
    assert ei.layered_spans("a " + text + " b", nm.is_stripped), text
    (start, end), *_rest = ei.layered_spans("a " + text + " b", nm.is_stripped)
    assert 2 <= start < end <= 2 + len(text)


def test_the_layered_refusal_names_its_reason(lists, tmp_path) -> None:
    text = "A post with a nested %2526 escape.\n"
    rendered = gr.render_text(gr.Result(gr.EXIT_HITS, gr.scan(text, lists), []), tmp_path / "draft.md")
    assert ei.LAYERED_REASON in rendered and "'%2526'" in rendered


# ---------------------------------------------------------------------------
# the backstop explores every whole-layer decode sequence


@pytest.mark.parametrize("text", [t for t in ALL_VECTORS if _depth(t) is not None])
def test_every_vector_is_refused_by_the_backstop_alone(lists, text, monkeypatch) -> None:
    monkeypatch.setattr(ei, "layered_spans", lambda *_a: [])
    assert INVISIBLE in ids(text, lists), text


GEN_INVISIBLES = ("\u200b", "\u00ad", "\ufeff", "\u2060", "\u200c", "\u180e", "\u2064")


def _whole_layer(text: str, kind: str, eager: bool) -> str:
    """One whole layer over the escape characters of ``text``: percent, or
    character references (semicolon-less where ``eager``)."""
    out = []
    for ch in text:
        if ch in "%&#;":
            out.append(f"%{ord(ch):02X}" if kind == "%" else f"&#{ord(ch)}" + ("" if eager else ";"))
        else:
            out.append(ch)
    return "".join(out)


def _split_generator():
    """A numeric reference to an invisible, one digit percent-encoded under
    0-3 extra layers and the ampersand under 0-3, three terminators, in an id
    and an Area/Place."""
    for ch in GEN_INVISIBLES:
        for ref in (f"#x{ord(ch):x}", f"#{ord(ch)}"):
            for at in range(1, len(ref)):
                for k, j, term in itertools.product(range(4), range(4), (";", "%3B", "")):
                    digit = "%" + "25" * k + f"{ord(ref[at]):02X}"
                    token = "%" + "25" * j + "26" + ref[:at] + digit + ref[at + 1:] + term
                    yield f"id%3D12345{token}67890"
                    yield f"TZ=Zorb{token}land/Sampleton"


def _sequence_generator():
    """Every sequence of up to three whole layers (percent, reference,
    eager reference) over each one-layer spelling of an invisible."""
    for ch in GEN_INVISIBLES:
        for base in (f"&#{ord(ch)};", f"&#x{ord(ch):X};", "".join(f"%{b:02X}" for b in ch.encode())):
            for n in range(1, 4):
                for kinds in itertools.product(("%", "&", "&e"), repeat=n):
                    token = base
                    for kind in kinds:
                        token = _whole_layer(token, kind[0], kind == "&e")
                    yield f"id%3D12345{token}67890"
                    yield f"TZ=Zorb{token}land/Sampleton"


@pytest.mark.parametrize("generator", [_split_generator, _sequence_generator])
def test_every_whole_layer_encoding_the_oracle_decodes_is_refused_by_each_rule(generator) -> None:
    """Each generated string that standard decoders (in any order, up to the
    bound) turn into an invisible is refused by the backstop alone AND, being
    nested, by the layered rule alone (both called directly, so neither can
    lean on the other)."""
    checked, missed = 0, []
    for text in dict.fromkeys(generator()):
        if _depth(text) is None:
            continue
        checked += 1
        if not ei.encoded_spans(text, nm.is_stripped) or not ei.layered_spans(text, nm.is_stripped):
            missed.append(text)
    assert not missed, missed[:5]
    assert checked >= 500, checked


def test_the_bound_is_every_sequence_of_eight_decodes() -> None:
    """``_nest(7)`` needs eight decodes (seven percent, one reference) in
    that order: found by the search. The alternating chains still read one
    percent level per pass to eight passes (``_nest(8)``)."""
    assert ei.MAX_PASSES == 8
    assert ei.encoded_spans("x " + _nest(7) + " y", nm.is_stripped)
    assert ei.encoded_spans(_nest(8), nm.is_stripped) and not ei.encoded_spans(_nest(9), nm.is_stripped)
    assert ei.layered_spans(_nest(9), nm.is_stripped)  # past the backstop's bound, still nested


def test_a_segment_split_is_exact() -> None:
    """The search runs per whitespace segment; a nested escape in one
    segment and an invisible in another are each found at their own span."""
    text = "a %2526 b\n&shy; c\t&#x2%300B;"
    assert ei.layered_spans(text, nm.is_stripped) == [(2, 7), (18, 28)]
    assert ei.encoded_spans(text, nm.is_stripped) == [(10, 15), (18, 28)]


PLAIN = (
    *ORDINARY,
    "Prose with 100% effort, a 50/50 split, C# and F# code, #hashtags, and R&D at a Q&A.",
    "Links: https://example.org/search?q=a%20b&page=2 and https://example.org/a%2Fb?x%3D1 and %7Euser.",
    "HTML: <p>Tom &amp; Jerry, R&amp;D, Q&amp;A, AT&amp;T, &lt;tag&gt;, &mdash; &quot;quoted&quot; &#39;s</p>",
    "Spacing: a&nbsp;b&nbsp;c, &#8212; &#x2014; &rsquo; &hellip; and caf&eacute; caf%C3%A9.",
    "A [markdown](https://example.org/a%20b) link and `code &amp; more` in a list:\n- one &gt; two\n- three",
)


@pytest.mark.parametrize("text", PLAIN)
def test_ordinary_text_is_clean_of_both_rules(lists, text) -> None:
    rules = {INVISIBLE, LAYERED}
    assert not ids(text, lists) & rules, [h for h in gr.scan(text, lists) if h.entry_id in rules]


def test_every_single_layer_escape_of_a_visible_character_is_clean() -> None:
    """Every printable ASCII character but ``% & #`` (whose escapes ARE
    escape starts), percent-encoded once or written as a decimal, hex or
    named reference once, between words: no layered or invisible hit."""
    names = {v: k for k, v in html.entities.html5.items() if k.endswith(";")}
    escapes = []
    for ch in string.ascii_letters + string.digits + string.punctuation:
        if ch in "%&#":
            continue
        escapes += [f"%{ord(ch):02X}", f"&#{ord(ch)};", f"&#x{ord(ch):x};"] + ([f"&{names[ch]}"] if ch in names else [])
    for esc in escapes:
        text = f"word {esc} word a{esc}b"
        assert not ei.layered_spans(text, nm.is_stripped) and not ei.encoded_spans(text, nm.is_stripped), esc


def test_every_rule_only_category_is_named_and_kept_apart_from_list_categories(lists) -> None:
    texts = ["%2526 and &#x2%300B; here", "x 1234567890 y"]
    emitted = {h.category for t in texts for h in gr.scan(t, lists)}
    assert {ei.CATEGORY, ei.LAYERED_CATEGORY} <= emitted
    rule_only = {ei.CATEGORY, ei.LAYERED_CATEGORY, ei.MALFORMED_CATEGORY, gr.lookalike_escape.CATEGORY}
    assert rule_only == set(gr.RULE_CATEGORIES) and not rule_only & set(gr.CATEGORIES)
    assert set(gr.RULE_REASONS) == {ei.ENTRY_ID, ei.LAYERED_ENTRY_ID, ei.MALFORMED_ENTRY_ID,
                                    gr.lookalike_escape.ENTRY_ID}


# ---------------------------------------------------------------------------
# a nested numeric reference counts by its shape, whatever its value

#: nested escapes that assemble an OUT-OF-RANGE numeric reference
OUT_OF_RANGE = [
    "x &#x&#x38;d4567 y",
    "x &#x&#x31;10000; y",
    "x &#&#57;99999999; y",
    "id%3D12345&#&#120;&#99;67890",
]
#: depth-3 token shapes, before a plain word and before id digits (which the
#: assembled reference swallows, out of range)
OUT_OF_RANGE_DEPTH_3 = [
    "x &#x%66%66a%30Eagle y",
    "x &#%786dd Eagle y",
    "x &#x&#x32;0&#x30;&#x66; Eagle y",
    "id%3D12345&#x%66%66a%3067890",
    "id%3D12345&#%786dd67890",
    "id%3D12345&#x&#x32;0&#x30;&#x66;67890",
]
#: the same class by value: a surrogate (hex and decimal), more than 8
#: significant digits, above U+10FFFF with and without ``;``, upper-case X
OUT_OF_RANGE_VARIANTS = [
    "x &#x&#x64;800; y",
    "x &#x&#x44;FFF y",
    "x &#5%35296; y",
    "x &#&#49;234567890 y",
    "x &#x&#x31;000000000; y",
    "x &#x11000%30; y",
    "x &#X&#x31;10000 y",
    "x &#&#x31;114112; y",
    "x &#x%31%31%30%30%30%30; y",
    "x %26#x110000; y",
    "x &#x10000000&#x30; y",  # the decode supplies the 9th digit
    "x &#12345678&#57; y",
]


def test_the_assembled_references_are_ones_no_reading_decodes() -> None:
    """Not vacuous: each assembled reference is out of range, a surrogate or
    over-long, and the shared reader does not decode it."""
    for written in ("&#x8d4567", "&#x110000;", "&#999999999;", "&#xc67890", "&#xd800;", "&#55296;",
                    "&#1234567890", "&#x1000000000;", "&#1114112;"):
        assert eu.reference_at(written, 0) is None, written
        assert ei.layered_spans(f"x {written} y", nm.is_stripped) == [], written


@pytest.mark.parametrize("text", [*OUT_OF_RANGE, *OUT_OF_RANGE_DEPTH_3, *OUT_OF_RANGE_VARIANTS])
def test_a_nested_reference_of_any_value_is_refused_by_the_layered_rule_alone(lists, text, monkeypatch) -> None:
    monkeypatch.setattr(ei, "encoded_spans", lambda *_a: [])
    hits = [h for h in gr.scan(text, lists) if h.entry_id == LAYERED]
    assert hits, text
    for h in hits:
        assert h.category == ei.LAYERED_CATEGORY and h.matched == text[h.start:h.end] and h.matched


@pytest.mark.parametrize("text", [*OUT_OF_RANGE, *OUT_OF_RANGE_VARIANTS])
def test_the_layered_span_is_the_raw_escape(text) -> None:
    (start, end), *_rest = ei.layered_spans(text, nm.is_stripped)
    assert "&" in text[start:end] or "%" in text[start:end]
    assert text[start:end].strip() == text[start:end]


@pytest.mark.parametrize("text", ["x &#x8d4567 y", "x &#x110000; y", "x &#999999999; y", "x &#xd800; y",
                                  "Tom &amp; Jerry", "x &#12345678901 y", "id 12345&67890"])
def test_a_single_layer_reference_of_any_value_is_not_nested(text) -> None:
    assert ei.layered_spans(text, nm.is_stripped) == [], text


# ---------------------------------------------------------------------------
# malformed numeric references

#: each must be refused by the malformed rule alone, with the raw span it reports
MALFORMED_VECTORS = {
    "x 123&#x20&#48;B;4567 y": "&#x20",
    "x 123&#x200&#x42;;4567%2F1 y": "&#x200",
    "id%3D12345&#x20&#48;B;67890": "&#x20",
    "TZ=Zorb&#x20&#48;B;land/Sampleton": "&#x20",
    "TZ=Zorbland&#82&#48;3;/Sampleton": "&#82",
    "x &#x861234567 y": "&#x861234567",
    "x 123&#00082044567%2F1 y": "&#00082044567",
    "&#x123456789": "&#x123456789",
}
#: terminated but no code point: zero, surrogates, above U+10FFFF, upper X
INVALID_VALUES = ["x &#0; y", "x &#x0; y", "x &#xD800; y", "x &#xdfff; y", "x &#55296; y", "x &#57343; y",
                  "x &#x110000; y", "x &#1114112; y", "x &#X110000; y", "x &#x0000000000110000; y",
                  "x &#" + "9" * 5000 + "; y"]
#: no ``&#`` as written; only a decode assembles the malformed reference
ASSEMBLED = ["x %26%2382 y", "x %26#x20 y", "x &#38;#x200 y", "x %26#x110000; y", "x &amp;#xD800; y",
             "x %26%23%38%32%30%33 y"]
#: properly terminated references of real code points, and text with none
TERMINATED = ["Tom said &#39;hi&#39; &#8212; then &#x2014; and &#X2014; left.", "a &#00039; b", "x &#65533; y",
              "x &#x10FFFF; y", "x &#xD7FF; y", "x &#xE000; y", "x &#169; &#x2713; ok",
              "hello world", "C# & F# at R&D, #1 &# x", "100% sure, https://example.org/a%20b?q=1&r=2"]


def _malformed_hits(text, lists):
    return [h for h in gr.scan(text, lists) if h.entry_id == MALFORMED]


@pytest.fixture
def others_disabled(monkeypatch):
    monkeypatch.setattr(ei, "encoded_spans", lambda *_a: [])
    monkeypatch.setattr(ei, "layered_spans", lambda *_a: [])
    monkeypatch.setattr(ei, "decoded_readings", lambda *_a: [])


@pytest.mark.parametrize("text", list(MALFORMED_VECTORS))
def test_a_malformed_reference_is_refused_by_the_rule_alone(lists, text, others_disabled) -> None:
    hits = gr.scan(text, lists)
    assert hits and {h.entry_id for h in hits} == {MALFORMED}, (text, hits)
    for h in hits:
        assert h.category == ei.MALFORMED_CATEGORY and h.matched == text[h.start:h.end]
    assert [h.matched for h in hits] == [MALFORMED_VECTORS[text]]


def test_the_malformed_vectors_need_the_rule(lists, monkeypatch) -> None:
    """Not vacuous: with this rule, the scan of decoded states and the
    strict decode off, every vector is clean, so the malformed rule is what
    refuses them."""
    monkeypatch.setattr(ei, "malformed_spans", lambda *_a: [])
    monkeypatch.setattr(ei, "decoded_readings", lambda *_a: [])
    monkeypatch.setattr(ei, "_DECODES", (ei._percent_pass, ei._reference_pass))
    monkeypatch.setattr(ei, "_strict_reference_pass", lambda chars: (chars, False))
    clear_search_cache()
    assert {t: gr.scan(t, lists) for t in MALFORMED_VECTORS} == {t: [] for t in MALFORMED_VECTORS}


@pytest.mark.parametrize("text", INVALID_VALUES)
def test_a_terminated_reference_with_no_code_point_is_refused(lists, text, others_disabled) -> None:
    hits = _malformed_hits(text, lists)
    assert [h.matched for h in hits] == [text[2:-2]], text


@pytest.mark.parametrize("text", ASSEMBLED)
def test_an_assembled_malformed_reference_is_refused_at_its_raw_span(lists, text, others_disabled) -> None:
    assert not any(ei._is_malformed(m) for m in ei._NUMERIC_PARTS.finditer(text))  # none as written
    hits = _malformed_hits(text, lists)
    assert hits, text
    for h in hits:
        assert h.matched == text[h.start:h.end] and ("&" in h.matched or "%" in h.matched), (text, h)
        assert h.matched.strip() == h.matched


def test_a_stripped_code_point_inside_a_reference_does_not_hide_it(lists) -> None:
    """The raw text is read as written too: ``&#82<U+200B>;`` is malformed
    there, whatever the strip stage would make of it."""
    assert _malformed_hits("x &#82\u200b; y", lists)


@pytest.mark.parametrize("text", ["x &\u200b#x110000; y", "x &#\u00ad82 y", "x &\ufeff#xD800; y"])
def test_one_the_strip_stage_assembles_is_refused(lists, text, others_disabled) -> None:
    """The search's first state, stripped code points removed as written, is
    read too: removing one can assemble a malformed reference."""
    assert not any(ei._is_malformed(m) for m in ei._NUMERIC_PARTS.finditer(text))
    assert _malformed_hits(text, lists), text


def test_the_range_edges(lists) -> None:
    """The last code point and both surrogate neighbours are no malformed
    reference (``&#1114111;`` is seven digits, so the id rule reads it)."""
    for text in ("x &#1114111; y", "x &#0000039; y", "x &#x10FFFF; y", "x &#55295; y", "x &#57344; y", "x &#1; y"):
        assert not _malformed_hits(text, lists), text


@pytest.mark.parametrize("text", [*TERMINATED, *ORDINARY])
def test_terminated_references_and_ordinary_text_stay_clean(lists, text) -> None:
    assert gr.scan(text, lists) == [], text


def test_the_malformed_category_is_rule_only_with_its_reason(lists) -> None:
    (hit,) = gr.scan("x &#x861234567 y", lists)
    assert hit.category == ei.MALFORMED_CATEGORY == MALFORMED and hit.entry_id == ei.MALFORMED_ENTRY_ID
    assert ei.MALFORMED_CATEGORY in gr.RULE_CATEGORIES and ei.MALFORMED_CATEGORY not in gr.CATEGORIES
    assert gr.RULE_REASONS[MALFORMED] == "a malformed numeric reference; write the character plainly"


# ---------------------------------------------------------------------------
# a semicolon-strict decoder, and an encoded ';' completing a reference

#: each with the prefix + encoded ';' the completion rule reports
STRICT_VECTORS = {
    "x 123&amp&#59;shy;4567%2F1 y": "&amp&#59;",
    "x 123&amp&#x3B;shy;4567%2F1 y": "&amp&#x3B;",
    "x 123&amp&semi;shy;4567%2F1 y": "&amp&semi;",
    "x 123&AMP&#59;shy;4567%2F1 y": "&AMP&#59;",
    "x 123&amp&#59;#8203;4567 y": "&amp&#59;",
    "x 123&amp&#59;#x200B;4567 y": "&amp&#59;",
    "x 123&amp&#59;zwj;4567 y": "&amp&#59;",
    "x 123&amp&#59;ZeroWidthSpace;4567 y": "&amp&#59;",
    "x 123&amp&#59;NegativeThinSpace;4567 y": "&amp&#59;",
    "TZ=Zorb&amp&#59;shy;land/Sampleton": "&amp&#59;",
    "TZ=Zorbland&amp&#59;#x200B;/Sampleton": "&amp&#59;",
    "TZ=Zorbland&amp&#59;sol;Sampleton": "&amp&#59;",
    "x 1234567&amp&#59;sol;1 y": "&amp&#59;",
    "TZ=Zorbland&amp&#59;#47;Sampleton": "&amp&#59;",
    "x 123&amp%3Bshy;4567 y": "&amp%3B",
    "x 123&amp%26%2359%3Bshy;4567 y": "&amp%26%2359%3B",
}
#: the direct forms (the last two are nested and percent forms)
STRICT_DIRECT = list(STRICT_VECTORS)[:14]
#: the vectors a strict decoder turns into a bare Area/Place (no invisible)
SLASHED = ("TZ=Zorbland&amp&#59;sol;Sampleton", "TZ=Zorbland&amp&#59;#47;Sampleton")


def _no_strict(monkeypatch) -> None:
    monkeypatch.setattr(ei, "_DECODES", (ei._percent_pass, ei._reference_pass))
    monkeypatch.setattr(ei, "_strict_reference_pass", lambda chars: (chars, False))


@pytest.mark.parametrize("text", list(STRICT_VECTORS))
def test_every_strict_vector_is_refused(lists, text) -> None:
    hits = gr.scan(text, lists)
    assert LAYERED in {h.entry_id for h in hits}, (text, hits)
    for h in hits:
        assert h.matched == text[h.start:h.end]


@pytest.mark.parametrize("text", list(STRICT_VECTORS))
def test_the_completion_rule_alone_refuses_each_at_the_prefix_and_its_semicolon(lists, text, monkeypatch) -> None:
    """Every other rule off, strict decoding off: the encoded ';' completing
    the reference is refused at its raw span."""
    _no_strict(monkeypatch)
    for name in ("encoded_spans", "malformed_spans", "decoded_readings"):
        monkeypatch.setattr(ei, name, lambda *_a: [])
    monkeypatch.setattr(ei, "_nested", lambda *_a: [])
    hits = gr.scan(text, lists)
    assert [h.matched for h in hits if h.entry_id == LAYERED] == [STRICT_VECTORS[text]], (text, hits)


@pytest.mark.parametrize("text", list(STRICT_VECTORS))
def test_the_strict_states_alone_refuse_each(lists, text, monkeypatch) -> None:
    """The completion rule off: the strict states the search visits refuse
    each vector."""
    monkeypatch.setattr(ei, "_completed", lambda *_a: [])
    assert ids(text, lists) - {ID}, text  # more than the id digits some vectors leave bare


@pytest.mark.parametrize("text", SLASHED)
def test_a_strict_state_is_scanned_with_the_list_entries(lists, text, monkeypatch) -> None:
    """Only the decoded-state scan on: a strict path spelling a bare
    Area/Place is refused by the list entry itself."""
    monkeypatch.setattr(ei, "_completed", lambda *_a: [])
    for name in ("encoded_spans", "layered_spans", "malformed_spans"):
        monkeypatch.setattr(ei, name, lambda *_a: [])
    hits = gr.scan(text, lists)
    assert {h.entry_id for h in hits} == {AREA}, (text, hits)
    assert all(h.matched == text[h.start:h.end] for h in hits)


def test_the_strict_vectors_need_the_strict_decode_or_the_completion_rule(lists, monkeypatch) -> None:
    """Not vacuous: with strict decoding and the completion rule off, every
    vector but the bare-digit one is clean."""
    _no_strict(monkeypatch)
    monkeypatch.setattr(ei, "_completed", lambda *_a: [])
    found = {t: ids(t, lists) for t in STRICT_DIRECT}
    assert found == {t: ({ID} if t == "x 1234567&amp&#59;sol;1 y" else set()) for t in STRICT_DIRECT}


def test_the_strict_reader_reads_only_terminated_references() -> None:
    read = ei._strict_reference_at
    assert read("&amp&#59;", 0) is None and read("&amp&#59;", 4) == (5, ";")
    assert read("&amp;x", 0) == (5, "&") and read("&AMP;", 0) == (5, "&") and read("&#x3B;", 0) == (6, ";")
    assert read("&#82&#48;3;", 0) is None and read("&ampx;", 0) is None and read("&shy", 0) is None
    assert ei.MAX_PASSES == 8


def test_strict_follows_eager_in_one_sequence() -> None:
    """Every ORDER of the three decodes, not just alternating chains: only an
    eager pass (``&#38`` read at once) then three strict passes reach U+00AD
    here, so the backstop's span needs the full sequence search."""
    text = "x &#38amp&#38;#59;shy; y"
    assert ei.encoded_spans(text, gr.is_stripped) == [(2, 22)]


@pytest.mark.parametrize("text", [*CLEAN_URLS, *ORDINARY])
def test_urls_and_bare_semicolonless_references_stay_clean(lists, text) -> None:
    assert gr.scan(text, lists) == [], text


_STRICT = re.compile(r"&(#[xX][0-9A-Fa-f]+|#[0-9]+|[A-Za-z][A-Za-z0-9]*);")


def _strict(text: str) -> str:
    """An independent semicolon-strict decoder."""
    def one(m):
        g = m.group(1)
        if g[0] == "#":
            return chr(int(g[2:], 16) if g[1] in "xX" else int(g[1:]))
        return html.entities.html5.get(g + ";", m.group(0))

    return _STRICT.sub(one, text)


def _strict_oracle(text: str) -> set[str]:
    """Every state of up to five strict or percent decodes."""
    states, frontier = {text}, {text}
    for _ in range(5):
        frontier = {f(s) for s in frontier for f in (_strict, urllib.parse.unquote)} - states
        states |= frontier
    return states


PREFIXES = ["&amp", "&AMP", "&#38", "&#x26"]
SEMIS = ["&#59;", "&#x3B;", "&#X3b;", "&semi;", "%3B", "&#0059;"]
TAILS = ["shy;", "#8203;", "#x200B;", "zwj;", "ZeroWidthSpace;", "NegativeThinSpace;", "#173;"]
STRICT_SHAPES = ["x 123{}4567 y", "TZ=Zorb{}land/Sampleton"]
SLASH_TAILS = ["sol;", "#47;", "#x2F;"]
GENERATED = sorted(
    random.Random(SEED).sample(
        [s.format(p + e + t) for p, e, t, s in itertools.product(PREFIXES, SEMIS, TAILS, STRICT_SHAPES)], 48)
    + [f"TZ=Zorbland{p}{e}{t}Sampleton" for p, e, t in itertools.product(PREFIXES, SEMIS[:3], SLASH_TAILS)][::3])


@pytest.mark.parametrize("text", GENERATED)
def test_a_generated_strict_vector_spells_it_and_is_refused(lists, text) -> None:
    states = _strict_oracle(text)
    assert any(gr.is_stripped(ch) for s in states for ch in s) or any("Zorbland/Sampleton" in s for s in states)
    assert LAYERED in ids(text, lists), text
