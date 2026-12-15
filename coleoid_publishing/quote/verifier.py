"""Quote match, deterministic: does a quote really appear on a page?

WORDS FIRST: page text and quote are split into WORDS on their ORIGINAL
whitespace (``str.split()``'s set, but for U+1680 OGHAM SPACE MARK, drawn as
a stroke and so kept inside its word: :func:`ignorable.blank`), on an em dash
or horizontal bar (:data:`EM_DASHES`, with their NFKC forms), which stands as
a word of its own, and on a DRAWN default-ignorable character (below), which
is a gap. Only then is each word normalised, on its own (:func:`words`):
default-ignorable characters removed, NFKC except for characters that would
fold into a digit, curly quotes to straight, dashes to ``-`` (never the minus
sign ``−``), case-folded, and any whitespace NFKC produces inside a word
dropped. Normalisation never creates or removes a word boundary: ``can´t``
(NFKC turns the acute into a space and a mark) is one word, never ``can``.

  verified   the quote's words are a run of whole page words (:func:`find`),
             and its first and last words are words, not numbers (below);
  near       not that, but >= 85% of the quote's 6-word shingles are on the
             page; or found, but starting or ending on a number; or found on
             a page holding a bidi control; or (set by a page-level checker,
             not part of this extract) refused for a reason about the page
             itself: verified in only one of two text views of the page, an
             encoding outside the allowlist, a page type other than text/html
             or text/plain, and so on (:data:`NEAR_REASONS`);
  not-found  otherwise.

THE INVISIBLES RULE: every Default_Ignorable_Code_Point character (Cf, the
variation selectors, CGJ, tag characters, ...: :mod:`ignorable`) is removed
inside a word, EXCEPT the bidi controls and the DRAWN ones. A reader sees
``im<ZWSP>possible`` as ``impossible``, so the checker does too. A browser
draws the Hangul fillers (U+115F, U+1160, U+3164, U+FFA0) as a blank gap and
U+1BCA0..U+1BCA3 as a glyph (:func:`ignorable.drawn`), so ``now<U+3164>here``
reads ``now here``: a drawn character is a word boundary, never removed, and
``nowhere`` is not on that page. A bidi control changes the ORDER the reader
sees (``<RLO>52<PDF>`` shows as ``25``), so it is never removed, and a page
whose text holds one counts no quote (``near``, reason ``bidi``).

THE DIGIT RULE: normalisation never creates, deletes or changes a digit. NFKC
would fold ``10²`` into ``102`` (a different number); a character whose NFKC
mapping holds a digit and which is not itself a decimal digit (superscripts,
subscripts, circled, fractions, ...), and any other number character (Roman
numerals: NFKC would make ``Ⅻ`` the letters ``xii``) is kept as it is, so it
can never be read as a plain digit or a word. Decimal digits of another width
(full-width ``１``) still fold: they denote the same number. A SYMBOL that
NFKC would spell with letters (``№`` would be the word ``no``, ``™``, ``℡``,
``㎏``, ``ⓐ``) is kept too: the reader sees a sign, not a word.

THE WHOLE-WORD RULE (:func:`find`): every middle quote word equals its page
word exactly; the first may drop only opening punctuation (:data:`OPEN`) from
the front of its page word, the last only closing punctuation (:data:`CLOSE`)
from the back. Nothing else is ever stripped, so a quote never starts or ends
inside a word.

THE BARRIER RULE: page text may hold :data:`barrier.BARRIER` where a browser
may draw content a text extraction misses (an image, an input's value, svg
text, a list marker); inserting it is the job of whoever extracts the page
text. Page words are read with ``barriers`` (:func:`words`): the barrier is
the empty word, which no quote word equals, so a quote's run never crosses
it; and a page word glued to it is the empty word too (a browser may draw a
broken ``<img alt="un">`` inline, so ``<img alt=un>safe`` reads "unsafe"),
unless only closing punctuation after it (``. , ; : ! ? ) ] } "``) or opening
punctuation before it (``( [ { "``) touches the barrier. Never an apostrophe:
``can'`` and a drawn ``t`` read ``can't``. A quote is never read with
barriers: a NUL in a quote is a character. The RAISED barrier
(:data:`barrier.RAISED`: raised, lowered or math content) reads the same way,
except that a page word glued to it is the empty word whatever punctuation
touches it: ``effect.<sup>12</sup>`` refuses a quote ending on ``effect.``,
as a glued ``[12]`` does.

THE EDGE RULE (:func:`edge_word`): a found quote COUNTS only if its first and
its last word each hold a letter and NO digit of any kind (any Unicode N*
character, or one that folds to a digit). So a quote never starts or ends on
a number, and never on a bare sign beside one (``- 15`` out of ``10 - 15``):
every number in a counted quote has both its page neighbours inside the
quote, compared exactly. A found quote that breaks the rule is ``near``,
reason ``number-edge`` ("starts or ends on a number: quote whole words around
it"), and never counts.

THE FLOOR: a quote under :data:`MIN_BINDING_CHARS` (40) normalised characters
is capped at ``near``, and only when it is found as whole words (a short
drifted quote binds nothing). An empty quote is ``not-found``.

What COUNTS toward a verdict (:func:`counts`): ONLY ``verified`` on a quote of
at least 40 characters. ``near`` is SHOWN (with its drift, :func:`drift`) but
NEVER counted: a real quote with one number changed ("a factor of two" ->
"ten") still overlaps its page at 93% of 6-word shingles, so shingle overlap
cannot see the drift that matters most (numbers, negations). A capped short
quote is also never counted: ``the`` is on every page. Shingles compare whole
words too, and near never counts.
"""

