"""Money helpers. All amounts are stored as integer paisa (1 PKR = 100 paisa), REQ-LED-10."""
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


class MoneyError(ValueError):
    pass


def to_paisa(value: str | int | Decimal) -> int:
    """Convert a PKR amount such as "249.50" or 250 into paisa. Rejects more than 2 decimals."""
    s = str(value).replace(",", "").strip()
    if not re.fullmatch(r"-?\d{1,13}(\.\d{1,2})?", s):  # no exponents, NaN, Infinity or >1 trillion
        raise MoneyError("Amounts must be plain numbers with at most 2 decimal places")
    try:
        d = Decimal(s)
    except InvalidOperation as exc:
        raise MoneyError(f"Not a valid amount: {value!r}") from exc
    if d != d.quantize(Decimal("0.01")):
        raise MoneyError("Amounts can have at most 2 decimal places")
    return int((d * 100).to_integral_value(rounding=ROUND_HALF_UP))


def to_pkr(paisa: int) -> str:
    """Format paisa as a plain PKR string with 2 decimals, e.g. 24950 -> "249.50"."""
    sign = "-" if paisa < 0 else ""
    paisa = abs(paisa)
    return f"{sign}{paisa // 100}.{paisa % 100:02d}"
