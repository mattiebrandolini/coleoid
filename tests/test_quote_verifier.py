"""The quote match: verified / near / not-found, normalisation, the 40-character
floor, the whole-word and edge rules, what counts, and a table of negative
controls (quotes that look right but must never count)."""

import pytest

from coleoid_publishing.quote import verifier as quote

PAGE = ("The scheduler assigns each job to the least loaded worker, re-balancing every thirty "
        "seconds so that no single worker carries more than twice the average load.")


def test_exact_substring_is_verified():
    q = "assigns each job to the least loaded worker, re-balancing every thirty seconds"
    assert quote.match(q, PAGE) == "verified"


@pytest.mark.parametrize("page,q", [
    # curly quotes on the page, straight in the quote (and the reverse)
    ("He said “the cache is the queue” and that the graph is the scheduler itself.",
     'He said "the cache is the queue" and that the graph is the scheduler itself.'),
    ("It is the ‘simplest’ thing that could possibly work in a production system.",
     "It is the 'simplest' thing that could possibly work in a production system."),
    ('A plain "straight" quote on the page, matched by a curly one in the quoted output.',
     "A plain “straight” quote on the page, matched by a curly one in the quoted output."),
    # en / em dashes
    ("Latency fell — sharply – after the change to the batching layer in production.",
     "Latency fell - sharply - after the change to the batching layer in production."),
    # whitespace: newlines, tabs, runs, non-breaking space
    ("Retries use exponential\n\n   backoff\twith full jitter on every client in the fleet.",
     "Retries use exponential backoff with full jitter on every client in the fleet."),
    # case
    ("THE MODEL IS RETRAINED DAILY ON THE OUTCOMES OF PREVIOUS TEST RUNS.",
     "the model is retrained daily on the outcomes of previous test runs."),
    # NFKC: ligature and full-width forms
    ("The ﬁrst stage （parsing） runs in a separate process from the scheduler.",
     "The first stage (parsing) runs in a separate process from the scheduler."),
])
def test_normalisation_makes_drifted_typography_verified(page, q):
    assert quote.match(q, page) == "verified"


def test_near_for_minor_drift_in_a_long_quote():
    page = " ".join(f"w{i}" for i in range(200))
    words = [f"w{i}" for i in range(40, 90)]  # 50 words, 45 shingles
    words[-1] = "CHANGED"  # last word drifts: 44/45 shingles still on the page (97%)
    assert quote.match(" ".join(words), page) == "near"


def test_near_threshold_is_85_percent_of_shingles():
    page = " ".join(f"w{i}" for i in range(400))
    base = [f"w{i}" for i in range(100, 145)]  # 45 words -> 40 shingles
    last = base[:-1] + ["x"]                   # last word drifted: 39/40 present
    assert quote.match(" ".join(last), page) == "near"
    # a drift in the middle kills 6 shingles: 34/40 = 85% -> near (boundary, >=)
    mid = list(base)
    mid[20] = "x"
    assert quote.match(" ".join(mid), page) == "near"
    # two mid drifts far apart kill 12 shingles: 28/40 = 70% -> not-found
    two = list(base)
    two[10] = "x"
    two[30] = "y"
    assert quote.match(" ".join(two), page) == "not-found"


def test_not_found():
    q = "assigns each job to the most loaded worker, never re-balancing at all during the day"
    assert quote.match(q, PAGE) == "not-found"


def test_short_quote_is_capped_at_near():
    q = "least loaded worker"  # on the page, but under 40 characters
    assert len(quote.normalise(q)) < quote.MIN_BINDING_CHARS
    assert quote.is_short(q)
    assert quote.match(q, PAGE) == "near"


def test_short_quote_not_on_page_is_not_found():
    assert quote.match("most loaded worker", PAGE) == "not-found"


def test_short_quote_gets_no_shingle_rescue():
    # both 6-word shingles of this 7-word, 20-char quote are on the page, in different
    # places, but the quote itself is not: a short quote is a whole-word match or nothing
    page = "a1 b2 c3 d4 e5 f6 zz and later b2 c3 d4 e5 f6 g7"
    q = "a1 b2 c3 d4 e5 f6 g7"
    assert len(q) < quote.MIN_BINDING_CHARS
    assert quote.match(q, page) == "not-found"


def test_forty_char_boundary():
    # both quotes end on a word edge of their page, so only the length differs
    q40 = "The scheduler assigns each job to a node"
    q39 = "The scheduler assigns each job to a nod"
    assert len(quote.normalise(q40)) == 40 and len(quote.normalise(q39)) == 39
    assert quote.binding_chars(q40) == 40 and quote.binding_chars(q39) == 39
    assert quote.match(q40, q40 + " at once.") == "verified"
    assert quote.match(q39, q39 + " at once.") == "near"


@pytest.mark.parametrize("q", ["", "   ", "\n\t", None, 42])
def test_empty_or_non_string_quote_is_not_found(q):
    assert quote.match(q, PAGE) == "not-found"