from __future__ import annotations

import functools
import re
import unicodedata

from .barrier import BARRIER, RAISED
from .ignorable import DRAWN_SPACES, bidi_control, blank, default_ignorable, drawn, drawn_code_points, holds_bidi_control  # noqa: F401

VERIFIED, NEAR, NOT_FOUND, FETCH_FAILED = "verified", "near", "not-found", "fetch-failed"
STATUSES = (VERIFIED, NEAR, NOT_FOUND, FETCH_FAILED)
COUNTED = (VERIFIED,)  # the only status that CAN count; see counts()

MIN_BINDING_CHARS = 40
SHINGLE = 6
NEAR_PERCENT = 85

_TABLE = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"',
    "«": '"', "»": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-",
    "—": "-", "―": "-",
})
# the minus sign U+2212 is NOT folded: "10 – 15" (a range) and "10 − 15" (ten
# minus fifteen) are different numbers, so neither verifies the other
# an em dash or bar separates words ("fell—sharply"), as a word of its own; a
# hyphen, en dash or minus joins them ("non-trivial", "10–20", "−5")
# (every character whose NFKC is one; a test scans every code point: the small and the
# vertical em dash split as U+2014 does, so ``abc﹘0.3`` keeps its dash as ``abc—0.3`` does)
EM_DASHES = "—―︱﹘"
_DASH = re.compile("([" + EM_DASHES + "])")
# a drawn default-ignorable (Hangul filler, shorthand format control) is a gap
# the reader sees: a word boundary made at the split, from the original character
_GAPS = {ord(c): " " for c in drawn_code_points()}
# the word split: whitespace a reader sees as blank (``str.split()``'s set, but a drawn space,
# U+1680 OGHAM SPACE MARK, which stays inside its word: :func:`ignorable.blank`)
_BLANKS = re.compile("[^\\S" + "".join(sorted(DRAWN_SPACES)) + "]+")

# why_not_counted() keys, and the near reasons stored on a checked source
SHORT, DRIFT = "short", "drift"
NUMBER_EDGE, BIDI = "number-edge", "bidi"  # set by assess() itself
# Set by a page-level checker (not part of this extract) on every quote of a page it refuses:
BROWSER = "browser-view"  # verified in one of the page's two text views only
ENCODING = "encoding"  # the page's encoding is not one agreed allowlisted one
PAGE_TYPE = "page-type"  # the page is not served as text/html or text/plain
STRUCTURE = "structure"  # the page builds parts of itself from markup
SUPSUB, HIDDEN = "supsub", "hidden-break"  # downgraded by a superscript or hidden-break guard

NEAR_REASONS = (SUPSUB, HIDDEN, NUMBER_EDGE, BIDI, BROWSER, ENCODING, PAGE_TYPE, STRUCTURE)


