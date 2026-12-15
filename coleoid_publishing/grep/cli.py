"""``coleoid-grep``: run the prohibition grep over one file.

Exit 0 = clean, 1 = prohibited spans found, 2 = could not evaluate (any
missing, unreadable or malformed list, an unknown project, an unreadable or
empty file). Nothing turns an error into 0.
"""

from __future__ import annotations

import argparse
import json
import sys

from coleoid_publishing.grep import runner


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="coleoid-grep", description=__doc__.splitlines()[0])
    parser.add_argument("--file", required=True, help="the draft to scan (UTF-8)")
    parser.add_argument("--project", default=None, help="also load <lists-dir>/projects/<project>.yaml")
    parser.add_argument("--lists-dir", default=None,
                        help=f"directory holding global.yaml and projects/ (default: ${runner.ENV_LISTS_DIR})")
    parser.add_argument("--private-list", default=None,
                        help=f"the REQUIRED private list (default: ${runner.ENV_PRIVATE_LIST})")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    try:
        result = runner.evaluate(args.file, args.project, args.lists_dir, args.private_list)
    except Exception as e:  # noqa: BLE001 -- fail closed on the unforeseen too
        result = runner.Result(runner.EXIT_CANNOT_EVALUATE, [], [], f"unexpected error: {type(e).__name__}: {e}")
    if args.json:
        print(json.dumps(result.as_dict(), indent=2, ensure_ascii=False))
    else:
        print(runner.render_text(result, args.file))
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