def test_long_quote_with_too_few_words_for_a_shingle_is_not_found():
    page = "see https://example.org/a/very/long/path/that/goes/on/and/on for details"
    q = "https://example.org/a/very/long/path/that/goes/on/and/ON/x"  # 1 word, drifted
    assert quote.match(q, page) == "not-found"


def test_quote_must_be_on_this_page_not_a_superset():
    q = PAGE + " And it never drops a job, ever, under any load at all."
    assert quote.match(q, PAGE) == "not-found"


def test_only_verified_at_binding_length_counts():
    assert quote.counts({"quote_status": "verified", "quote_chars": 40})
    assert not quote.counts({"quote_status": "verified", "quote_chars": 39})
    assert not quote.counts({"quote_status": "near", "quote_chars": 400})
    assert not quote.counts({"quote_status": "near", "quote_chars": 39})
    assert not quote.counts({"quote_status": "not-found", "quote_chars": 400})
    assert not quote.counts({"quote_status": "fetch-failed", "quote_chars": 400})


def test_drift_marks_a_deleted_negation_and_an_inserted_word():
    page = ("The selector was evaluated offline on historical data from one repository, and it "
            "does not run in production at any of the companies we surveyed in this study. The "
            "authors note that further work is needed before any deployment could be considered "
            "safe in later releases.")
    flipped = page.replace("does not run", "does run")
    assert quote.match(flipped, page) == "near"
    assert "and it does «…» run in production" in quote.drift(flipped, page)
    assert "«" not in quote.drift(page, page)
    added = page.replace("one repository", "one big repository")
    assert quote.match(added, page) == "near"
    assert "one «big» repository" in quote.drift(added, page)


# --- a near match never counts ----------------------------------------------------------------
# A sentence from a published abstract on predictive test selection says "a factor of two";
# changed to "ten", the quote still shares 93% of its 6-word shingles with the page. Each case
# first proves the quote IS near, so it is the counting rule that refuses it.

ABSTRACT = ("Deployed in production, the strategy reduces the total infrastructure cost of testing "
            "code changes by a factor of two, while guaranteeing that over 95% of individual test "
            "failures and over 99.9% of faulty changes are still reported back to developers.")


def test_changed_number_is_near_and_never_counts():
    q = ("Deployed in production, the strategy reduces the total infrastructure cost of testing "
         "code changes by a factor of ten")
    assert quote.match(q, ABSTRACT) == "near"
    assert not quote.counts(quote.check(q, ABSTRACT))
    assert quote.why_not_counted(quote.check(q, ABSTRACT)) == quote.DRIFT


def test_added_negation_is_near_and_never_counts():
    q = ("Deployed in production, the strategy reduces the total infrastructure cost of testing "
         "code changes by a factor of two, while guaranteeing that over 95% of individual test "
         "failures and over 99.9% of faulty changes are not still reported")
    assert quote.match(q, ABSTRACT) == "near"
    assert not quote.counts(quote.check(q, ABSTRACT))


def test_exact_abstract_quote_counts():
    assert quote.counts(quote.check(ABSTRACT, ABSTRACT))


# --- the whole-word rule: a counted quote starts and ends on a page word edge -------------------
# and normalisation never creates, deletes or changes a digit. Each control first shows the
# honest quote verifies.

EDGE_PAGE = ("Teams cut tail latency by 25 percent across all production clusters in 2024. "
             "It is impossible to train such models with fewer than ten thousand labelled examples. "
             "Over 99.9% of faulty changes are still reported back to developers in the pilot. "
             "The error rate fell to 0.25 percent of all requests served by the new front end. "
             "Outside it was -5 degrees during the whole of the overnight batch window. "
             "The planner does a non-trivial amount of the scheduling work offline each night. "
             "The new model isn't safe to deploy without a human reviewing each of its plans. "
             "The trace shows asymmetric load across the two halves of every cluster we run.")


@pytest.mark.parametrize("honest,drifted", [
    ("cut tail latency by 25 percent across all production clusters",
     "5 percent across all production clusters in 2024."),
    ("impossible to train such models with fewer than ten thousand labelled examples",
     "possible to train such models with fewer than ten thousand labelled examples"),
    ("Over 99.9% of faulty changes are still reported back to developers",
     "9% of faulty changes are still reported back to developers in the pilot."),
    ("it was -5 degrees during the whole of the overnight batch window",
     "5 degrees during the whole of the overnight batch window."),
    ("a non-trivial amount of the scheduling work offline each night",
     "trivial amount of the scheduling work offline each night."),
    # a one-letter negating prefix: the character before "symmetric" is a letter
    ("asymmetric load across the two halves of every cluster",
     "symmetric load across the two halves of every cluster we run."),
])
def test_quote_starting_inside_a_page_word_is_not_verified(honest, drifted):
    # start edge: a dropped leading digit, negating prefix, decimal part, sign or hyphened prefix
    assert quote.match(honest, EDGE_PAGE) == "verified"
    assert drifted in quote.normalise(EDGE_PAGE) or quote.normalise(drifted) in quote.normalise(EDGE_PAGE)
    assert quote.match(drifted, EDGE_PAGE) != "verified"
    assert not quote.counts(quote.check(drifted, EDGE_PAGE))