@functools.lru_cache(maxsize=None)
def folds_to_digit(c: str) -> bool:
    """A character NFKC would turn into (or around) a digit, and which is not
    itself a decimal digit: ``²`` ``₆`` ``①`` ``½`` ``⒈`` ... Kept as is."""
    if unicodedata.category(c) == "Nd":
        return False
    k = unicodedata.normalize("NFKC", c)
    return k != c and any(x.isdigit() for x in k)


@functools.lru_cache(maxsize=None)
def _invisible(c: str) -> bool:
    return default_ignorable(c) and not bidi_control(c) and not drawn(c)


def invisible(c: str) -> bool:
    """A character the word normalisation REMOVES (THE INVISIBLES RULE): a
    default-ignorable that is neither a bidi control nor drawn."""
    return _invisible(c)


@functools.lru_cache(maxsize=None)
def _kept(c: str) -> bool:
    """Left out of NFKC: a character that would fold into a digit, any
    number character that is not a decimal digit (``Ⅻ`` would fold to the
    letters ``XII``, hiding a number from the edge rule), and a symbol NFKC
    would spell with letters (``№`` would be the word ``no``)."""
    if folds_to_digit(c) or unicodedata.category(c) in ("Nl", "No"):
        return True
    return (unicodedata.category(c)[0] == "S"
            and any(x.isalpha() for x in unicodedata.normalize("NFKC", c)))


def _nfkc(text: str) -> str:
    keep = [c for c in set(text) if c > "\x7f" and _kept(c)]
    if not keep:
        return unicodedata.normalize("NFKC", text)
    parts = re.split("([" + re.escape("".join(keep)) + "])", text)
    return "".join(x if i % 2 else unicodedata.normalize("NFKC", x) for i, x in enumerate(parts))


def _word(w: str) -> str:
    """One word, normalised on its own. Whatever NFKC turns into whitespace
    (``´`` is a space and a combining acute) is dropped: it stays inside the
    word and never becomes a boundary."""
    w = "".join(c for c in w if not _invisible(c))
    w = "".join(c for c in _nfkc(w) if not (blank(c) or _invisible(c)))
    return w.translate(_TABLE).casefold()


# a page word may sit against a barrier on this side without being glued to what
# the browser draws there: closing punctuation after it, opening punctuation
# before it (never an apostrophe: "can'" + a drawn "t" reads "can't")
_LOOSE_END = frozenset(".,;:!?)]}\"")
_LOOSE_START = frozenset("([{\"")


_BARRIERS = re.compile("([" + BARRIER + RAISED + "])")


def _barred(raw: str) -> list[str]:
    """The words of one whitespace-split page word holding :data:`BARRIER` or
    :data:`RAISED`: each barrier is "" (a word no quote word equals), and a
    piece glued to a barrier is "" too, unless only the punctuation above
    touches a :data:`BARRIER`; a piece touching :data:`RAISED` is "" whatever
    touches it (raised text glued to punctuation: ``effect.<sup>12</sup>``)."""
    parts = _BARRIERS.split(raw)  # pieces at even indexes, barriers between
    out = []
    for k in range(0, len(parts), 2):
        before = parts[k - 1] if k else None
        after = parts[k + 1] if k + 1 < len(parts) else None
        if before is not None:
            out.append("")
        n = _word(parts[k])
        if not n:
            continue
        glued = (RAISED in (before, after) or (before == BARRIER and n[0] not in _LOOSE_START)
                 or (after == BARRIER and n[-1] not in _LOOSE_END))
        out.append("" if glued else n)
    return out


def words(text, *, barriers: bool = False) -> list[str]:
    """THE word split: original whitespace, em dashes and drawn
    default-ignorables first, then each word normalised. A word made only of
    invisible characters is no word. With ``barriers`` (PAGE text only, never
    a quote: :func:`assess`), a quote barrier (:mod:`barrier`) and any
    word glued to one is the empty word, which no quote word equals, so no
    quote crosses a barrier or ends or starts glued to one."""
    return [w for group in groups(text, barriers=barriers) for w in group]


