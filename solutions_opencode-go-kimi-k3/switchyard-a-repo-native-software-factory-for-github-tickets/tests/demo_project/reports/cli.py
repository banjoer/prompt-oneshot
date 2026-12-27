from __future__ import annotations

import argparse
import sys

from .format import read_rows, render_plain


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="reports")
    parser.add_argument("--input", default=None, help="Optional TSV input file")
    args = parser.parse_args(argv)
    rows = read_rows(args.input)
    sys.stdout.write(render_plain(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
