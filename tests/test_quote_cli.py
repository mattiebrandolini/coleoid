"""The ``coleoid-quote`` command: exit 0 when the quote counts, 1 when it does not
(near or not found), 2 when an input cannot be read."""

import json

import pytest

from coleoid_publishing.quote import cli

PAGE = ("The scheduler assigns each job to the least loaded worker, re-balancing every thirty "
        "seconds so that no single worker carries more than twice the average load.")
HONEST = "assigns each job to the least loaded worker, re-balancing every thirty seconds"


@pytest.fixture
def page(tmp_path):
    p = tmp_path / "page.txt"
    p.write_text(PAGE, encoding="utf-8")
    return str(p)


def run_json(capsys, argv):
    code = cli.main(argv + ["--json"])
    return code, json.loads(capsys.readouterr().out)


def test_a_verified_quote_counts_and_exits_0(capsys, page):
    code, out = run_json(capsys, ["--quote", HONEST, "--page", page])
    assert code == 0
    assert out["quote_status"] == "verified" and out["counts"] is True
    assert out["why_not_counted"] is None and out["near_reason"] is None and out["drift"] is None
    assert out["quote_chars"] == len(HONEST.casefold())


def test_a_short_quote_on_the_page_does_not_count(capsys, page):
    code, out = run_json(capsys, ["--quote", "least loaded worker", "--page", page])
    assert code == 1
    assert (out["quote_status"], out["counts"], out["why_not_counted"]) == ("near", False, "short")


def test_an_exact_short_quote_shows_no_drift(capsys, page):
    code, out = run_json(capsys, ["--quote", "least loaded worker", "--page", page])
    assert code == 1 and out["drift"] is None
    cli.main(["--quote", "least loaded worker", "--page", page])
    assert "drift" not in capsys.readouterr().out


def test_a_quote_not_on_the_page_does_not_count(capsys, page):
    q = "assigns each job to the most loaded worker, never re-balancing at all during the day"
    code, out = run_json(capsys, ["--quote", q, "--page", page])
    assert code == 1
    assert (out["quote_status"], out["why_not_counted"], out["drift"]) == ("not-found", "not-found", None)


def test_a_near_quote_shows_its_drift(tmp_path, capsys):
    text = ("The selector was evaluated offline on historical data from one repository, and it "
            "does not run in production at any of the companies we surveyed in this study. The "
            "authors note that further work is needed before any deployment could be considered "
            "safe in later releases.")
    p = tmp_path / "page.txt"
    p.write_text(text, encoding="utf-8")
    code, out = run_json(capsys, ["--quote", text.replace("does not run", "does run"), "--page", str(p)])
    assert code == 1
    assert (out["quote_status"], out["why_not_counted"]) == ("near", "drift")
    assert "and it does «…» run in production" in out["drift"]


def test_a_quote_ending_on_a_number_does_not_count(tmp_path, capsys):
    p = tmp_path / "page.txt"
    p.write_text("Overall 10 percent of the users in the river basin saw the outage on 12 May.", encoding="utf-8")
    code, out = run_json(capsys, ["--quote", "percent of the users in the river basin saw the outage on 12",
                                  "--page", str(p)])
    assert code == 1
    assert (out["quote_status"], out["near_reason"], out["why_not_counted"]) == ("near", "number-edge", "number-edge")


def test_the_quote_may_come_from_a_file(tmp_path, capsys, page):
    q = tmp_path / "quote.txt"
    q.write_text(HONEST + "\n", encoding="utf-8")
    code, out = run_json(capsys, ["--quote-file", str(q), "--page", page])
    assert code == 0 and out["counts"] is True


def test_plain_output_names_the_status_and_the_verdict(capsys, page):
    assert cli.main(["--quote", HONEST, "--page", page]) == 0
    assert capsys.readouterr().out.startswith("VERIFIED (")
    assert cli.main(["--quote", "least loaded worker", "--page", page]) == 1
    assert "does not count (short)" in capsys.readouterr().out


def test_a_missing_page_exits_2(tmp_path, capsys):
    assert cli.main(["--quote", HONEST, "--page", str(tmp_path / "absent.txt"), "--json"]) == 2
    assert "could not read input" in capsys.readouterr().err


def test_a_page_that_is_not_utf8_exits_2(tmp_path, capsys):
    p = tmp_path / "page.txt"
    p.write_bytes(b"caf\xe9 au lait")
    assert cli.main(["--quote", HONEST, "--page", str(p)]) == 2
    assert "UnicodeDecodeError" in capsys.readouterr().err


def test_a_missing_quote_file_exits_2(tmp_path, page):
    assert cli.main(["--quote-file", str(tmp_path / "absent.txt"), "--page", page]) == 2
