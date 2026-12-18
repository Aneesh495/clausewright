"""Synthetic acceptance inputs with a known cutoff and denominators."""
from copy import deepcopy
from hashlib import sha256

from .cli import example
from .model import canonical, load_case


TEMPLATES = ("roommate", "service", "nda", "property-loan", "property-purchase")
STATES = ("CA", "NY", "TX")
VARIANTS = (
    "baseline", "alternate-consideration", "missing-effective", "missing-state",
    "bad-role", "changed-state", "unusual-context", "unknown-edit", "manual-edit",
    "missing-term", "competing-fact", "date-conflict", "before-pack",
    "source-unavailable", "attachment", "large-amount", "description-origin",
)


def roommate_swap():
    original = example().model_dump(mode="json")
    altered = deepcopy(original)
    altered["parties"].append({"id": "rene", "name": "Rene Park", "role": "occupant"})
    altered["housing"]["periods"][2]["end"] = "2026-12-16"
    altered["housing"]["periods"].append({"party": "rene", "start": "2026-12-16", "end": "2027-01-01", "weight": 1})
    altered["observations"] = [{"field": "housing.deposit_cents", "proposed": 150000,
                                "origin": "Conflicting synthetic ledger entry", "disposition": "open"}]
    resolved = deepcopy(altered)
    resolved["observations"][0].update(disposition="dismissed", reason="Matched the original receipt")
    return tuple(load_case(canonical(item)) for item in (original, altered, resolved))


def _sample(template, state):
    if template == "roommate":
        data = example().model_dump(mode="json", exclude_none=True)
        data["housing"]["address_state"] = state
        data["housing"]["city"] = {"CA": "Oakland", "NY": "Albany", "TX": "Austin"}[state]
        data["jurisdiction"] = state
        return data
    role_pair = {
        "service": ("provider", "client"), "nda": ("participant", "participant"),
        "property-loan": ("owner", "borrower"), "property-purchase": ("seller", "buyer"),
    }[template]
    data = {
        "schema_version": 2, "document_id": template + "-sample", "template": template,
        "jurisdiction": state, "effective": "2026-12-01",
        "context": {"service": "independent-business", "nda": "mutual-business"}.get(
            template, "private-personal-property"),
        "parties": [{"id": "ariel", "name": "Ariel Stone", "role": role_pair[0]},
                    {"id": "blair", "name": "Blair Fields", "role": role_pair[1]}],
    }
    if template == "service":
        data["service"] = {"scope": "Deliver one inventory spreadsheet", "completion": "2026-12-20",
                           "acceptance": "Compare totals with the supplied item list",
                           "price_cents": 125050, "payment_days": 14}
    elif template == "nda":
        data["nda"] = {"purpose": "evaluating a parts inventory pilot", "material": "marked inventory extracts",
                       "end": "2027-06-01", "return_days": 15}
    else:
        data["property"] = {"item": "one numbered workbench vise, sample V-31", "condition": "used with scuffed paint",
                            "handover_date": "2026-12-14", "handover_place": "the agreed pickup location"}
        if template == "property-loan":
            data["property"]["return_date"] = "2026-12-28"
        else:
            data["property"]["price_cents"] = 4225
    return data


def fixture(template, state, variant):
    data = _sample(template, state)
    section, field, clause = {
        "roommate": ("housing", "deposit_cents", "deposit"),
        "service": ("service", "price_cents", "payment"),
        "nda": ("nda", "return_days", "return-material"),
        "property-loan": ("property", "return_date", "loan-return"),
        "property-purchase": ("property", "price_cents", "sale-payment"),
    }[template]
    alternate = {
        "roommate": 0, "service": 1, "nda": 1, "property-loan": "2026-12-15", "property-purchase": 999,
    }[template]
    unavailable = []
    if variant == "alternate-consideration":
        data[section][field] = alternate
    elif variant == "missing-effective":
        del data["effective"]
    elif variant == "missing-state":
        del data["jurisdiction"]
    elif variant == "bad-role":
        data["parties"][0]["role"] = "client" if template == "roommate" else "occupant"
    elif variant == "changed-state":
        data["jurisdiction"] = STATES[(STATES.index(state) + 1) % len(STATES)]
    elif variant == "unusual-context":
        data["context"] = "regulated"
    elif variant == "unknown-edit":
        data["edits"] = {"invented": "Unverified citation ABC 123."}
    elif variant == "manual-edit":
        data["edits"] = {clause: "Parties will revisit this amount or deadline before signing."}
    elif variant == "missing-term":
        del data[section][field]
    elif variant == "competing-fact":
        data["observations"] = [{"field": section + "." + field, "proposed": alternate,
                                 "origin": "Independent synthetic input"}]
    elif variant == "date-conflict":
        bad_date = "2026-11-30"
        if template == "roommate":
            data[section]["utility_end"] = bad_date
        elif template == "service":
            data[section]["completion"] = bad_date
        elif template == "nda":
            data[section]["end"] = bad_date
        else:
            data[section]["handover_date"] = bad_date
    elif variant == "before-pack":
        data["effective"] = "2026-11-30"
    elif variant == "source-unavailable":
        unavailable.append("us-esign")
    elif variant == "attachment":
        data["attachments"] = [{"title": "Synthetic item checklist", "sha256": "7" * 64}]
    elif variant == "description-origin":
        text = "Start on 2026-12-01."
        data["fact_origins"] = {
            "effective": {"value": "2026-12-01", "confidence": 0.6, "start": 9, "end": 19,
                          "quote": "2026-12-01", "description_sha256": sha256(text.encode()).hexdigest()}
        }
    elif variant == "large-amount":
        data[section][field] = {"nda": 365, "property-loan": "2027-01-01"}.get(template, 99_999_999)
    return data, unavailable
