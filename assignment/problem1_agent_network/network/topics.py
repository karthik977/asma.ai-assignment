"""Turns free text into a small set of topics.

A fixed vocabulary is crude but it is cheap, predictable and easy to debug. In a
real deployment this is the piece I would swap for an embedding model or a small
LLM classifier; the router only needs `tag(text) -> set of topics`.
"""
import re

TOPICS = {
    "food-delivery": ["food", "delivery", "deliveries", "restaurant", "meal", "dining"],
    "ecommerce": ["shopping", "sale", "marketplace", "ecommerce", "e-commerce", "order", "orders"],
    "offers": ["off", "offer", "offers", "discount", "discounts", "cashback", "deal", "deals", "coupon"],
    "festive": ["diwali", "holi", "eid", "christmas", "navratri", "festival", "festive"],
    "payments": ["upi", "payment", "payments", "pay", "wallet", "checkout", "cashback"],
    "cards-banking": ["card", "cards", "bank", "banking", "emi", "credit", "debit"],
    "lending": ["loan", "loans", "emi", "finance", "financing", "interest rate"],
    "vehicles": ["bike", "bikes", "motorcycle", "scooter", "vehicle", "vehicles", "auto", "ev", "car"],
    "travel": ["flight", "flights", "hotel", "travel", "booking", "train"],
    "logistics": ["logistics", "shipping", "warehouse", "courier", "fleet"],
}

# A post in the key topic is usually also interesting to people who follow the values.
# This is what connects "5% off deliveries" to payment and card companies, even though
# the post never says "UPI" or "card".
RELATED = {
    "food-delivery": {"payments": 0.7, "cards-banking": 0.65},
    "ecommerce": {"payments": 0.7, "cards-banking": 0.65, "logistics": 0.5},
    "vehicles": {"lending": 0.8},
    "travel": {"payments": 0.6, "cards-banking": 0.65},
}

_PATTERNS = {
    topic: re.compile(r"(?<![\w-])(" + "|".join(map(re.escape, words)) + r")(?![\w-])", re.I)
    for topic, words in TOPICS.items()
}


def tag(text):
    return {topic for topic, pattern in _PATTERNS.items() if pattern.search(text)}


def expand(topics):
    """Return {topic: weight}. Direct topics weigh 1.0, related ones less."""
    weights = {t: 1.0 for t in topics}
    for t in topics:
        for other, w in RELATED.get(t, {}).items():
            weights[other] = max(weights.get(other, 0), w)
    return weights
