"""The word rule: words first, digit-free edges, invisibles, drawn gaps and barriers.

- A quote counts only if its first and last words hold a letter and no digit of
  any kind; numbers inside the quote are compared whole, with both neighbours
  inside the quote.
- Words are split on the ORIGINAL whitespace before any normalisation, so
  normalisation can never create or remove a word boundary.
- Default-ignorables are removed inside words, except the bidi controls and the
  drawn ones; a page holding a bidi control counts no quote.
- A barrier in page text is the empty word, and so is a page word glued to it.

The negative controls are one table in test_quote_verifier.py. This file holds
the positive controls and the generated (scan-every-character) pins."""

import unicodedata

import pytest

from coleoid_publishing.quote import barrier, ignorable
from coleoid_publishing.quote import verifier as quote

from .test_quote_verifier import ABSTRACT, PUBLISHED

T = "Across all sampled field sites the false positive rate stayed below"
U = "the measured gain in throughput across all of our production clusters"


def verified(q, page):
    return quote.match(q, page) == quote.VERIFIED


def refused(q, page):
    """Long enough to count (so only the match rule can refuse it), and not
    verified."""
    assert len(quote.normalise(q)) >= quote.MIN_BINDING_CHARS, q
    return not verified(q, page)


def every_code_point():
    return ignorable.all_code_points()


# --- positive controls --------------------------------------------------------------------

def test_exact_abstract_quote_verifies_and_counts():
    s, why = quote.assess(ABSTRACT, f"Abstract. {ABSTRACT} We evaluate the strategy.")
    assert (s, why) == (quote.VERIFIED, None)
    assert quote.counts({"quote_status": s, "quote_chars": len(quote.normalise(ABSTRACT))})


@pytest.mark.parametrize("q", PUBLISHED)
@pytest.mark.parametrize("before,after", [
    ("As the authors put it, ", " That is the whole of the claim."),
    ("They write: “", "” and then move on to the evaluation."),
    ("(", ") is how the docs describe it."),
    ("The abstract reads ", ", according to the paper."),
])
def test_published_quotes_verify_inside_sentence_text(q, before, after):
    # none of these honest quotes starts or ends on a number, so the edge rule costs none of them
    page = f"Some context before this. {before}{q}{after} More text follows here (see Section 2)."
    assert quote.edge_word(quote.words(q)[0]) and quote.edge_word(quote.words(q)[-1])
    assert verified(q, page)


def test_quote_ending_at_a_sentence_end_verifies():
    page = "Faulty changes are still reported back to developers. The next sentence starts here."
    assert verified("Faulty changes are still reported back to developers.", page)
    assert verified("Faulty changes are still reported back to developers", page)


def test_quote_starting_after_an_opening_parenthesis_or_quote_verifies():
    page = ("The first stage (parsing runs in a separate process from the scheduler) is cheap. "
            "He said “the cache is the queue and the graph is the scheduler” in the talk.")
    assert verified("parsing runs in a separate process from the scheduler", page)
    assert verified("parsing runs in a separate process from the scheduler)", page)
    assert verified("(parsing runs in a separate process from the scheduler", page)
    assert verified("the cache is the queue and the graph is the scheduler", page)


@pytest.mark.parametrize("q", [
    "the strategy reduces the total infrastructure cost of testing code changes by a factor of two, while",
    "while guaranteeing that over 95% of individual test failures and over 99.9% of faulty changes",
    "over 95% of individual test failures",  # short: found, so capped at near, never counted
])
def test_a_number_in_the_middle_of_a_quote_verifies(q):
    page = f"Abstract. {ABSTRACT} We evaluate the strategy."
    expected = quote.VERIFIED if len(quote.normalise(q)) >= quote.MIN_BINDING_CHARS else quote.NEAR
    assert quote.match(q, page) == expected


def test_fullwidth_digit_page_verifies_an_ascii_middle_number():
    page = "Throughput improved １０２ times over the baseline system in all of our tests."
    assert verified("Throughput improved 102 times over the baseline system", page)


