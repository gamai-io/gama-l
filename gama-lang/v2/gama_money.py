"""Money and VAT with the rounding mode said out loud.

A receipt that hashes a number is only as good as the number's definition: 17% of 27939.60 is
4749.732, and whether the posted amount is 4749.73 or 4749.74 depends on the rule, not on the
arithmetic. This module makes the rule an argument, uses ISO 4217 minor units, and refuses to guess
a currency it does not know.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_EVEN, ROUND_HALF_UP, ROUND_DOWN, ROUND_UP, ROUND_FLOOR

# ISO 4217 minor units, only the ones that are not 2 plus the common ones.
MINOR_UNITS = {
    "BAM": 2, "EUR": 2, "USD": 2, "GBP": 2, "CHF": 2, "RSD": 2, "HRK": 2, "TRY": 2,
    "JPY": 0, "KRW": 0, "ISK": 0, "VND": 0, "CLP": 0, "XOF": 0, "XAF": 0,
    "KWD": 3, "BHD": 3, "OMR": 3, "JOD": 3, "TND": 3, "IQD": 3, "LYD": 3,
    "CLF": 4, "UYW": 4,
}

MODES = {
    "half_even": ROUND_HALF_EVEN,   # banker's: 0.5 goes to the even digit (ISO 80000-1 default)
    "half_up": ROUND_HALF_UP,       # what most invoices in the region still use
    "down": ROUND_DOWN,
    "up": ROUND_UP,
    "floor": ROUND_FLOOR,
}


class MoneyError(ValueError):
    pass


def _dec(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        # A float that came from a literal like 0.1 must not carry its binary tail into money.
        return Decimal(str(value))
    try:
        return Decimal(str(value))
    except Exception:
        raise MoneyError("%r is not a number" % (value,)) from None


def minor_units(currency: str) -> int:
    code = str(currency or "").upper()
    if code not in MINOR_UNITS:
        raise MoneyError("unknown currency %r (add it to MINOR_UNITS deliberately)" % currency)
    return MINOR_UNITS[code]


def mode(name: str | None):
    key = (name or "half_even").lower()
    if key not in MODES:
        raise MoneyError("unknown rounding mode %r (try %s)" % (name, ", ".join(sorted(MODES))))
    return MODES[key]


def quantize(value, currency: str = "BAM", rounding: str = "half_even") -> Decimal:
    """Round to the currency's minor unit with an explicit mode."""
    units = minor_units(currency)
    exp = Decimal(1).scaleb(-units)
    return _dec(value).quantize(exp, rounding=mode(rounding))


def vat(net, rate, currency: str = "BAM", rounding: str = "half_even") -> dict:
    """VAT on a net amount. `rate` is a fraction (0.17) or a percentage (17)."""
    net_d = _dec(net)
    rate_d = _dec(rate)
    if rate_d > 1:
        rate_d = rate_d / Decimal(100)
    if rate_d < 0:
        raise MoneyError("rate must not be negative")
    vat_d = quantize(net_d * rate_d, currency, rounding)
    gross_d = quantize(net_d + vat_d, currency, rounding)
    return {"net": quantize(net_d, currency, rounding), "rate": rate_d,
            "vat": vat_d, "gross": gross_d, "currency": str(currency).upper(),
            "rounding": (rounding or "half_even").lower()}


def vat_lines(lines, rate, currency: str = "BAM", per_line: bool = True,
              rounding: str = "half_even") -> dict:
    """VAT over several lines; `per_line=False` rounds once on the total.

    The two answers differ by a cent on purpose: 3 × 0.005 rounds to 0.02 per line but 0.01 on the
    total with half_up. The choice is recorded with the result.
    """
    nets = [_dec(value) for value in lines]
    if not nets:
        raise MoneyError("no lines")
    if per_line:
        vat_d = sum((quantize(n * (_dec(rate) if _dec(rate) <= 1 else _dec(rate) / 100),
                               currency, rounding) for n in nets), Decimal(0))
        net_d = sum((quantize(n, currency, rounding) for n in nets), Decimal(0))
    else:
        net_d = quantize(sum(nets, Decimal(0)), currency, rounding)
        rate_d = _dec(rate) if _dec(rate) <= 1 else _dec(rate) / Decimal(100)
        vat_d = quantize(net_d * rate_d, currency, rounding)
    return {"net": net_d, "vat": vat_d, "gross": quantize(net_d + vat_d, currency, rounding),
            "currency": str(currency).upper(), "per_line": bool(per_line),
            "vat_method": "per_line" if per_line else "aggregate",
            "rounding": (rounding or "half_even").lower(), "lines": len(nets)}


def parse(text, currency: str = "BAM") -> Decimal:
    """Read "1.234,56" or "1,234.56"; the currency decides how many decimals are kept."""
    raw = str(text).strip().replace(" ", "").replace("\u00a0", "")
    negative = raw.startswith("-") or (raw.startswith("(") and raw.endswith(")"))
    raw = raw.strip("()").lstrip("-+")
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        raw = raw.replace(",", ".")
    try:
        value = Decimal(raw)
    except Exception:
        raise MoneyError("%r is not an amount" % text) from None
    return quantize(-value if negative else value, currency)


def format(value, currency: str = "BAM") -> str:
    """Plain, unambiguous: the currency code and the amount with its minor units."""
    code = str(currency).upper()
    return "%s %s" % (code, quantize(value, code))
