# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How a figure reads once it is small enough to fit on the page.

Every formatter takes exactly one number, and reads a None as zero.
"""
from __future__ import annotations

_MILLION = 1_000_000
_BILLION = 1_000_000_000


def fmt_money(number: float | None) -> str:
    """Compact dollar formatter (`$1.2K`, `$3.40M`)."""
    dollars = float(number or 0)
    if dollars >= _MILLION:
        millions = dollars / _MILLION
        return f"${millions:.2f}M"
    if dollars >= 1_000:
        thousands = dollars / 1_000
        return f"${thousands:.1f}K"
    if dollars < 10:
        return f"${dollars:.2f}"
    return f"${dollars:.0f}"


def fmt_money_exact(number: float | None) -> str:
    """Whole-dollar formatter with thousands separators (`$12,345`)."""
    amount = round(float(number or 0))
    return "${}".format(format(amount, ","))


def fmt_tokens(number: float | None) -> str:
    """Compact token-count formatter (`1K`, `3.4M`, `1.20B`)."""
    tokens = float(number or 0)
    if tokens >= _BILLION:
        decimals = 0 if tokens >= 10 * _BILLION else 2
        billions = tokens / _BILLION
        return "{}B".format(format(billions, f".{decimals}f"))
    if tokens >= _MILLION:
        decimals = 0 if tokens >= 10 * _MILLION else 1
        millions = tokens / _MILLION
        return "{}M".format(format(millions, f".{decimals}f"))
    if tokens >= 1_000:
        thousands = tokens / 1_000
        return f"{thousands:.0f}K"
    return str(round(tokens))


def fmt_num(number: float | None) -> str:
    """Integer with thousands separators."""
    whole = round(float(number or 0))
    return format(whole, ",")