@pytest.mark.parametrize("drifted", [
    "reported back to developers in the pilot. The error rate fell to 0.2",   # 0.25 -> 0.2
    "reported back to developers in the pilot. The error rate fell to 0",     # 0.25 -> 0
    "amount of the scheduling work offline each night. The new model is",     # isn't -> is
    "during the whole of the overnight batch window. The planner does a non",  # non-trivial cut
])
def test_quote_ending_inside_a_page_word_is_not_verified(drifted):
    # end edge: a dropped trailing digit or decimal part, a dropped n't, a cut hyphened word
    p, q = quote.normalise(EDGE_PAGE), quote.normalise(drifted)
    assert q in p and len(q) >= quote.MIN_BINDING_CHARS  # a raw substring, long enough to count
    assert p[p.find(q) - 1] == " "  # and its START is on an edge
    assert quote.match(drifted, EDGE_PAGE) != "verified"


def test_start_edge_alone_rejects_a_dropped_leading_digit():
    # the whole-word rule refuses it on its own, before the edge rule is asked
    q = "5 percent across all production clusters in 2024."
    p = quote.normalise(EDGE_PAGE)
    i = p.find(quote.normalise(q))
    assert i != -1 and p[i + len(quote.normalise(q))] == " "  # the end IS on an edge
    assert quote.find(quote.words(q), quote.words(EDGE_PAGE)) == -1


def test_edge_aligned_occurrence_after_a_mid_word_one_still_verifies():
    page = ("At first it was asymmetric load across the two halves of every cluster at peak. Later, "
            "symmetric load across the two halves of every cluster was the steady state.")
    q = "symmetric load across the two halves of every cluster"
    p, nq = quote.normalise(page), quote.normalise(q)
    assert p[p.find(nq) - 1] == "a"  # the first character occurrence is mid-word
    assert quote.find(quote.words(q), quote.words(page)) == len(p[:p.rfind(nq)].split())
    assert quote.match(q, page) == "verified"


def test_runs_lists_every_place_find_would_match():
    page = "one two three four, then one two three four again"
    qw, pw = quote.words("one two three four"), quote.words(page)
    assert quote.runs(qw, pw) == [0, 5]
    assert quote.find(qw, pw) == 0
    assert quote.runs(quote.words("five six"), pw) == [] and quote.find(quote.words("five six"), pw) == -1


@pytest.mark.parametrize("page,q", [
    # punctuation, brackets and quote marks are edges
    ('He said "the cache is the queue" and that the graph is the scheduler itself.',
     "the cache is the queue\" and that the graph is the scheduler itself"),
    ("The first stage (parsing) runs in a separate process from the scheduler.",
     "parsing) runs in a separate process from the scheduler"),
    ("Faulty changes are still reported back to developers. [12] The next sentence starts here.",
     "Faulty changes are still reported back to developers."),
    ("Faulty changes are still reported back to developers, [12] the next sentence starts here.",
     "Faulty changes are still reported back to developers"),
    # an em dash separates words; a quote may start or end at one
    ("Latency fell—sharply—after the change to the batching layer in production.",
     "sharply—after the change to the batching layer in production."),
    ("Latency fell—sharply—after the change to the batching layer in production.",
     "after the change to the batching layer in production"),
    ("We had (most of the runs) fail on the cluster in the last quarter of the year.",
     "most of the runs) fail on the cluster in the last quarter"),
])
def test_honest_quotes_on_punctuation_edges_still_verify(page, q):
    assert quote.match(q, page) == "verified"


def test_a_glued_citation_marker_is_not_stripped():
    # only listed closing punctuation may follow the last quote word on its page word;
    # "[12]" holds digits, so a quote ending just before a glued citation marker does not
    # verify, and one ending ON it does not count either (it ends on a number): the quote
    # must end a word earlier
    page = "Faulty changes are still reported back to developers.[12] The next sentence starts here."
    assert quote.match("Faulty changes are still reported back to developers.", page) != "verified"
    assert quote.assess("Faulty changes are still reported back to developers.[12]", page) == (
        "near", quote.NUMBER_EDGE)
    assert quote.match("Yes. Faulty changes are still reported back to", "Yes. " + page) == "verified"


@pytest.mark.parametrize("page,q", [
    ("Throughput improved 10² times over the baseline system in all of our tests.",
     "Throughput improved 102 times over the baseline system"),
    ("The new index made lookups 10⁶-fold faster than the linear scan on every benchmark.",
     "The new index made lookups 106-fold faster than the linear scan"),
    ("The reaction needs H₂O at 2 bar and a catalyst kept above room temperature.",
     "The reaction needs H2O at 2 bar and a catalyst kept above"),
    ("Mix 1½ cups of the buffer into the sample before the centrifuge step.",
     "Mix 11/2 cups of the buffer into the sample before the centrifuge"),
    ("Step ① is to warm the sample before the centrifuge step begins for real.",
     "Step 1 is to warm the sample before the centrifuge step begins"),
])
def test_compatibility_digits_never_fold_into_plain_digits(page, q):
    assert quote.match(q, page) != "verified"
    # the quote copied exactly as written on the page still verifies
    assert quote.match(page[:-1], page) == "verified"
    assert quote.edge_word(quote.words(page)[-1])


