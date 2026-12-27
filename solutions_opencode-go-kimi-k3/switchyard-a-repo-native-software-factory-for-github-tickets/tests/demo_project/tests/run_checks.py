#!/usr/bin/env python3
"""Deterministic validation commands for the demo reports project."""
from __future__ import annotations

import csv
import importlib.util
import io
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Python puts tests/ (not the repository root) first on sys.path for script execution.
# Make imports independent of the caller's environment and PYTHONPATH.
sys.path.insert(0, str(ROOT))
EXPECTED_PLAIN = "name\tnote\nAda\thello, world\nBob\tsay \"hi\"\nCy\tline1\nline2\n"


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    raise SystemExit(1)


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "reports", *args],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def check_plain() -> None:
    cp = run_cli()
    if cp.returncode != 0:
        fail(f"reports CLI failed: {cp.stderr}")
    if cp.stdout != EXPECTED_PLAIN:
        fail(f"plain output mismatch: {cp.stdout!r}")


def check_csv() -> None:
    spec = importlib.util.find_spec("reports.csv")
    if spec is None:
        return
    from reports.csv import render_csv
    from reports.format import SAMPLE_ROWS

    text = render_csv([list(r) for r in SAMPLE_ROWS])
    parsed = list(csv.reader(io.StringIO(text)))
    if parsed != [list(r) for r in SAMPLE_ROWS]:
        fail(f"CSV roundtrip mismatch: {parsed!r}")
    if '"hello, world"' not in text:
        fail("CSV did not quote embedded comma")
    if '""hi""' not in text:
        fail("CSV did not double embedded quotes")


def check_cli_format() -> None:
    cp = run_cli("--help")
    if cp.returncode != 0:
        fail("reports --help failed")
    if "--format" not in cp.stdout:
        return
    cp2 = run_cli("--format", "plain")
    if cp2.returncode != 0 or cp2.stdout != EXPECTED_PLAIN:
        fail(f"--format plain failed: {cp2.stdout!r} {cp2.stderr}")
    if importlib.util.find_spec("reports.csv") is not None:
        cp3 = run_cli("--format", "csv")
        if cp3.returncode != 0:
            fail(f"--format csv failed: {cp3.stderr}")
        parsed = list(csv.reader(io.StringIO(cp3.stdout)))
        from reports.format import SAMPLE_ROWS

        if parsed != [list(r) for r in SAMPLE_ROWS]:
            fail(f"--format csv roundtrip mismatch: {parsed!r}")


def check_money() -> None:
    if importlib.util.find_spec("billing.money") is None:
        return
    from billing.money import format_money

    if format_money(Decimal("2.345")) != "2.35":
        fail("2.345 must round half away from zero to 2.35")
    if format_money(Decimal("-2.345")) != "-2.35":
        fail("-2.345 must round half away from zero to -2.35")
    if format_money(Decimal("1.005")) != "1.01":
        fail("1.005 must round half away from zero to 1.01")


def check_currency() -> None:
    if importlib.util.find_spec("reports.currency") is None:
        return
    from reports.currency import format_currency

    if format_currency(Decimal("12.345"), "USD") != "USD 12.35":
        fail("USD formatting mismatch")
    if format_currency(Decimal("-0.005"), "EUR") != "EUR -0.01":
        fail("EUR negative formatting mismatch")


def main() -> int:
    if importlib.util.find_spec("reports") is None:
        fail("reports package missing")
    check_plain()
    check_csv()
    check_cli_format()
    check_money()
    check_currency()
    print("checks ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
