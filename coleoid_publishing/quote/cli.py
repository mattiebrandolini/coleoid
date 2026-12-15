"""``coleoid-quote``: check whether a quote appears on a page, word for word.

Exit 0 = the quote counts (verified, at least 40 normalised characters),
1 = it does not count (near or not found; a near match is shown with its
drift), 2 = could not read the input.

The page is read as plain UTF-8 text. Turning an HTML page into text (two
views that must agree, an encoding allowlist, quote barriers) is the caller's
job and is not part of this extract; see README.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from coleoid_publishing.quote import verifier


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="coleoid-quote", description=__doc__.splitlines()[0])
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--quote", help="the quote text")
    src.add_argument("--quote-file", help="a file holding the quote (UTF-8)")
    parser.add_argument("--page", required=True, help="a file holding the page text (UTF-8)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    try:
        quote = args.quote if args.quote is not None else Path(args.quote_file).read_text(encoding="utf-8")
        page = Path(args.page).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERROR: could not read input: {type(e).__name__}: {e}", file=sys.stderr)
        return 2
    source = verifier.check(quote, page)
    reason = verifier.why_not_counted(source)
    out = {**source, "counts": reason is None, "why_not_counted": reason,
           # Drift only when the words differ: a near quote found word for word (too short, a
           # number at its edge, a bidi page) has none, and would show every word as drift.
           "drift": verifier.drift(quote, page) if reason == verifier.DRIFT else None}
    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        line = f"{source['quote_status'].upper()} ({source['quote_chars']} normalised characters)"
        print(line + (": COUNTS" if reason is None else f": does not count ({reason})"))
        if out["drift"]:
            print(f"  drift: {out['drift']}")
    return 0 if reason is None else 1


if __name__ == "__main__":
    sys.exit(main())