@pytest.mark.parametrize("sep", [" ", " ", " ", " ", " "])
def test_a_grouped_number_in_the_middle_verifies_with_either_space(sep):
    page = f"In the spring the flood displaced 2{sep}500{sep}000 people across the whole of the basin."
    assert verified("the flood displaced 2 500 000 people across the whole of the basin", page)
    assert verified(f"the flood displaced 2{sep}500{sep}000 people across the whole", page)
    assert not verified("the flood displaced 2 500 people across the whole of the basin", page)


def test_a_changed_number_or_an_added_negation_never_counts():
    page = ("Deployed in production, the strategy reduces the total infrastructure cost of testing "
            "code changes by a factor of two, while still catching faulty changes.")
    for q in ("the strategy reduces the total infrastructure cost of testing code changes by a factor of ten",
              "the strategy does not reduce the total infrastructure cost of testing code changes by a factor of two"):
        s = quote.match(q, page)
        assert s != quote.VERIFIED
        assert not quote.counts({"quote_status": s, "quote_chars": len(quote.normalise(q))})


def test_an_em_dash_separates_words_as_a_word_of_its_own():
    page = "Latency fell—sharply—after the change to the batching layer in production."
    assert quote.words("fell—sharply") == ["fell", "-", "sharply"]
    assert verified("sharply—after the change to the batching layer in production.", page)
    assert verified("after the change to the batching layer in production", page)
    assert verified("Latency fell - sharply - after the change to the batching layer", page)
    assert not verified("Latency fell sharply after the change to the batching layer", page)


def test_every_character_whose_nfkc_is_an_em_dash_or_bar_splits_as_one():
    nfkc_dashes = {c for c in every_code_point() if unicodedata.normalize("NFKC", c) in ("—", "―")}
    assert nfkc_dashes == set(quote.EM_DASHES)
    for c in quote.EM_DASHES:
        assert quote.words(f"abc{c}0.3") == ["abc", "-", "0.3"], hex(ord(c))


def test_a_correct_quote_also_found_mid_word_earlier_verifies():
    page = ("At first it was impossible to reproduce the result on the original hardware. Later it "
            "became possible to reproduce the result on the original hardware.")
    q = "possible to reproduce the result on the original hardware"
    assert quote.find(quote.words(q), quote.words(page)) == len(page[:page.rfind("possible")].split())
    assert verified(q, page)


def test_one_word_quote_takes_both_strips():
    w = "pneumonoultramicroscopicsilicovolcanoconiosis-like"
    assert quote.find(quote.words(w), quote.words(f'he said ("{w}"), twice')) == 2
    assert quote.find(quote.words(w), quote.words(f"he said x{w}, twice")) == -1
    assert quote.find(quote.words(w), quote.words(f"he said ({w}s, twice")) == -1


# --- the punctuation lists are the ONLY strippable characters --------------------------------

@pytest.mark.parametrize("glued", [")", "]", "}", '"', "'", ",", ".", ";", ":", "!", "?", ".)", '",'])
def test_listed_closing_punctuation_may_follow_the_last_word(glued):
    assert verified(f"{U} grew", f"{U} grew{glued} and so on.")


@pytest.mark.parametrize("glued", ["(", "[", "{", '"', "'", '("', "“", "«", "（"])
def test_listed_opening_punctuation_may_precede_the_first_word(glued):
    assert verified(f"most of {U}", f"It was {glued}most of {U}.")


@pytest.mark.parametrize("glued", ["-", "^", "%", "°", "*", "/", "+", "~", "²", "#", "'s", "x", "[12]"])
def test_nothing_but_closing_punctuation_may_follow_the_last_word(glued):
    assert refused(f"{U} grew", f"{U} grew{glued} to fifteen in the end.")


