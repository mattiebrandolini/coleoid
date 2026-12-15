r"""The look-alike escape character rule.

Adversarial QA found that the decode search read the raw text only:
``&sol`` then U+037E GREEK QUESTION MARK passed clean, though U+037E is
CANONICALLY equivalent to ``;`` (any NFC, NFD, NFKC or NFKD turns it into one)
and an HTML decoder then reads ``&sol;`` as ``/`` and a slash-separated
identifier is bare. The fullwidth and small forms of ``&``, ``#``, ``%`` and
``;`` do the same under compatibility normalization (NFKC).

This rule does not try to model which normalization a reader applies. It
refuses, fail-closed and wherever it stands, any character that is not itself
one of ``& # % ; / \`` but that some Unicode normalization (NFC, NFD, NFKC or
NFKD) turns into one of them or into text holding one (U+2100 ACCOUNT OF is
``a/c`` under NFKC). :data:`LOOKALIKES` is derived at import by scanning every
code point, never hand-listed, so the set follows the running Python's Unicode
database. Each hit is the character's raw span.

Accepted over-refusal: a post that uses a fullwidth or small ``&`` ``#`` ``%``
``;`` ``/`` ``\``, the Greek question mark, or one of the ``a/c`` ``c/o``
symbols on purpose must write the plain ASCII character instead.

Pure: no I/O.
"""


from __future__ import annotations

import array
import re
import sys
import unicodedata

ENTRY_ID = "lookalike-escape-character"
CATEGORY = "lookalike-escape-character"
REASON = "use the plain ASCII character"
#: The ASCII characters an escape is made of (``& # % ;``) and the separators
#: a zone or path is made of (``/ \``).
TARGETS = frozenset("&#%;/\\")
_FORMS = ("NFC", "NFD", "NFKC", "NFKD")
_BLOCK = 4096
_UTF32 = "utf-32-le" if sys.byteorder == "little" else "utf-32-be"


def _derive() -> frozenset[str]:
    found = set()
    # Every code point as one string (surrogates too), built in C.
    every = array.array("I", range(sys.maxunicode + 1)).tobytes().decode(_UTF32, "surrogatepass")
    for block in range(0, len(every), _BLOCK):
        chars = every[block:block + _BLOCK]
        # NFKD decomposes one character at a time and composes nothing, and a
        # target is its own NFKD, so a block whose NFKD holds no more targets
        # than it does holds no look-alike; NFC, NFD and NFKC of one
        # character hold a target only if its NFKD does.
        decomposed = unicodedata.normalize("NFKD", chars)
        if sum(decomposed.count(t) for t in TARGETS) == sum(chars.count(t) for t in TARGETS):
            continue
        for ch in chars:
            if ch not in TARGETS and any(TARGETS.intersection(unicodedata.normalize(form, ch)) for form in _FORMS):
                found.add(ch)
    return frozenset(found)


#: Every code point some normalization turns into, or into text holding, one
#: of :data:`TARGETS`, except those characters themselves. NOT the same concept
#: as ``normaliser.SLASH_LOOKALIKES``: that hand-kept list is the
#: VISUAL confusables of ``/`` (division slash, fraction slash), which no
#: normalization changes, read as ``/`` by the fold. They share only U+FF0F;
#: neither is derivable from the other.
LOOKALIKES = _derive()
_LOOKALIKE = re.compile("[" + "".join(sorted(re.escape(c) for c in LOOKALIKES)) + "]")


def spans(text: str) -> list[tuple[int, int]]:
    """The raw ``(start, end)`` span of every look-alike in ``text``, in order."""
    return [m.span() for m in _LOOKALIKE.finditer(text)]


__all__ = ["CATEGORY", "ENTRY_ID", "LOOKALIKES", "REASON", "TARGETS", "spans"]
