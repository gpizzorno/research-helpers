"""Format numbers for a table or a sentence, whatever the markup: LaTeX, Markdown, or plain text."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

__all__ = ['EM_DASH', 'MINUS', 'bare', 'dash_range', 'half_up', 'minus']

EM_DASH = '—'  # for empty cells
MINUS = '\N{MINUS SIGN}'  # minus sign

# a hyphen used as a sign
SIGN_HYPHEN = re.compile(r'(?<!\d)-(?=[\d.])')

BARE_ZERO = re.compile(r'(?<![\d.])0\.')


def half_up(value: float, places: int = 2) -> str:
    """Round half away from zero, the rounding expected by a reader, unlike 'format'.

    Arguments:
        value: the number to round.
        places: decimal places to keep.

    Returns:
        The rounded number, as a string with exactly 'places' decimals.

    """
    quantum = Decimal(1).scaleb(-places)
    return str(Decimal(repr(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def bare(text: str) -> str:
    """Drop the leading zero from every number in 'text'.

    Arguments:
        text: formatted text, e.g. '0.82'.

    Returns:
        The text with leading zeroes removed, e.g. '.82'.

    """
    return BARE_ZERO.sub('.', text)


def dash_range(text: str, dash: str = '--') -> str:
    """Typeset a range with an en-dash.

    Arguments:
        text: a range written with a hyphen, e.g. '1337-1362'.
        dash: the replacement for the hyphen, e.g. '--' (an en-dash in LaTeX).

    Returns:
        The range, typeset.

    """
    return text.replace('-', dash)


def minus(text: str) -> str:
    """Set hyphens in a formatted number as real minus signs.

    Arguments:
        text: formatted text, e.g. '-0.82' or '1.2e-5'.

    Returns:
        The text with each hyphen that is a sign replaced by 'MINUS'.

    """
    return SIGN_HYPHEN.sub(MINUS, text)
