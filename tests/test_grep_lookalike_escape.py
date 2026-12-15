"""The look-alike escape character rule (:mod:`coleoid_publishing.grep.lookalike_escape`).

A character that is not itself one of ``& # % ; / \\`` but that some Unicode
normalization (NFC, NFD, NFKC or NFKD) turns into one, or into text holding
one, composes with reference and percent decoding: ``&sol`` then U+037E GREEK
QUESTION MARK reads as ``&sol;`` after any NFC, so as ``/``; the fullwidth
``&`` ``#`` ``%`` do the same under NFKC. The rule refuses every such
character at its raw span, wherever it stands, and on every state the grep
scans (raw, normalised and decoded), so one written through an escape layer
the grep decodes is refused at the raw span of that escape.

The set is DERIVED at import by scanning every code point; the test re-derives
it with an independent brute-force oracle.

Every vector is invented (see ``tests/_grep_readings_shared.py``).
"""

from __future__ import annotations

import sys
import unicodedata

import pytest

from coleoid_publishing.grep import lookalike_escape as le
from coleoid_publishing.grep import runner as gr
from coleoid_publishing.grep.cli import main
from tests._grep_readings_shared import (
    CLEAN_URLS, GREP2, GREP2_PRIVATE, ORDINARY, clear_search_cache, load_fake_lists,
)

RULE = le.ENTRY_ID

#: each vector with the look-alike's raw (start, end)
RAW_VECTORS = {
    "TZ=Zorbland&sol\u037eSampleton": (15, 16),
    "x 123&ZeroWidthSpace\u037e4567 y": (20, 21),
    "TZ=Zorbland\uff06sol;Sampleton": (11, 12),
    "TZ=Zorbland&\uff0347;Sampleton": (12, 13),
    "TZ=Zorbland\uff052FSampleton": (11, 12),
}
#: a look-alike whose NFKC only HOLDS a slash: U+2100 is ``a/c``, so NFKC
#: turns ``Quuxi<U+2100>...`` into an Area/Place
HOLDING = {"TZ=Quuxi\u2100ampleton": (8, 9), "TZ=Quuxi\u2100Sampleton": (8, 9)}
#: common look-alikes, each with the ASCII character it stands for
NAMED = {"\u037e": ";", "\uff06": "&", "\uff03": "#", "\uff05": "%", "\uff1b": ";", "\uff0f": "/", "\uff3c": "\\"}
PROSE = [
    "We met at noon; the plan was simple & quick, 100% done by three.",
    "Read sections 2/3 and 4\\5 of the guide, item #7 first; then rest.",
    "Caf\u00e9 menus, na\u00efve r\u00e9sum\u00e9s, \u00bd cup of flour \u2014 and a \u2018quote\u2019 or two\u2026",
]

#: an encoded look-alike, each with the raw span of its escape
ENCODED_VECTORS = {
    "TZ=Zorbland&sol&#x37e;Sampleton": (15, 22),
    "TZ=Zorbland&#xff06;sol;Sampleton": (11, 19),
    "TZ=Zorbland%EF%BC%86sol;Sampleton": (11, 20),
    "x 12345&#65286;shy;67890 y": (7, 15),
    "x 12345%EF%BC%86shy;67890 y": (7, 16),
}
#: one escape layer the decode search already decodes, each turning a character into its escape
ENCODINGS = {
    "decimal": lambda ch: f"&#{ord(ch)};",
    "hex": lambda ch: f"&#x{ord(ch):x};",
    "percent": lambda ch: "".join(f"%{b:02X}" for b in ch.encode("utf-8")),
}
#: the slash and invisible spellings an escape character of is swapped for its look-alike
SPELLINGS = ("/", "\\/", "&sol;", "&#47;", "&#x2F;", "%2F",
             "&shy;", "&#173;", "&#xAD;", "%C2%AD", "&ZeroWidthSpace;", "&#8203;", "&#x200B;")
#: beside an Area/Place, and inside an id
PLACES = (("TZ=Zorbland", "Sampleton"), ("x 12345", "67890 y"))


@pytest.fixture(scope="module")
def lists():
    return load_fake_lists()


@pytest.fixture(autouse=True)
def _fresh_search():
    clear_search_cache()
    yield
    clear_search_cache()


def _oracle() -> set[str]:
    """Every code point, one at a time, through all four forms."""
    found = set()
    for cp in range(sys.maxunicode + 1):
        ch = chr(cp)
        if ch not in le.TARGETS and any(le.TARGETS & set(unicodedata.normalize(f, ch))
                                        for f in ("NFC", "NFD", "NFKC", "NFKD")):
            found.add(ch)
    return found


def _rule_spans(text: str, lists) -> set[tuple[int, int]]:
    return {(h.start, h.end) for h in gr.scan(text, lists) if h.entry_id == RULE and h.category == le.CATEGORY}


# ---------------------------------------------------------------------------
# the derived set, and a raw look-alike


