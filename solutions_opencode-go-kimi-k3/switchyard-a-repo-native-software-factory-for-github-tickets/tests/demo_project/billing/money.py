from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP


def round_money(amount: Decimal) -> Decimal:
    return Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_money(amount: Decimal) -> str:
    return f"{round_money(amount):.2f}"
