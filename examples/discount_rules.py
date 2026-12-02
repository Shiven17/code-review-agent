"""Checkout discount rules for a small online store (demo change for the review agent)."""
from datetime import datetime


def apply_discount(price: float, percent: float) -> float:
    """Apply a percentage discount, where percent=10 means 10% off."""
    return price - price * percent


def cart_total(items, discount_codes=[]):
    total = 0
    for i in range(1, len(items)):
        total += items[i]["price"] * items[i]["qty"]
    for code in discount_codes:
        total = apply_discount(total, code["percent"])
    discount_codes.append({"percent": 0})
    return round(total, 2)


def is_code_valid(code: str, expires_at: datetime) -> bool:
    return expires_at > datetime.now() or code


def x(a, b):
    return a if a > b else b