@pytest.mark.parametrize("glued", ["-", "+", "~", "<", "≈", "$", "#", "/", "×", ".", "x", "´"])
def test_nothing_but_opening_punctuation_may_precede_the_first_word(glued):
    assert refused(f"most of {U}", f"It was {glued}most of {U}.")


# --- the edge rule ----------------------------------------------------------------------------

def test_every_numeric_character_disqualifies_an_edge_word():
    numeric = [c for c in every_code_point() if unicodedata.category(c)[0] == "N"]
    assert len(numeric) > 1000
    assert [c for c in numeric if quote.edge_word(quote.words(f"word{c}")[0])] == []


def test_a_character_that_folds_to_a_digit_disqualifies_an_edge_word():
    folds = [c for c in every_code_point() if quote.folds_to_digit(c)]
    assert "㏩" in folds and "²" in folds  # a telegraph symbol (So) and a superscript (No)
    assert [c for c in folds if quote.edge_word(f"word{c}".casefold())] == []


@pytest.mark.parametrize("w,ok", [
    ("percent", True), ("factor", True), ("x", True), ("non-trivial", True), ("(most", True),
    ("10", False), ("10.", False), ("'95", False), ("2024.", False), ("m²", False), ("h2o", False),
    ("-", False), ("+", False), ("^", False), ("%", False), ("×", False), ("...", False), ("", False),
])
def test_edge_word(w, ok):
    assert quote.edge_word(w) is ok


@pytest.mark.parametrize("q", [
    f"{T} 10^-6 per read in every run",              # starts on words, ends on words: fine
    "10^-6 per read in every run, across the whole of the fleet",
    f"{T} 10^-6",
])
def test_found_quote_on_a_number_edge_is_near_with_the_fixed_reason(q):
    page = f"{T} 10^-6 per read in every run, across the whole of the fleet."
    status, why = quote.assess(q, page)
    if q.startswith("10") or q.endswith("6"):
        assert (status, why) == (quote.NEAR, quote.NUMBER_EDGE)
        assert quote.why_not_counted({"quote_status": status, "near_reason": why,
                                      "quote_chars": len(quote.normalise(q))}) == quote.NUMBER_EDGE
    else:
        assert (status, why) == (quote.VERIFIED, None)


def test_first_edge_and_last_edge_are_each_checked():
    page = "Overall 10 percent of the users in the river basin saw the outage on 12 May."
    assert quote.assess("10 percent of the users in the river basin saw the outage", page) == (quote.NEAR, quote.NUMBER_EDGE)
    assert quote.assess("percent of the users in the river basin saw the outage on 12", page) == (quote.NEAR, quote.NUMBER_EDGE)
    assert quote.assess("percent of the users in the river basin saw the outage on", page) == (quote.VERIFIED, None)


# --- word boundaries never come from normalisation ----------------------------------------

NFKC_SPACES = [c for c in every_code_point()
               if not c.isspace() and any(x.isspace() for x in unicodedata.normalize("NFKC", c))]


def test_the_nfkc_space_characters_are_generated_not_hand_listed():
    assert "´" in NFKC_SPACES and "‾" in NFKC_SPACES
    if unicodedata.unidata_version == "15.0.0":
        assert len(NFKC_SPACES) == 52


@pytest.mark.parametrize("c", NFKC_SPACES, ids=[f"U+{ord(c):04X}" for c in NFKC_SPACES])
def test_a_character_nfkc_spaces_never_splits_a_word(c):
    page = f"In the study most patients with the condition can{c}t recover fully without the treatment."
    assert len(quote.words(f"can{c}t")) == 1
    assert refused("In the study most patients with the condition can", page)
    assert refused("t recover fully without the treatment and the rest", page)
    assert verified(f"most patients with the condition can{c}t recover fully", page)  # copied as written
    num = f"In the study the annual cost per patient was 10{c}000 francs for the treatment."
    assert refused("In the study the annual cost per patient was 10", num)


def test_acute_apostrophe_is_not_a_straight_apostrophe():
    page = "In the study most patients with the condition can´t recover fully without the treatment."
    assert not verified("most patients with the condition can't recover fully", page)