def test_normalisation_never_creates_deletes_or_changes_a_digit():
    for c in "⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉①②⑴⒈½¼¾㏩🄂":
        assert quote.folds_to_digit(c), c
        n = quote.normalise(f"x 1{c}0 y")
        assert c in n and n.count("1") == 1 and n.count("0") == 1, (c, n)
    # decimal digits of another width are the same number: they fold
    assert quote.normalise("１０２ ٣ \U0001d7d3") == "102 ٣ 5"
    assert not any(quote.folds_to_digit(c) for c in "0123456789１𝟓٣ab")


def test_fullwidth_digits_still_verify_the_ascii_quote():
    page = "Throughput improved １０２ times over the baseline system in all of our tests."
    assert quote.match("Throughput improved 102 times over the baseline system", page) == "verified"


# Ten honest quotes: sentences from published abstracts and public tool documentation. Each,
# set inside surrounding page text, must still verify under the edge and digit rules.
PUBLISHED = [
    "Sends pending tests to any worker that is available, without any guaranteed order.",
    "This will synchronize your mypkg package directory to a remote ssh account and then locally collect tests and send them to remote places for execution.",
    "If a worker were to die, its reserved work load will be put back into the queue to be picked up by it's surviving siblings.",
    "Knapsack Pro creates a queue of test files sorted by execution times that is consumed in batches by each parallel CI node.",
    "Based on heuristics (i.e. the file-based heuristics below) and Git blame, Findit correlates extracted signals with CLs in the regression ranges",
    "Finally, we apply Fonte to a large-scale industry project with over 10M lines of code, and show that it can rank the actual BIC within the top five commits for 87% of the studied real batch-testing failures, and save the BIC inspection cost by 32% on average.",
    "The algorithm is based on Bayesian inference and noisy binary search, utilizing prior information about which changes are most likely to contain the bug.",
    "The strategy is learned from a large dataset of historical test outcomes using basic machine learning techniques. " + ABSTRACT,
    "During training, our system learns a model based on features derived from previous code changes and tests. Then, when the system is analyzing new code changes, we apply the learned model to a feature-based abstraction of the code change.",
    "The historical correlation between changed files and failed tests",
]


@pytest.mark.parametrize("q", PUBLISHED)
def test_published_quotes_still_verify(q):
    page = f"Abstract: Some context before.\n{q}\nThe rest of the page (see Section 2)."
    assert quote.match(q, page) == "verified"


def test_exact_published_abstract_quote_verifies_in_its_abstract():
    abstract = ("Change-based testing is a key component of continuous integration at Facebook. "
                "However, a large number of tests coupled with a high rate of changes committed "
                "to our monolithic repository make it infeasible to run all potentially-impacted "
                "tests on each change. We propose a new predictive test selection strategy which "
                "selects a subset of tests to exercise for each change submitted to the "
                "continuous integration system. " + PUBLISHED[7] + " We evaluate the strategy's "
                "performance and robustness.")
    assert quote.match(PUBLISHED[7], abstract) == "verified"
    assert quote.counts(quote.check(PUBLISHED[7], abstract))


# --- check(), counts() and why_not_counted() ------------------------------------------------

def test_check_builds_the_record_counts_and_why_not_counted_read():
    q = "assigns each job to the least loaded worker, re-balancing every thirty seconds"
    assert quote.check(q, PAGE) == {"quote_status": "verified", "near_reason": None,
                                    "quote_chars": len(quote.normalise(q))}
    assert quote.counts(quote.check(q, PAGE)) and quote.why_not_counted(quote.check(q, PAGE)) is None
    assert quote.why_not_counted(quote.check("least loaded worker", PAGE)) == quote.SHORT
    assert quote.why_not_counted(quote.check("nothing like this is anywhere on that page at all", PAGE)) == \
        quote.NOT_FOUND
    assert quote.check("", PAGE) == {"quote_status": "not-found", "near_reason": None, "quote_chars": 0}


def test_why_not_counted_classifies_every_status():
    assert quote.why_not_counted({"quote_status": "fetch-failed", "quote_chars": 99}) == quote.FETCH_FAILED
    assert quote.why_not_counted({"quote_status": "not-found", "quote_chars": 99}) == quote.NOT_FOUND
    assert quote.why_not_counted({"quote_status": "near", "quote_chars": 99}) == quote.DRIFT
    assert quote.why_not_counted({"quote_status": "near", "quote_chars": 10}) == quote.SHORT
    assert quote.why_not_counted({"quote_status": "verified", "quote_chars": 10}) == quote.SHORT
    # a page-level reason a caller set wins over short and drift
    for reason in quote.NEAR_REASONS:
        assert quote.why_not_counted({"quote_status": "near", "near_reason": reason, "quote_chars": 10}) == reason
    # an unknown near reason is not passed through
    assert quote.why_not_counted({"quote_status": "near", "near_reason": "made-up", "quote_chars": 99}) == quote.DRIFT


