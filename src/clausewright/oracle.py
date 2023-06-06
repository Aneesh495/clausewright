"""Independent checks for decisive arithmetic, eligibility and lineage outcomes."""
from datetime import date
from fractions import Fraction
from itertools import pairwise

from .model import DraftError, digest

TARGET = {
    "roommate": ("deposit", "housing", "deposit_cents", "landlord-deposit"),
    "service": ("payment", "service", "price_cents", "fixed-fee"),
    "nda": ("return-material", "nda", "return_days", None),
    "property-loan": ("loan-return", "property", "return_date", None),
    "property-purchase": ("sale-payment", "property", "price_cents", "purchase-price"),
}
NOMINAL = {
    "roommate": ("parties", "start", "premises", "occupancy", "utilities", "deposit", "repairs", "notice", "amendments"),
    "service": ("parties", "start", "scope", "payment", "amendments"),
    "nda": ("parties", "start", "use", "exceptions", "return-material", "amendments"),
    "property-loan": ("parties", "start", "loan-handover", "loan-return", "amendments"),
    "property-purchase": ("parties", "start", "sale-handover", "sale-payment", "amendments"),
}
EXPECTED = {
    "missing-effective": "missing", "missing-state": "missing", "bad-role": "party-roles",
    "unusual-context": "scope", "unknown-edit": "inactive-edit", "manual-edit": "edited-clause",
    "missing-term": "missing", "competing-fact": "fact-conflict", "date-conflict": "date-order",
    "before-pack": "pack-source", "source-unavailable": "pack-source",
}


def require(condition, detail):
    if not condition:
        raise DraftError("evidence-semantic", detail)


def date_spans_amounts(housing):
    """Partition at every roster change, then multiply a constant share by span length."""
    first, last = (date.fromisoformat(housing[key]) for key in ("utility_start", "utility_end"))
    dates = {first, last}
    intervals = [(date.fromisoformat(p["start"]), date.fromisoformat(p["end"]), p["party"],
                  p.get("weight", 1) if housing["allocation"] == "weighted-days" else 1)
                 for p in housing["periods"]]
    for start, end, _, _ in intervals:
        dates.update(point for point in (start, end) if first < point < last)
    owed = {}
    length = (last - first).days
    for start, end in pairwise(sorted(dates)):
        sharing = [(party, weight) for a, b, party, weight in intervals if a <= start and end <= b]
        span = Fraction(housing["utility_cents"] * (end - start).days, length * sum(w for _, w in sharing))
        for party, weight in sharing:
            owed[party] = owed.get(party, 0) + span * weight
    result = {party: value.numerator // value.denominator for party, value in owed.items()}
    leftover = housing["utility_cents"] - sum(result.values())
    rank = sorted(owed, key=lambda party: (result[party] - owed[party], party))
    for party in rank[:leftover]:
        result[party] += 1
    return result


def inspect(case, draft, variant):
    template = case["template"]
    target, section, field, amount_id = TARGET[template]
    clauses = draft["clauses"]
    index = {clause["id"]: clause for clause in clauses}
    issues = {issue["code"] for issue in draft["issues"]}
    known_sources = {entry["id"]: entry for entry in draft["sources"]}
    require(draft["status"] == "draft" and draft["readiness"] in {"unreviewed", "unavailable"},
            "Unreviewed output presented with the wrong status")
    require(draft["template"] == template and draft["document_id"] == case["document_id"]
            and draft["effective"] == case.get("effective") and draft["jurisdiction"] == case.get("jurisdiction"),
            "Draft identity, effective date or jurisdiction differs from the confirmed facts")
    require(all(ref["jurisdiction"] in {"US", case.get("jurisdiction")} for ref in known_sources.values()),
            "Source jurisdiction lies outside the selected hierarchy")
    seen = set()
    for clause in clauses:
        require(clause["id"] not in seen and set(clause["requires"]) <= seen, "Clause dependency or order broken")
        require(set(clause["sources"]) <= known_sources.keys(), "Unknown or invented reference")
        for path, confirmed in clause["facts"].items():
            value = case
            for key in path.split("."):
                value = value[key]
            require(confirmed == value or (path in {"parties", "housing.periods"}
                    and [_omit_defaults(v) for v in confirmed] == [_omit_defaults(v) for v in value]),
                    f"Unconfirmed lineage field {path}")
        require(clause["sha256"] == digest({key:value for key,value in clause.items() if key != "sha256"}),
                "Clause digest differs from its content")
        seen.add(clause["id"])
    if variant in EXPECTED:
        code = EXPECTED[variant]
        if template == "roommate" and variant == "date-conflict":
            code = "billing-range"
        require(code in issues, f"Expected issue {code} for {variant}")
    if variant in {"baseline", "alternate-consideration", "attachment", "large-amount", "description-origin"}:
        expected = NOMINAL[template] + (("attachments",) if variant == "attachment" else ())
        require(tuple(index) == expected and issues == {"legal-review"}, f"Nominal scenario {variant} lost a clause")
    if variant in {"missing-term", "competing-fact", "bad-role", "unusual-context"}:
        require(target not in index, f"Ineligible clause {target} was emitted")
    if variant == "description-origin":
        expected = case["fact_origins"]
        require(draft.get("fact_origins") == expected and index["start"].get("fact_origins") == expected,
                "Confirmed description lineage missing or substituted")
        require(all(not clause.get("fact_origins") for key, clause in index.items() if key != "start"),
                "A description excerpt was attributed to an unrelated clause")
    if variant == "changed-state" and template == "roommate":
        require("address-state" in issues and "premises" not in index, "Address partition did not block the premises")
    if variant == "source-unavailable":
        require("us-esign" not in known_sources, "An unavailable source survived resolution")
    if variant == "manual-edit":
        require(index[target]["edited"] and not index[target]["amounts"], "Manual terms retained generated amounts")
    if variant == "unknown-edit":
        require("invented" not in index, "Invented clause entered the output")
    if "parties" in index:
        for party in case["parties"]:
            require(f"{party['name']} ({party['role']})" in index["parties"]["text"], "Role was lost in party clause")
    if "utilities" in index:
        expect = date_spans_amounts(case["housing"])
        require(index["utilities"]["amounts"] == expect, "Utility allocations differ from interval partition")
        people = {p["id"]: p["name"] for p in case["parties"]}
        for party, cents in expect.items():
            require(f"{people[party]} ${cents // 100:,}.{cents % 100:02d}" in index["utilities"]["text"],
                    "Printed utility share differs from arithmetic")
    if target in index and not index[target]["edited"]:
        value = case[section][field]
        if amount_id and value != 0:
            require(index[target]["amounts"] == {amount_id: value}, "Payment was substituted")
            require(f"${value // 100:,}.{value % 100:02d}" in index[target]["text"], "Printed payment was substituted")
        elif amount_id:
            require(not index[target]["amounts"], "Zero deposit produced an obligation")
        else:
            require(str(value) in index[target]["text"], "Deadline differs from the confirmed term")


def _omit_defaults(value):
    return {key: item for key, item in value.items() if key != "weight" or item != 1}