def groups(text, *, barriers: bool = False) -> list[list[str]]:
    """:func:`words`, grouped by the piece of text between two whitespace
    gaps each word comes from: the words of one group TOUCH on the page (a
    barrier between them, or a word glued to one), the last word of one group
    and the first of the next have a gap between them: what touches a
    quote's edge on the page."""
    text = text if isinstance(text, str) else ""
    out: list[list[str]] = []
    for w in _BLANKS.split(_DASH.sub(r" \1 ", text).translate(_GAPS)):
        if not w:
            continue
        if barriers and (BARRIER in w or RAISED in w):
            if group := _barred(w):
                out.append(group)
        elif n := _word(w):
            out.append([n])
    return out


def normalise(text) -> str:
    """The normalised words joined by one space (lengths and display)."""
    return " ".join(words(text))


# The ONLY characters a quote's first word may drop from the front of its page
# word, and its last word from the back (after normalisation: curly quotes and
# guillemets are straight quotes, full-width brackets are ASCII).
OPEN = frozenset("([{\"'")
CLOSE = frozenset(")]}\"',.;:!?")


def numchar(c: str) -> bool:
    """A number character: any Unicode N* character, or one that folds to a
    digit. The ONE definition: :func:`edge_word` reads it."""
    return unicodedata.category(c)[0] == "N" or folds_to_digit(c)


def edge_word(w: str) -> bool:
    """Whether a normalised word may start or end a counted quote: it holds a
    letter and no digit of any kind."""
    return (any(unicodedata.category(c)[0] == "L" for c in w)
            and not any(numchar(c) for c in w))


def _front(page_word: str, w: str) -> bool:
    return page_word.endswith(w) and all(c in OPEN for c in page_word[:len(page_word) - len(w)])


def _back(page_word: str, w: str) -> bool:
    return page_word.startswith(w) and all(c in CLOSE for c in page_word[len(w):])


def _both(page_word: str, w: str) -> bool:
    k = page_word.find(w)
    while k != -1:
        if all(c in OPEN for c in page_word[:k]) and all(c in CLOSE for c in page_word[k + len(w):]):
            return True
        k = page_word.find(w, k + 1)
    return False


def _run(qw: list[str], pw: list[str], s: int) -> bool:
    """Whether quote words ``qw`` are page words ``pw[s:s+len(qw)]`` under the
    whole-word rule."""
    e = s + len(qw)
    if e > len(pw):
        return False
    if len(qw) == 1:
        return _both(pw[s], qw[0])
    return _front(pw[s], qw[0]) and pw[s + 1:e - 1] == qw[1:-1] and _back(pw[e - 1], qw[-1])


def find(qw: list[str], pw: list[str]) -> int:
    """THE match. Index of the first page word of the earliest run of page
    words ``pw`` that quote words ``qw`` match (both from :func:`words`), or -1.

    A run matches when every middle quote word equals its page word EXACTLY,
    the first quote word equals its page word after removing a prefix made
    only of :data:`OPEN` characters, and the last after removing a suffix made
    only of :data:`CLOSE` characters (a one-word quote: both, on the same
    word). Nothing else may be left over: a letter, digit, mark, sign,
    operator or decimal point on the page beside the quote's first or last
    word means no match. Whether the run's edges may COUNT is
    :func:`edge_word`'s question, asked by :func:`assess`."""
    return next((s for s in _starts(qw, pw) if _run(qw, pw, s)), -1)


def _starts(qw: list[str], pw: list[str]):
    if not qw:
        return ()
    if len(qw) >= 3:
        return (i - 1 for i, w in enumerate(pw) if i and w == qw[1])
    return range(len(pw) - len(qw) + 1)


def runs(qw: list[str], pw: list[str]) -> list[int]:
    """EVERY place :func:`find` would match: the index of the first page word
    of each run of page words ``pw`` that quote words ``qw`` match (``find``
    is the first of them, or -1)."""
    return [s for s in _starts(qw, pw) if _run(qw, pw, s)]