def test_ogham_space_mark_is_drawn_so_it_stays_inside_its_word():
    assert not ignorable.blank(" ") and ignorable.blank(" ") and ignorable.blank("　")
    assert quote.words("a b c") == ["a b", "c"]
    blanks = [c for c in every_code_point() if c.isspace()]
    assert [c for c in blanks if len(quote.words(f"a{c}b")) != 2] == [" "]


# --- default-ignorables removed inside words; bidi controls never ----------------------------
# (nor the DRAWN ones, which are word boundaries: below)

DI = [c for c in every_code_point() if ignorable.default_ignorable(c) and not ignorable.bidi_control(c)
      and not ignorable.drawn(c)]
BIDI = [c for c in every_code_point() if ignorable.bidi_control(c)]


def test_every_hidden_default_ignorable_inside_a_word_is_removed():
    page = "It is im{}possible to reproduce the result on the original hardware, says the team."
    honest = "It is impossible to reproduce the result on the original hardware"
    split = "possible to reproduce the result on the original hardware, says the team"
    assert len(DI) > 4000
    for c in DI:
        p = page.format(c)
        assert quote.invisible(c), hex(ord(c))
        assert quote.words(f"im{c}possible") == ["impossible"], hex(ord(c))
        assert verified(honest, p), hex(ord(c))
        assert not verified(split, p), hex(ord(c))


def test_default_ignorables_in_the_quote_are_removed_too():
    page = "It is impossible to reproduce the result on the original hardware."
    assert verified("It is im​­͏️possible to reproduce the result on the original", page)


def test_a_word_of_only_invisibles_is_no_word():
    assert quote.words("was ​͏ 5") == ["was", "5"]


@pytest.mark.parametrize("c", BIDI, ids=[f"U+{ord(c):04X}" for c in BIDI])
def test_a_bidi_control_is_never_removed_and_its_page_counts_no_quote(c):
    assert not quote.invisible(c)
    assert quote.words(f"a{c}b") == [f"a{c}b"]
    page = (f"It is impossible to reproduce the result on the original hardware. "
            f"Elsewhere the rate was {c}52 percent.")
    q = "It is impossible to reproduce the result on the original hardware."
    assert quote.assess(q, page) == (quote.NEAR, quote.BIDI)
    assert quote.assess(q, page.replace(c, "")) == (quote.VERIFIED, None)
    assert quote.why_not_counted({"quote_status": "near", "near_reason": quote.BIDI,
                                  "quote_chars": 99}) == quote.BIDI


# --- folds between characters a reader tells apart ----------------------------------------

def test_en_dash_and_minus_sign_never_fold_into_each_other():
    page = "Across every site the measured range was 10 – 15 percent for all of the patients."
    assert not verified("the measured range was 10 − 15 percent for all of the patients", page)
    page = "Across every site the measured change was 10 − 15 percent for all of the patients."
    assert not verified("the measured change was 10 – 15 percent for all of the patients", page)
    assert not verified("the measured change was 10 - 15 percent for all of the patients", page)
    assert verified("the measured change was 10 − 15 percent for all of the patients", page)
    # hyphen, en dash and figure dash still read as one dash
    page = "Across every site the measured range was 10–15 percent for all of the patients."
    assert verified("the measured range was 10-15 percent for all of the patients", page)


def test_numero_sign_never_folds_to_the_word_no():
    page = "In the follow-up visits the scan showed № change in the size of the tumour at all."
    assert not verified("the scan showed no change in the size of the tumour at all", page)
    assert verified("the scan showed № change in the size of the tumour at all", page)


def test_symbols_that_nfkc_spells_with_letters_are_kept():
    for c in "№™℡℃㎏ⓐ⒜":
        assert quote.normalise(f"x {c} y") == f"x {c} y", hex(ord(c))
    # letters still fold: a ligature, full-width letters
    assert quote.normalise("ﬁne ａｂ") == "fine ab"


