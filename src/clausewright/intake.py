"""Bounded text extraction. Proposals are separate from confirmed case facts."""
from dataclasses import asdict, dataclass
from hashlib import sha256
from datetime import date
import re

from .model import DraftError


# Do not infer an amount from a prefix of an ambiguous numeric token.
MONEY_TOKEN = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{2})?(?!\w|,\d|\.\d|[ \t]*(?:[-\u2013\u2014]|\bto\b)[ \t]*\$?[ \t]*\d)"


@dataclass(frozen=True)
class Proposal:
    field: str
    value: str | int
    confidence: float
    start: int
    end: int
    quote: str
    description_sha256: str


def propose(text: str) -> list[dict]:
    if len(text) > 4000:
        raise DraftError("intake-limit", "Use at most 4,000 characters for the description")
    # Confidence is a deterministic heuristic, with no statistical calibration.
    patterns = (
        ("template", r"\b(?:roommates?|co-occupants?)\b", 0.9, lambda _: "roommate"),
        ("template", r"\b(?:services|freelance)\b", 0.76, lambda _: "service"),
        ("template", r"\b(?:nda|mutual confidentiality)\b", 0.9, lambda _: "nda"),
        ("template", r"\b(?:loan(?:ing)? (?:an? |the )?(?:item|tool|equipment))\b", 0.8, lambda _: "property-loan"),
        ("template", r"\b(?:buy|purchase|sell)\b", 0.72, lambda _: "property-purchase"),
        ("jurisdiction", r"\b(?:California|New York|Texas)\b", 0.84,
         lambda span: {"california": "CA", "new york": "NY", "texas": "TX"}[span.lower()]),
        ("effective", r"\b\d{4}-\d\d-\d\d\b", 0.6, lambda span: date.fromisoformat(span).isoformat()),
        ("housing.deposit_cents", r"\bdeposit[ \t]+(?:of[ \t]+)?\$" + MONEY_TOKEN, 0.77,
         lambda span: parse_cents(span.split("$")[1])),
        ("housing.utility_cents", r"\butilit(?:ies|y bill)[ \t]+(?:of[ \t]+)?\$" + MONEY_TOKEN,
         0.77, lambda span: parse_cents(span.split("$")[1])),
    )
    output = []
    description_sha256 = sha256(text.encode()).hexdigest()
    for field, pattern, score, convert in patterns:
        for match in re.finditer(pattern, text, re.I):
            quote = match.group()
            if len(quote) > 160:
                continue
            try:
                value = convert(quote)
            except ValueError:
                continue
            output.append(Proposal(field, value, score, match.start(), match.end(), quote, description_sha256))
    return [asdict(item) for item in sorted(output, key=lambda p: (p.start, p.field))[:24]]


def parse_cents(number: str) -> int:
    if not re.fullmatch(r"(?:\d{1,9}|\d{1,3}(?:,\d{3}){1,2})(?:\.\d{2})?", number):
        raise ValueError("Use observable dollars and cents")
    whole, _, fraction = number.replace(",", "").partition(".")
    cents = int(whole) * 100 + int(fraction or "0")
    if cents > 100_000_000:
        raise ValueError("Amount exceeds input bounds")
    return cents
