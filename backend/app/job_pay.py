"""Extract disclosed INR pay from a listing so it can be shown and sorted.

Most Indian listings hide pay in free text ("₹25,000/month", "6–8 LPA",
"CTC up to 9 LPA"). We only recognise explicit figures with a currency or a
lakh/LPA marker; nothing is inferred, and anything not in INR stays a label
only (so a USD range is shown but never mixed into an INR sort).
"""

from __future__ import annotations

import re

_LPA_RANGE_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|lakh|l\b)?\s*(?:-|–|to)\s*"
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|lakh|pa|p\.a\.|l\b)",
    re.IGNORECASE,
)
_LPA_SINGLE_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|lakh|pa|p\.a\.|l\b)", re.IGNORECASE
)
_MONTH_RANGE_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:-|–|to)\s*(?:₹|rs\.?|inr)?\s*"
    r"(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:/|per\s+)?(month|mo|monthly)\b",
    re.IGNORECASE,
)
_MONTH_SINGLE_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:/|per\s+)?(month|mo|monthly)\b",
    re.IGNORECASE,
)
_YEAR_RANGE_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:-|–|to)\s*(?:₹|rs\.?|inr)?\s*"
    r"(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:/|per\s+)?(year|yr|annum|annual)",
    re.IGNORECASE,
)
_YEAR_SINGLE_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:/|per\s+)?(year|yr|annum|annual)",
    re.IGNORECASE,
)


def _num(text: str, k: bool = False) -> float:
    value = float(text.replace(",", ""))
    if k:
        value *= 1000
    return value


def _fmt_monthly(value: float) -> str:
    return f"₹{int(round(value)):,}/mo"


def parse_pay(description: str, salary_field: str = "") -> tuple[int | None, str]:
    """Return (monthly INR, display label). Monthly is None unless INR-derived."""
    candidates: list[tuple[float, str]] = []

    text = (salary_field or "").strip()
    if text:
        for pattern in (_LPA_RANGE_RE, _LPA_SINGLE_RE):
            match = pattern.search(text)
            if match:
                low = _num(match.group(1))
                candidates.append((low * 100_000 / 12, text))
                break
        else:
            for pattern in (_MONTH_RANGE_RE, _MONTH_SINGLE_RE, _YEAR_RANGE_RE, _YEAR_SINGLE_RE):
                match = pattern.search(text)
                if not match:
                    continue
                low = _num(match.group(1), bool(match.group(2)))
                groups = match.groups()
                period = groups[-1]
                if period.lower() in ("year", "yr", "annum", "annual"):
                    candidates.append((low / 12, text))
                else:
                    candidates.append((low, text))
                break

    body = (description or "")[:3000]
    match = _MONTH_RANGE_RE.search(body)
    if match:
        low = _num(match.group(1), bool(match.group(2)))
        high = _num(match.group(3), bool(match.group(4)))
        candidates.append(((low + high) / 2, f"₹{int(low):,}–{int(high):,}/mo"))
    else:
        match = _MONTH_SINGLE_RE.search(body)
        if match:
            low = _num(match.group(1), bool(match.group(2)))
            candidates.append((low, _fmt_monthly(low)))
        else:
            match = _LPA_RANGE_RE.search(body)
            if match:
                low = _num(match.group(1))
                high = _num(match.group(2))
                candidates.append(((low + high) / 2 * 100_000 / 12, f"₹{low:g}–{high:g} LPA"))
            else:
                match = _LPA_SINGLE_RE.search(body)
                if match:
                    low = _num(match.group(1))
                    candidates.append((low * 100_000 / 12, f"₹{low:g} LPA"))
                else:
                    match = _YEAR_RANGE_RE.search(body)
                    if match:
                        low = _num(match.group(1), bool(match.group(2)))
                        high = _num(match.group(3), bool(match.group(4)))
                        candidates.append(((low + high) / 2 / 12, f"₹{int(low):,}–{int(high):,}/yr"))
                    else:
                        match = _YEAR_SINGLE_RE.search(body)
                        if match:
                            low = _num(match.group(1), bool(match.group(2)))
                            candidates.append((low / 12, f"₹{int(low):,}/yr"))

    if not candidates:
        return None, text
    monthly, label = candidates[0]
    if monthly <= 0:
        return None, text
    return int(round(monthly)), label