# --- drawn default-ignorables: a word boundary, never removed --------------------------------
# A browser draws the four Hangul fillers as a wide blank gap and the shorthand format controls
# as a glyph, so a page SHOWING "now here" must not verify "nowhere".

DRAWN = [chr(o) for o in (0x115F, 0x1160, 0x3164, 0xFFA0, 0x1BCA0, 0x1BCA1, 0x1BCA2, 0x1BCA3)]
FILLERS = DRAWN[:4]
CURE = ("A cure for this disease is now{}here to be found in the published literature, "
        "according to the review of all the trials.")
NOWHERE = "A cure for this disease is nowhere to be found in the published literature"
NOW_HERE = "A cure for this disease is now here to be found in the published literature"


def test_every_default_ignorable_between_two_letters_is_a_boundary_stripped_or_kept():
    # each default-ignorable code point between two letters: a drawn one splits the word, a
    # bidi control stays in it, every other one is removed
    table = {}
    every_di = [c for c in every_code_point() if ignorable.default_ignorable(c)]
    for c in every_di:
        w = quote.words(f"now{c}here")
        if ignorable.bidi_control(c):
            table[ord(c)] = "kept" if w == [f"now{c}here"] else w
        else:
            table[ord(c)] = {("now", "here"): "boundary", ("nowhere",): "stripped"}[tuple(w)]
    assert {o for o, v in table.items() if v == "boundary"} == {ord(c) for c in DRAWN}
    assert all(v in ("boundary", "stripped", "kept") for v in table.values())
    assert sum(v == "kept" for v in table.values()) == len(BIDI)
    assert sum(v == "stripped" for v in table.values()) == len(every_di) - len(DRAWN) - len(BIDI)


@pytest.mark.parametrize("c", DRAWN, ids=lambda c: f"U+{ord(c):04X}")
def test_a_drawn_character_splits_a_word_and_is_never_removed(c):
    assert not quote.invisible(c)
    assert quote.words(f"now{c}here") == ["now", "here"]
    assert quote.words(f"{c}now here{c}") == ["now", "here"]
    assert quote.normalise(f"im{c}possible") == "im possible"


@pytest.mark.parametrize("o", [0x2065, 0xFFF0, 0xFFF8, 0xE0000, 0xE0002, 0xE01F0, 0xE0FFF, 0x200B,
                               0x034F, 0x17B4, 0xFE0F, 0x180E, 0x1D173])
def test_hidden_default_ignorables_stay_removed(o):
    # drawn with zero width: the reader sees "impossible"
    assert quote.words(f"im{chr(o)}possible") == ["impossible"]


@pytest.mark.parametrize("c", DRAWN, ids=lambda c: f"U+{ord(c):04X}")
def test_now_filler_here_never_verifies_nowhere(c):
    page = CURE.format(c)
    assert quote.match(NOWHERE, page) != quote.VERIFIED and not quote.counts(quote.check(NOWHERE, page))
    assert quote.counts(quote.check(NOW_HERE, page))  # what the reader sees


@pytest.mark.parametrize("c", FILLERS, ids=lambda c: f"U+{ord(c):04X}")
def test_not_filler_able_never_verifies_notable(c):
    page = f"The effect was not{c}able to be measured in any of the patients we followed."
    q = "The effect was notable to be measured in any of the patients we followed"
    assert quote.match(q, page) != quote.VERIFIED and not quote.counts(quote.check(q, page))


@pytest.mark.parametrize("c", FILLERS, ids=lambda c: f"U+{ord(c):04X}")
def test_a_filler_inside_a_number_splits_it(c):
    # 1<filler>5 is drawn as "1 5": two words, never the number 15
    page = f"The new treatment costs 1{c}5 dollars a day for every patient in the trial."
    q = "The new treatment costs 15 dollars a day for every patient in the trial"
    assert quote.words(f"1{c}5") == ["1", "5"]
    assert quote.match(q, page) != quote.VERIFIED and not quote.counts(quote.check(q, page))