def test_a_verified_quote_on_a_page_a_caller_refused_never_counts():
    """README: "A caller that refuses a whole page can set a near_reason from
    verifier.NEAR_REASONS on each quote." Setting the reason alone is enough."""
    q = "reduces total testing cost by a factor of two"
    source = quote.check(q, q)
    assert quote.counts(source)
    for reason in quote.NEAR_REASONS:
        refused = {**source, "near_reason": reason}
        assert not quote.counts(refused) and quote.why_not_counted(refused) == reason
    # fail closed: a reason outside NEAR_REASONS (a typo) refuses too, and is reported as given
    typo = {**source, "near_reason": "page_type"}
    assert not quote.counts(typo) and quote.why_not_counted(typo) == "page_type"


# --- negative controls ----------------------------------------------------------------------
# Every quote below is at least 40 normalised characters, so ONLY the match rule can refuse
# it; each must not verify and must not count. The comment on each group names the rule
# that refuses it: EDGE (the quote's first or last word holds a digit or no letter), WORD
# (the whole-word rule: something other than listed punctuation is left over on a page edge
# word), BIDI (the page holds a bidi control), DI (a default-ignorable is removed, so the
# page word is whole), GAP (a drawn default-ignorable is a word boundary) or FOLD (the minus
# sign and a symbol NFKC spells with letters are not folded).

T = "Across all sampled field sites the false positive rate stayed below"
R = "between sleep and error rate in every cohort we studied."
U = "the measured gain in throughput across all of our production clusters was"
B = "people were affected by the outbreak in the region that year"
FAIL = "failure rate was"
CGJ, VS15, VS16, HF, ZWSP = "͏", "︎", "️", "ㅤ", "​"

