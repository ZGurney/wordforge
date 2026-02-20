"""Jinja2 Environment factory with wordforge built-in filters."""

from __future__ import annotations

import datetime

import jinja2


# ── Filters ──────────────────────────────────────────────────────────────────

_ONES = [
    "", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _wordify(value: int) -> str:
    """Convert integer 0–99 to English word form."""
    n = int(value)
    if n == 0:
        return "zero"
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    return _TENS[tens] + ("-" + _ONES[ones] if ones else "")


def _date_format(value: str | datetime.date | datetime.datetime, fmt: str = "%d %B %Y") -> str:
    """Format a date/datetime/string as a human-readable date."""
    if isinstance(value, str):
        for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"):
            try:
                value = datetime.datetime.strptime(value, pattern)
                break
            except ValueError:
                continue
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.strftime(fmt)
    return str(value)


def _currency(value: float | int | str, symbol: str = "£") -> str:
    """Format a number as currency with two decimal places."""
    try:
        return f"{symbol}{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)


def _nl2br(value: str) -> str:
    """Replace newlines with literal \\n (future: <w:br/> injection)."""
    return str(value).replace("\n", "\n")  # Placeholder; real <w:br> injection is future scope


# ── Environment factory ───────────────────────────────────────────────────────

def make_env(strict: bool = False) -> jinja2.Environment:
    """Create the wordforge Jinja2 Environment.

    Args:
        strict: If True, undefined variables raise MissingVariableError.
                If False (default), undefined variables render as empty string.
    """
    undefined_cls: type[jinja2.Undefined]
    if strict:
        undefined_cls = _CapturingStrictUndefined
    else:
        undefined_cls = jinja2.Undefined

    env = jinja2.Environment(
        autoescape=False,
        keep_trailing_newline=False,
        undefined=undefined_cls,
    )
    env.filters["wordify"] = _wordify
    env.filters["date_format"] = _date_format
    env.filters["currency"] = _currency
    env.filters["nl2br"] = _nl2br
    return env


class _CapturingStrictUndefined(jinja2.StrictUndefined):
    """Strict undefined that wraps the UndefinedError for better diagnostics."""

    def _fail_with_undefined_error(self, *args, **kwargs):  # type: ignore[override]
        from .exceptions import MissingVariableError

        name = self._undefined_name or "<unknown>"
        raise MissingVariableError(
            f"Variable {name!r} is not defined",
            variables=[name],
        )

    __str__ = _fail_with_undefined_error
    __iter__ = _fail_with_undefined_error
    __bool__ = _fail_with_undefined_error