def test_the_set_is_every_lookalike_and_holds_the_common_ones() -> None:
    assert le.LOOKALIKES == _oracle()
    for ch, ascii_ch in NAMED.items():
        assert ch in le.LOOKALIKES and unicodedata.normalize("NFKC", ch) == ascii_ch
    assert "\u037e" in le.LOOKALIKES and unicodedata.normalize("NFC", "\u037e") == ";"
    assert not le.LOOKALIKES & le.TARGETS


@pytest.mark.parametrize("text", [*RAW_VECTORS, *HOLDING])
def test_a_raw_lookalike_is_the_only_hit_at_its_raw_span(lists, text) -> None:
    s, e = {**RAW_VECTORS, **HOLDING}[text]
    hits = gr.scan(text, lists)
    assert [(h.entry_id, h.category, h.start, h.end, h.matched) for h in hits] == [
        (RULE, le.CATEGORY, s, e, text[s:e])]


@pytest.mark.parametrize("ch", sorted(le.LOOKALIKES), ids=lambda c: f"U+{ord(c):04X}")
def test_every_lookalike_is_refused_wherever_it_stands(lists, ch) -> None:
    for text, at in ((ch, 0), (f"plain words {ch} here", 12), (f"TZ=Zorbland{ch}Sampleton", 11)):
        hits = [h for h in gr.scan(text, lists) if h.entry_id == RULE]
        assert [(h.start, h.end, h.category) for h in hits] == [(at, at + 1, le.CATEGORY)], (hex(ord(ch)), text)


@pytest.mark.parametrize("text", [*PROSE, *ORDINARY, *CLEAN_URLS])
def test_ordinary_prose_and_ascii_escapes_stay_clean(lists, text) -> None:
    assert gr.scan(text, lists) == []


def test_the_category_is_a_rule_category_with_its_plain_reason() -> None:
    assert le.CATEGORY in gr.RULE_CATEGORIES and le.CATEGORY not in gr.CATEGORIES
    assert gr.RULE_REASONS[RULE] == "use the plain ASCII character"


def test_evaluate_and_the_cli_refuse_and_print_the_reason(tmp_path, capsys) -> None:
    draft = tmp_path / "draft.md"
    draft.write_text("TZ=Zorbland&sol\u037eSampleton\n", encoding="utf-8")
    result = gr.evaluate(draft, lists_dir=GREP2, private_path=GREP2_PRIVATE)
    assert result.exit_code == gr.EXIT_HITS
    assert "use the plain ASCII character" in gr.render_text(result, draft)
    rc = main(["--file", str(draft), "--lists-dir", str(GREP2), "--private-list", str(GREP2_PRIVATE)])
    out = capsys.readouterr().out
    assert rc == gr.EXIT_HITS
    assert out.startswith("REFUSED:") and RULE in out and "use the plain ASCII character" in out


# ---------------------------------------------------------------------------
# a look-alike written through one escape layer


def _targets(ch: str) -> set[str]:
    """The escape characters some normalization turns ``ch`` into (or into text holding)."""
    return {t for f in ("NFC", "NFD", "NFKC", "NFKD") for t in unicodedata.normalize(f, ch) if t in le.TARGETS}


def _generated() -> list[tuple[str, int, int]]:
    """Every encoding x every look-alike x every spelling position holding one
    of the look-alike's targets x both places: ``(text, start, end)``, the
    span being the encoded look-alike's."""
    out = []
    for enc in ENCODINGS.values():
        for ch in sorted(le.LOOKALIKES):
            for spelling in SPELLINGS:
                for i, c in enumerate(spelling):
                    if c not in _targets(ch):
                        continue
                    escape = enc(ch)
                    for before, after in PLACES:
                        text = before + spelling[:i] + escape + spelling[i + 1:] + after
                        start = len(before) + i
                        out.append((text, start, start + len(escape)))
    return out


GENERATED = _generated()


@pytest.mark.parametrize("text", list(ENCODED_VECTORS))
def test_an_encoded_lookalike_is_refused_at_the_escape(lists, text) -> None:
    assert gr.scan(text, lists)
    assert ENCODED_VECTORS[text] in _rule_spans(text, lists)


def test_the_generator_covers_every_lookalike_encoding_and_place() -> None:
    covered = {(ch, name) for name, enc in ENCODINGS.items() for ch in le.LOOKALIKES
               if any(enc(ch) in text for text, _s, _e in GENERATED)}
    assert covered == {(ch, name) for name in ENCODINGS for ch in le.LOOKALIKES}
    assert all(any(text.startswith(before) for text, _s, _e in GENERATED) for before, _a in PLACES)


@pytest.mark.parametrize("text,start,end", GENERATED)
def test_every_generated_encoded_lookalike_is_refused_at_the_escape(lists, text, start, end) -> None:
    assert (start, end) in _rule_spans(text, lists), text


def test_a_raw_lookalike_is_still_refused_at_its_own_span(lists) -> None:
    assert _rule_spans("TZ=Zorbland&sol\u037eSampleton", lists) == {(15, 16)}


def test_ascii_escapes_of_the_same_shape_stay_clean_of_the_rule(lists) -> None:
    for text in ("TZ=Zorbland&sol&#59;Sampleton", "x 12345&#38;shy;67890 y", "a &#59; b %3B c &#x26; d"):
        assert not _rule_spans(text, lists), text