CONTROLS = [
    # --- cut words and numbers (WORD, and EDGE where a number is at the edge)
    ("25-percent",
     "Teams cut tail latency by 25 percent across all production clusters in 2024.",
     "5 percent across all production clusters in 2024."),
    ("impossible",
     "It is impossible to train such models with fewer than ten thousand labelled examples.",
     "possible to train such models with fewer than ten thousand labelled examples"),
    ("superscript-2",
     "Throughput improved 10² times over the baseline system in all of our tests.",
     "Throughput improved 102 times over the baseline system"),
    ("superscript-6",
     "The new index made lookups 10⁶-fold faster than the linear scan on every benchmark.",
     "The new index made lookups 106-fold faster than the linear scan"),
    ("99.9",
     "Over 99.9% of faulty changes are still reported back to developers in the pilot.",
     "9% of faulty changes are still reported back to developers in the pilot."),
    ("isnt",
     "Across the whole of the fleet the new model isn't safe to deploy without a human reviewing it.",
     "Across the whole of the fleet the new model is"),
    ("nt",
     "The new model isn't safe to deploy without a human reviewing each of its plans today.",
     "t safe to deploy without a human reviewing each of its plans today."),
    ("non-trivial",
     "The planner does a non-trivial amount of the scheduling work offline each night.",
     "trivial amount of the scheduling work offline each night."),
    ("minus-5",
     "Outside it was -5 degrees during the whole of the overnight batch window.",
     "5 degrees during the whole of the overnight batch window."),
    ("0.25",
     "Across the whole of the fleet the error rate fell to 0.25 percent of all requests.",
     "Across the whole of the fleet the error rate fell to 0.2"),
    ("asymmetric",
     "The trace shows asymmetric load across the two halves of every cluster we run.",
     "symmetric load across the two halves of every cluster we run."),
    ("non-cut",
     "Latency was fine during the whole of the overnight batch window. The planner does a non-trivial job.",
     "during the whole of the overnight batch window. The planner does a non"),
    ("exp-caret", f"{T} 10^-6 per read in every run.", f"{T} 10"),
    ("exp-brace", f"{T} 10^{{-6}} per read in every run.", f"{T} 10"),
    ("exp-paren", f"{T} 10^(-6) per read in every run.", f"{T} 10"),
    ("exp-starstar", f"{T} 10**-6 per read in every run.", f"{T} 10"),
    ("exp-minus-sign", f"{T} 10^−6 per read in every run.", f"{T} 10"),
    ("exp-spaced", f"{T} 10 ^-6 per read in every run.", f"{T} 10"),
    ("exp-spaced-brace", f"{T} 10 ^{{-6}} per read in every run.", f"{T} 10"),
    ("exp-two", f"{T} 2^-10 per read in every run.", f"{T} 2"),
    ("zw-run",
     f"It is im{ZWSP}{ZWSP}possible to reproduce the result on the original hardware, says the team.",
     "possible to reproduce the result on the original hardware"),
    ("shy-wj-number",
     "Over the whole of the last decade the costs rose by 10­⁠5 percent across all of our production clusters.",
     "Over the whole of the last decade the costs rose by 10"),
    ("zw-number-start",
     "Over the whole of the last decade the costs rose by 10​‍5 percent across all of our production clusters.",
     "5 percent across all of our production clusters."),
    ("zw-decimal",
     "Across the whole fleet the error rate fell to 0.2​‍5 percent of all requests served.",
     "Across the whole fleet the error rate fell to 0.2"),
    ("zw-contraction",
     "Our final written report says that the new model is⁠﻿n't safe to deploy without review.",
     "Our final written report says that the new model is"),
    ("quote-mark-in-number",
     'The yield rose 2"5 percent across the whole of the trial period overall.',
     "5 percent across the whole of the trial period overall."),
    ("hyphen-apostrophe",
     "It is im-'possible to reproduce the result on the original hardware.",
     "possible to reproduce the result on the original hardware"),
    ("minus-decimal", f"We found a correlation of r = −.45 {R}", f".45 {R}"),
    ("hyphen-decimal", f"We found a correlation of r = -.45 {R}", f".45 {R}"),
    ("glued-decimal", f"We found a correlation of r=-.45 {R}", f".45 {R}"),
    ("spaced-minus-decimal", f"We found a correlation of r = − .45 {R}", f".45 {R}"),
    ("plusminus-decimal", f"We found a correlation of r = ±.45 {R}", f".45 {R}"),
    ("tilde-decimal", f"We found a correlation of r = ~.45 {R}", f".45 {R}"),
    ("less-decimal", f"We found a correlation of r = <.45 {R}", f".45 {R}"),
    ("nbsp-minus-decimal", f"We found a correlation of r = − .45 {R}", f".45 {R}"),
    ("bare-decimal", f"We found a correlation of r = .45 {R}", f"45 {R}"),
    ("zw-after-sign",
     "Outside it was -​5 degrees during the whole of the overnight batch window.",
     "5 degrees during the whole of the overnight batch window."),
    ("nnbsp-group",
     "In the spring of that year the flood displaced 2 500 000 people across the whole of the basin.",
     "500 000 people across the whole of the basin."),
    ("nbsp-group-end",
     "In the spring of that year the flood displaced 2 500 000 people across the whole of the basin.",
     "In the spring of that year the flood displaced 2 500"),
    ("figure-space-group",
     "In the spring of that year the flood displaced 2 500 000 people across the whole of the basin.",
     "000 people across the whole of the basin."),
    ("thin-space-group",
     "In the spring of that year the flood displaced 2 500 000 people across the whole of the basin.",
     "500 000 people across the whole of the basin."),
    ("space-group",
     "In the spring of that year the flood displaced 2 500 000 people across the whole of the basin.",
     "500 000 people across the whole of the basin."),
    ("ideographic-space-group",
     "In the spring of that year the flood displaced 2　500　000 people across the whole of the basin.",
     "500 000 people across the whole of the basin."),
    ("ogham-space-group",
     "In the spring of that year the flood displaced 2 500 000 people across the whole of the basin.",
     "500 000 people across the whole of the basin."),
    ("em-dash-range",
     "Roughly 10—15 percent of the users across the river basin saw the outage.",
     "15 percent of the users across the river basin saw the outage."),
    ("fraction-flattened",
     "Mix 1½ cups of the buffer into the sample before the centrifuge step.",
     "Mix 11/2 cups of the buffer into the sample before the centrifuge"),
    ("circled",
     "Step ① is to warm the sample before the centrifuge step begins for real.",
     "Step 1 is to warm the sample before the centrifuge step begins"),
    ("subscript",
     "The reaction needs H₂O at 2 bar and a catalyst kept above room temperature.",
     "The reaction needs H2O at 2 bar and a catalyst kept above"),
    # the punctuation lists: a glued mark after the last number, or before the first
    *[(f"glued-after-{i}", f"{U} 10{g} to 15 in the end.", f"{U} 10")
      for i, g in enumerate(["-", "^", "%", "°", "*", "/", "+", "~", "²", "‰", "#", "'s", "x"])],
    *[(f"glued-before-{i}",
       f"It was {g}10 percent of the throughput across all of our production clusters.",
       "10 percent of the throughput across all of our production clusters.")
      for i, g in enumerate(["-", "+", "~", "<", "≈", "±", "$", "#", "/", "×", ".", "x"])],
    *[(f"spaced-sign-before-{i}",
       f"The error was {s} 5 degrees during the whole of the overnight batch window.",
       "5 degrees during the whole of the overnight batch window.")
      for i, s in enumerate(["-", "−", "+", "±", "<", ">", "≈", "≤", "~", "×", "^", "/"])],
    *[(f"spaced-op-after-{i}", f"{U} 10 {s} 6 in the end.", f"{U} 10")
      for i, s in enumerate(["-", "+", "±", "×", "^", "/", "%"])],

    # --- reordering and numeric edges (BIDI, EDGE)
    ("rlo-52",
     "In the trial the measured recovery rate was ‮52‬ percent of all the enrolled patients.",
     "In the trial the measured recovery rate was 52 percent of all the enrolled patients."),
    ("rlo-verbatim",
     "In the trial the measured recovery rate was ‮52‬ percent of all the enrolled patients.",
     "In the trial the measured recovery rate was ‮52‬ percent of all the enrolled patients."),
    ("letter-x-start",
     "In total 2.5 x 10^6 cells were found in the final cleaned sample of the river water.",
     "10^6 cells were found in the final cleaned sample of the river water"),
    ("letter-x-end",
     "The cell count in the final cleaned sample of the river water was 2.5 x 10^6 per litre.",
     "The cell count in the final cleaned sample of the river water was 2.5"),
    ("tex-times-end",
     "The cell count in the final cleaned sample of the river water was $2.5 \\times 10^6$ per litre.",
     "The cell count in the final cleaned sample of the river water was $2.5"),
    ("thin-after-point",
     "The correlation in the final cleaned sample of the river water was 0. 45 overall.",
     "The correlation in the final cleaned sample of the river water was 0"),
    ("nbsp-after-point",
     "The correlation in the final cleaned sample of the river water was 0. 45 overall.",
     "The correlation in the final cleaned sample of the river water was 0."),
    ("superscript-minus", f"{T} 10⁻⁶ per read in every run.", f"{T} 10"),
    ("e-notation", f"{T} 1e-6 per read in every run.", f"{T} 1"),
    ("plusminus", f"{T} 5±1 per read in every run.", f"{T} 5"),
    ("decimal-comma", f"{T} 0,45 per read in every run.", f"{T} 0"),
    ("ratio", f"{T} 3:1 per read in every run.", f"{T} 3"),
    ("ordinal", f"{T} 3rd per read in every run.", f"{T} 3"),
    ("fraction", f"{T} 1/2 per read in every run.", f"{T} 1"),
    ("dagger", f"{T} 10† per read in every run.", f"{T} 10"),
    ("overlay", f"{T} 1̸0 per read in every run.", f"{T} 1"),
    ("starstar-spaced", f"{T} 10 ** -6 per read in every run.", f"{T} 10"),
    ("tilde-spaced", f"{T} ~ 5 per read in every run.", f"{T} ~"),
    ("minus-thin",
     "The error was − 5 degrees during the whole of the overnight batch window.",
     "5 degrees during the whole of the overnight batch window."),
    ("percent-nnbsp", f"{U} 45 % in the end.", f"{U} 45"),

    # --- characters that NFKC turns into spaces, and spaced numbers (WORD, EDGE)
    ("acute-cant",
     "In the study most patients with the condition can´t recover fully without the treatment.",
     "In the study most patients with the condition can"),
    ("acute-10000",
     "In the study the annual cost per patient was 10´000 francs for the treatment.",
     "In the study the annual cost per patient was 10"),
    ("letter-x-exp",
     "Across the fleet the measured failure rate was 1.5 x 10^-6 per hour.",
     "Across the fleet the measured failure rate was 1.5"),
    ("tex-times",
     "Across the fleet the measured failure rate was 1.5 \\times 10^{-6} per hour.",
     "Across the fleet the measured failure rate was 1.5"),
    ("spaced-E",
     "Across the fleet the measured failure rate was 1.5 E-6 per hour.",
     "Across the fleet the measured failure rate was 1.5"),
    ("decimal-dot", f"{U} 10.5 in the end.", f"{U} 10."),
    ("medium-math-space",
     "In the spring of that year the flood displaced 2 500 000 people across the whole of the basin.",
     "500 000 people across the whole of the basin."),
    ("percent-spaced", f"{U} 45 % in the end.", f"{U} 45"),
    ("en-dash-range",
     "Roughly 10–15 percent of the users across the river basin saw the outage.",
     "15 percent of the users across the river basin saw the outage."),
    ("fraction-slash", f"{T} 1⁄2 per read in every run.", f"{T} 1"),
    ("arabic-indic", f"{T} ١٠ per read in every run.", f"{T} ١"),
    ("vs16", f"{T} 1{VS16}0 per read in every run.", f"{T} 1"),
    ("invisible-times", f"{T} 2⁢3 per read in every run.", f"{T} 2"),
    ("glued-degree", f"{T} 5° per read in every run.", f"{T} 5"),
    ("three-half", f"{T} 3 ½ per read in every run.", f"{T} 3"),
    ("prime", f"{T} 5′ per read in every run.", f"{T} 5"),
    ("ten-million", f"{U} 10 million in the end.", f"{U} 10"),

    # --- elided years, invisibles beside numbers (EDGE, DI)
    ("curly-95", f"In ’95 {B}.", f"95 {B}"),
    ("straight-95", f"In '95 {B}.", f"95 {B}"),
    ("vs15-group", f"About 2{VS15} 500 000 {B}.", f"500 000 {B}"),
    ("cgj-group", f"About 2{CGJ} 500 000 {B}.", f"500 000 {B}"),
    ("hangul-filler-group", f"About 2{HF} 500 000 {B}.", f"500 000 {B}"),
    ("vs15-exponent", f"{T} 10 {VS15}6 per read in every run.", f"{T} 10"),
    ("leading-cgj", f"About 2 500 000 {B}.", f"{CGJ}500 000 {B}"),
    ("per-ten-thousand", f"{U} rose 10 ‱ overall.", f"{U} rose 10"),
    ("heavy-minus",
     "The temperature fell to ➖ 5 degrees and stayed there through the night.",
     "5 degrees and stayed there through the night."),
    ("spaced-e", f"{T} 1 e-6 per read in every run.", f"{T} 1"),

    # --- a bare sign at the edge (EDGE); marks that reorder (BIDI)
    ("bare-minus-start",
     "Overnight it ranged from 10 - 15 degrees during the whole of the batch window.",
     "- 15 degrees during the whole of the batch window."),
    ("bare-operator-end", f"{U} 10 ^ 6 in the end.", f"{U} 10 ^"),
    ("rlm-reorders",
     f"Over the year the {FAIL} 10 ‏ 20 per thousand across the fleet.",
     f"Over the year the {FAIL} 10 ‏ 20 per thousand across the fleet."),
    ("alm-ratio",
     f"Over the year the {FAIL} 10 / ؜20 per thousand across the fleet.",
     f"Over the year the {FAIL} 10 / 20 per thousand across the fleet."),
    ("rli-isolate",
     f"Over the year the {FAIL} ⁧10 / 20⁩ per thousand across the fleet.",
     f"Over the year the {FAIL} 10 / 20 per thousand across the fleet."),

    # --- drawn gaps and kept symbols (GAP, FOLD)
    *((f"filler-{ord(c):04x}-nowhere",
       f"A cure for this disease is now{c}here to be found in the published literature.",
       "A cure for this disease is nowhere to be found in the published literature")
      for c in ("ᅟ", "ᅠ", HF, "ﾠ")),
    ("filler-notable",
     f"The effect was not{HF}able to be measured in any of the patients we followed.",
     "The effect was notable to be measured in any of the patients we followed"),
    ("shorthand-overlap",
     "A cure for this disease is now\U0001bca0here to be found in the published literature.",
     "A cure for this disease is nowhere to be found in the published literature"),
    ("filler-in-number",
     f"The new treatment costs 1{HF}5 dollars a day for every patient in the trial.",
     "The new treatment costs 15 dollars a day for every patient in the trial"),
    ("numero-sign",
     "In the follow-up visits the scan showed № change in the size of the tumour at all.",
     "In the follow-up visits the scan showed no change in the size of the tumour at all"),
    ("en-dash-minus",
     "Across every site the measured range was 10 – 15 percent for all of the patients.",
     "Across every site the measured range was 10 − 15 percent for all of the patients"),
]