def _shingles(words: list[str]) -> list[tuple]:
    return [tuple(words[i:i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)]


def is_short(quote) -> bool:
    """Whether ``quote`` is under :data:`MIN_BINDING_CHARS` normalised
    characters: THE short predicate. :func:`assess` caps a short quote."""
    return len(normalise(quote)) < MIN_BINDING_CHARS


def binding_chars(quote) -> int:
    """THE length the floor measures: the normalised length of ``quote``.
    A checked source records it as ``quote_chars``, and :func:`counts`
    compares that to :data:`MIN_BINDING_CHARS`."""
    return len(normalise(quote))


def assess(quote, page_text) -> tuple[str, str | None]:
    """(status, near reason) for ``quote`` against page text. The near
    reason is ``number-edge`` or ``bidi`` when one of those made it near, else
    None (short and drift are :func:`why_not_counted`'s to classify)."""
    qw, pw = words(quote), words(page_text, barriers=True)
    if not qw:
        return NOT_FOUND, None
    short = is_short(quote)
    if find(qw, pw) != -1:
        if not (edge_word(qw[0]) and edge_word(qw[-1])):
            return NEAR, NUMBER_EDGE
        if short:
            return NEAR, None
        if holds_bidi_control(page_text if isinstance(page_text, str) else ""):
            return NEAR, BIDI
        return VERIFIED, None
    if short:
        return NOT_FOUND, None
    qs = _shingles(qw)
    if not qs:  # fewer than SHINGLE words: no drift measure, so no match
        return NOT_FOUND, None
    page = set(_shingles(pw))
    hits = sum(1 for s in qs if s in page)
    return (NEAR if hits * 100 >= NEAR_PERCENT * len(qs) else NOT_FOUND), None


def match(quote, page_text) -> str:
    """verified / near / not-found for ``quote`` against page text."""
    return assess(quote, page_text)[0]


def check(quote, page_text) -> dict:
    """A checked source: the record :func:`counts` and :func:`why_not_counted`
    read (``quote_status``, ``near_reason``, ``quote_chars``)."""
    status, reason = assess(quote, page_text)
    return {"quote_status": status, "near_reason": reason, "quote_chars": binding_chars(quote)}


def counts(source: dict) -> bool:
    """Whether a checked source counts toward a verdict, a summary line or a
    count of distinct sites. The ONE place this rule lives. A source with
    any ``near_reason`` never counts, whatever its status: a caller that
    refuses a whole page (:data:`NEAR_REASONS`) need only set the reason."""
    return (source.get("quote_status") == VERIFIED
            and not source.get("near_reason")
            and (source.get("quote_chars") or 0) >= MIN_BINDING_CHARS)


def why_not_counted(source: dict) -> str | None:
    """None when the source counts (:func:`counts`), else one key: ``short``
    (near, capped), ``drift`` (near), ``number-edge`` (found, but starting or
    ending on a number), ``bidi`` (found on a page holding a bidi control),
    a page-level reason a caller set (:data:`NEAR_REASONS`), ``not-found`` or
    ``fetch-failed``. The ONE place a near source's reason is classified."""
    if counts(source):
        return None
    status, reason = source.get("quote_status"), source.get("near_reason")
    if status in (NEAR, VERIFIED) and reason in NEAR_REASONS:
        return reason  # a verified source a page-level check refused, too
    if status == NEAR:
        return SHORT if (source.get("quote_chars") or 0) < MIN_BINDING_CHARS else DRIFT
    if status == VERIFIED:
        if (source.get("quote_chars") or 0) >= MIN_BINDING_CHARS:
            return str(reason)  # a near_reason that is not one of NEAR_REASONS: refused as it was given
        return SHORT  # verified text under the binding length (assess caps it; belt and braces)
    return FETCH_FAILED if status == FETCH_FAILED else NOT_FOUND


def drift(quote, page_text) -> str:
    """For a ``near`` quote: the normalised quote with what is NOT on the page
    marked. A word inside no 6-word shingle found on the page is shown as
    ``«word»``; a join between two words that no found shingle spans (a word
    deleted or inserted there, e.g. a dropped "not") is shown as ``«…»``."""
    qw = words(quote)
    page = set(_shingles(words(page_text, barriers=True)))
    word = [False] * len(qw)
    join = [False] * max(len(qw) - 1, 0)
    for i, s in enumerate(_shingles(qw)):
        if s in page:
            for j in range(i, i + SHINGLE):
                word[j] = True
            for j in range(i, i + SHINGLE - 1):
                join[j] = True
    out = []
    for j, w in enumerate(qw):
        if j and word[j - 1] and word[j] and not join[j - 1]:
            out.append("«…»")
        out.append(w if word[j] else f"«{w}»")
    return " ".join(out)