# --- barriers in page text --------------------------------------------------------------------

POS = "the trial found the new drug is safe for young children"


def test_the_barrier_characters_are_nul_and_soh():
    assert (barrier.BARRIER, barrier.RAISED) == ("\x00", "\x01")
    assert (quote.BARRIER, quote.RAISED) == (barrier.BARRIER, barrier.RAISED)


@pytest.mark.parametrize("text,want", [
    ("is \x00 safe", ["is", "", "safe"]),
    ("is\x00safe", ["", "", ""]),
    ("safe\x00 now", ["", "", "now"]),
    ("now \x00safe", ["now", "", ""]),
    ("children.\x00 Later", ["children.", "", "later"]),
    ("children,\x00 later", ["children,", "", "later"]),
    ("(\x00x", ["", "", ""]),
    ("\x00(safe", ["", "(safe"]),
    ("\x00“safe", ["", '"safe']),
    ("can'\x00 help", ["", "", "help"]),          # an apostrophe glues: "can'" + "t"
    ("non-\x00 safe", ["", "", "safe"]),
    ("a \x00\x00 b", ["a", "", "", "b"]),
    ("safe​\x00 x", ["", "", "x"]),           # an invisible between does not unglue it
])
def test_barrier_words(text, want):
    assert quote.words(text, barriers=True) == want


@pytest.mark.parametrize("text,want", [
    # raised content: a word glued to it is the empty word whatever punctuation touches it
    ("is \x01 safe", ["is", "", "safe"]),
    ("effect.\x01 Later", ["", "", "later"]),
    ("five,\x01 points", ["", "", "points"]),
    ("\x01(safe", ["", ""]),
    ("x\x01y", ["", "", ""]),
])
def test_raised_barrier_words(text, want):
    assert quote.words(text, barriers=True) == want


def test_a_quote_ending_on_punctuation_glued_to_raised_content_is_refused():
    # "effect.<sup>12</sup>" refuses a quote ending on "effect.", as a glued "[12]" does
    q = "the new treatment had a large and lasting effect."
    assert quote.match(q, "Overall the new treatment had a large and lasting effect.\x00 Later.") == quote.VERIFIED
    assert quote.match(q, "Overall the new treatment had a large and lasting effect.\x01 Later.") != quote.VERIFIED


def test_a_quote_is_never_read_with_barriers():
    assert quote.words("is \x00 safe") == ["is", "\x00", "safe"]  # a quote's NUL is a character, not ""
    assert quote.assess("the trial found the new drug is \x00 safe for young children",
                        "the trial found the new drug is \x00 safe for young children")[0] == quote.NOT_FOUND


@pytest.mark.parametrize("page,q,status", [
    ("Overall, the trial found the new drug is \x00 safe for young children.", POS, quote.NOT_FOUND),
    ("Overall, the trial found the new drug is safe for young children \x00 and more.", POS, quote.VERIFIED),
    ("\x00 the trial found the new drug is safe for young children.", POS, quote.VERIFIED),
    ("\x00the trial found the new drug is safe for young children.", POS, quote.NOT_FOUND),
    ("the trial found the new drug is safe for young children\x00", POS, quote.NOT_FOUND),
    ("the trial found the new drug is safe for young children.\x00", POS + ".", quote.VERIFIED),
])
def test_assess_reads_barriers_in_the_page(page, q, status):
    assert quote.assess(q, page)[0] == status


def test_groups_are_the_words_split_where_whitespace_is():
    t = "In 2.5\x00 million, five.\x00 \x00(six  seven"
    gs = quote.groups(t, barriers=True)
    assert [w for g in gs for w in g] == quote.words(t, barriers=True)
    assert gs == [["in"], ["", ""], ["million,"], ["five.", ""], ["", "(six"], ["seven"]]
    assert quote.groups("a b\x00c", barriers=False) == [["a"], ["b\x00c"]]
