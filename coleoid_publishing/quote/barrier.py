"""Quote barriers: characters that page text may hold wherever a browser may
DRAW content that the extracted text does not capture.

A counted quote's word run may not cross a barrier, and a word glued to one may
not be a quote's edge (:func:`verifier.words` with ``barriers=True``). Why:
plain text extraction reads ``the new drug is <input value="not"> safe`` as
"the new drug is safe", while the reader sees "the new drug is [not] safe".
Enumerating what each drawn box shows does not converge (an image can show
words too), so every such place is a barrier.

Inserting barriers is the job of whoever turns a page into text. The rule the
verifier was built with, from the HTML Living Standard's rendering section:

- one :data:`BARRIER` in place of every embedded element (``audio`` with
  controls, ``canvas``, ``embed``, ``iframe``, ``img``, ``object``,
  ``picture``, ``svg``, ``video``; not ``math``), every widget (``input``,
  ``select``, ``textarea``, ``meter``, ``progress``) and ``frame``, contents
  left out;
- a :data:`BARRIER` before and after any other element carrying an ``alt``,
  ``value``, ``placeholder`` or ``label`` attribute, contents kept;
- a :data:`BARRIER` before every element drawn with a list marker (``li``,
  ``summary``) and before a ``details`` with no ``summary``;
- one :data:`RAISED` in place of raised, lowered or math content (``sup``,
  ``sub``, MathML, an inline ``vertical-align`` raise), contents left out. A
  word glued to it is glued whatever punctuation touches it.

An element a browser does not draw at all (``input type=hidden``, ``[hidden]``)
is no barrier: nothing is drawn.

THE CHARACTERS are NUL and SOH. Neither can appear in decoded page text that
a caller has already refused for control bytes, and both HTML parsers in
common use turn ``&#0;`` into U+FFFD.
"""

BARRIER = "\x00"
RAISED = "\x01"  # the barrier raised, lowered and math content stands as
