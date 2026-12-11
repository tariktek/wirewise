"""Component values as written on BOMs: '47k', '4k7', '2.2M', '680', '100nF', '4.7uF', '10 µF'."""

from __future__ import annotations

import re

_PREFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0, "k": 1e3, "K": 1e3,
           "M": 1e6, "R": 1.0, "r": 1.0}
_UNIT_WORDS = {"ohm": ("ohm", "ohms", "Ω", "r"), "F": ("f", "farad")}


def parse_value(text: str, unit: str) -> float | None:
    """The value in ohms or farads, or None when it cannot be read or is in another unit.
    Accepts SI prefixes with the prefix as the decimal point (4k7, 2M2, 4R7) and an optional unit."""
    s = str(text).strip().replace(",", ".").replace(" ", "")
    if not s:
        return None
    low = s.lower()
    for word in sorted(_UNIT_WORDS[unit], key=len, reverse=True):
        if low.endswith(word.lower()) and len(s) > len(word):
            rest = s[: -len(word)]
            # 'r' is both a unit and the decimal point (4R7); only strip it at the very end of '470R'.
            if word == "r" and not re.fullmatch(r"\d+(\.\d+)?[R r]?", s):
                break
            s = rest
            break
    else:
        other = "F" if unit == "ohm" else "ohm"
        if any(low.endswith(w.lower()) for w in _UNIT_WORDS[other] if w != "r"):
            return None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([pnuµμmkKMRr]?)(\d*)", s)
    if not m:
        return None
    whole, prefix, frac = m.groups()
    if frac and "." in whole:
        return None
    if unit == "F" and prefix in ("R", "r", "k", "K", "M"):
        return None
    if unit == "ohm" and prefix in ("p", "n", "u", "µ", "μ"):
        return None
    number = float(f"{whole}.{frac}" if frac else whole)
    if unit == "F" and not prefix:
        return None  # a bare number of farads is never meant on a hobby BOM
    return number * _PREFIX[prefix]


def fmt(value: float, unit: str) -> str:
    """Short engineering form: 47000 -> '47k', 1e-5 -> '10uF'."""
    steps = [(1e6, "M"), (1e3, "k"), (1, "")] if unit == "ohm" else [(1e-3, "m"), (1e-6, "u"), (1e-9, "n"), (1e-12, "p")]
    for scale, prefix in steps:
        if value >= scale * 0.999:
            return f"{value / scale:.3g}{prefix}" + ("F" if unit == "F" else "")
    return f"{value:.3g}" + ("F" if unit == "F" else "")