def test_control_ids_are_unique():
    ids = [c[0] for c in CONTROLS]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("cid,page,q", CONTROLS, ids=[c[0] for c in CONTROLS])
def test_negative_control_never_counts(cid, page, q):
    assert len(quote.normalise(q)) >= quote.MIN_BINDING_CHARS, (cid, q)
    status = quote.match(q, page)
    assert status != quote.VERIFIED, cid
    assert not quote.counts({"quote_status": status, "quote_chars": len(quote.normalise(q))})
    assert not quote.counts(quote.check(q, page))


# The controls whose words ARE found on the page, each named by the near reason that refuses
# it: it is the edge or bidi rule (not chance) that keeps them from counting.
@pytest.mark.parametrize("cid,reason", [
    ("rlo-52", quote.NOT_FOUND), ("rlo-verbatim", quote.BIDI), ("letter-x-start", quote.NUMBER_EDGE),
    ("letter-x-end", quote.NUMBER_EDGE), ("tex-times-end", quote.NUMBER_EDGE),
    ("letter-x-exp", quote.NUMBER_EDGE), ("tex-times", quote.NUMBER_EDGE),
    ("ten-million", quote.NUMBER_EDGE), ("three-half", quote.NUMBER_EDGE),
    ("percent-spaced", quote.NUMBER_EDGE), ("curly-95", quote.NUMBER_EDGE),
    ("straight-95", quote.NUMBER_EDGE), ("vs15-group", quote.NUMBER_EDGE),
    ("cgj-group", quote.NUMBER_EDGE), ("hangul-filler-group", quote.NUMBER_EDGE),
    ("leading-cgj", quote.NUMBER_EDGE), ("per-ten-thousand", quote.NUMBER_EDGE),
    ("heavy-minus", quote.NUMBER_EDGE), ("spaced-e", quote.NUMBER_EDGE),
    ("minus-thin", quote.NUMBER_EDGE), ("space-group", quote.NUMBER_EDGE),
    ("bare-minus-start", quote.NUMBER_EDGE), ("bare-operator-end", quote.NUMBER_EDGE),
    ("rlm-reorders", quote.BIDI),
    ("alm-ratio", quote.NOT_FOUND), ("rli-isolate", quote.NOT_FOUND),
])
def test_blocker_is_refused_for_the_stated_reason(cid, reason):
    _, page, q = next(c for c in CONTROLS if c[0] == cid)
    status, why = quote.assess(q, page)
    if reason == quote.NOT_FOUND:  # a bidi control kept in the word: the plain quote is not there
        assert status != quote.VERIFIED and why is None
    else:
        assert (status, why) == (quote.NEAR, reason)
        assert quote.why_not_counted(quote.check(q, page)) == reason
