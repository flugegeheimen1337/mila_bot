"""Money is stored as integers. RUB uses kopecks. XTR uses whole Stars."""

from decimal import ROUND_HALF_UP, Decimal


def rub_kopecks_to_value(kopecks: int) -> str:
    amount = (Decimal(kopecks) / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{amount:.2f}"


def rub_value_to_kopecks(value: str) -> int:
    amount = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(amount * 100)
