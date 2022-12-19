"""Template clause graph and neutral draft language."""
from collections.abc import Callable
from dataclasses import dataclass

from .calendar import allocate, money
from .model import Case


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    facts: tuple[str, ...]
    requires: tuple[str, ...]
    sources: tuple[str, ...]
    explanation: str
    alternatives: tuple[str, ...]
    build: Callable[[Case], tuple[str, dict[str, int]]]


def names(case):
    return {party.id: party.name for party in case.parties}


def in_role(case, role):
    return next(party.name for party in case.parties if party.role == role)


def plain(text):
    return text, {}


def occupancy(case):
    people = names(case)
    ranges = sorted(case.housing.periods, key=lambda p: (p.start, p.party, p.end))
    periods = "; ".join(f"{people[p.party]} from {p.start} through the day before {p.end}" for p in ranges)
    return plain(f"For shared expenses, the occupancy periods are {periods}.")


def utilities(case):
    housing = case.housing
    people = names(case)
    weighted = housing.allocation == "weighted-days"
    amounts = allocate(housing.periods, housing.utility_start, housing.utility_end,
                       housing.utility_cents, weighted=weighted)
    shares = "; ".join(f"{people[party]} {money(amount)}" for party, amount in amounts.items())
    payer = people[housing.payer]
    reimbursements = "; ".join(f"{people[party]} pays {payer} {money(amount)}"
                               for party, amount in amounts.items() if party != housing.payer and amount) or "none"
    return (f"For the {money(housing.utility_cents)} statement covering {housing.utility_start} "
            f"through the day before {housing.utility_end}, divide the bill into equal daily amounts. "
            f"Split each day's amount among the occupants present "
            f"{'in proportion to their recorded weights' if weighted else 'equally'}. "
            f"Shares after rounding: {shares}. Reimbursements: {reimbursements}. "
            f"Payment is due within {housing.payment_days} calendar days of receiving the statement.",
            amounts)


def deposit(case):
    housing = case.housing
    if housing.deposit_cents == 0:
        return plain("The occupants record no landlord deposit for this arrangement.")
    keeper = names(case)[housing.deposit_holder]
    return (f"The occupants record a {money(housing.deposit_cents)} deposit paid to the landlord. "
            f"{keeper} will share the receipt and available contribution records by {housing.deposit_due}. "
            "Any difference about reimbursement or a return of funds will be addressed separately in writing.",
            {"landlord-deposit": housing.deposit_cents})


HOUSING = (
    Rule("premises", "Premises and lease", ("housing.address", "housing.city", "housing.address_state",
                                          "housing.lease_checked"), ("start",), ("housing",),
         "Defines the shared premises and records the lease check.", (),
         lambda c: plain(f"The arrangement concerns {c.housing.address}, {c.housing.city}, "
                         f"{c.housing.address_state}. The occupants confirm that they checked "
                         "the relevant lease and permissions. This agreement allocates costs among the occupants. "
                         "Use a separate permission or lease document for changes that require one.")),
    Rule("occupancy", "Occupancy periods", ("parties", "housing.periods"), ("parties", "premises"), (),
         "Uses exclusive end dates so a swap day belongs to the incoming occupant.", (), occupancy),
    Rule("utilities", "Utility statement and reimbursement",
         ("parties", "housing.periods", "housing.utility_start", "housing.utility_end",
          "housing.utility_cents", "housing.payer", "housing.payment_days", "housing.allocation"),
         ("occupancy",), (), "Allocates one actual statement by occupancy day and conserves the total to the cent.",
         ("Equal shares for each occupied day", "Shares weighted per occupant per day"), utilities),
    Rule("deposit", "Landlord deposit record",
         ("parties", "housing.deposit_cents", "housing.deposit_holder", "housing.deposit_due"),
         ("parties", "premises"), ("state",),
         "Records a payment made to the landlord and who shares the documentation.",
         ("Track the landlord's receipt", "Record zero if there is no landlord deposit"), deposit),
    Rule("repairs", "Repair coordination", ("housing.repair_contact",), ("premises",), ("housing",),
         "Gives occupants a contact for coordinating reports about the shared premises.", (),
         lambda c: plain(f"Send repair concerns to {c.housing.repair_contact}, who will gather details, "
                         "share updates and follow the lease's procedure for reporting the concern.")),
    Rule("notice", "Internal notices", ("housing.notice_channel",), ("premises",), ("housing",),
         "Locates shared records and routine messages between occupants.", (),
         lambda c: plain(f"Send routine occupant notices through {c.housing.notice_channel}. "
                         "Use any separately required notice procedure when a notice affects the tenancy.")),
)

SERVICE = (
    Rule("scope", "Deliverables and acceptance", ("parties", "service.scope", "service.completion",
                                                 "service.acceptance"), ("parties", "start"), ("state",),
         "Identifies the service, deadline and acceptance check that triggers payment.", (),
         lambda c: plain(f"{in_role(c, 'provider')} will deliver the following to {in_role(c, 'client')} "
                         f"by {c.service.completion}: {c.service.scope} "
                         f"Acceptance procedure: {c.service.acceptance}")),
    Rule("payment", "Fixed fee and payment", ("parties", "service.price_cents", "service.payment_days"),
         ("scope",), (), "Ties the payment clock to both acceptance and receipt of an invoice.", (),
         lambda c: (f"{in_role(c, 'client')} will pay {in_role(c, 'provider')} "
                    f"{money(c.service.price_cents)} within {c.service.payment_days} calendar days "
                    "after acceptance and receipt of an invoice.", {"fixed-fee": c.service.price_cents})),
)

NDA = (
    Rule("use", "Mutual confidentiality", ("parties", "nda.purpose", "nda.material", "nda.end"),
         ("parties", "start"), ("state",),
         "Gives both parties the same duties for a defined purpose and period.", (),
         lambda c: plain(f"Through {c.nda.end}, each party will use identified confidential material "
                         f"only for {c.nda.purpose}. The covered material is {c.nda.material}. "
                         "Each receiving party will limit access to people who need it for that purpose "
                         "and who are subject to confidentiality duties.")),
    Rule("exceptions", "Exceptions and protected disclosures", (), ("use",), ("federal",),
         "Preserves listed exceptions and lawful reporting and disclosure rights.", (),
         lambda _: plain("These duties exclude material the recipient can show was public without its breach, "
                         "already lawfully known, independently developed, or lawfully received without a duty. "
                         "The agreement preserves disclosures required or protected by law, including protected "
                         "reports to authorities.")),
    Rule("return-material", "Return and deletion", ("nda.return_days",), ("use",), (),
         "Sets a period for handling materials on request, subject to required retention.", (),
         lambda c: plain(f"Within {c.nda.return_days} calendar days after a request, each recipient will "
                         "return or delete covered material under its control, subject to legally required "
                         "retention. Continued confidentiality applies to retained copies during the agreed term.")),
)

ITEM_FACTS = ("parties", "property.item", "property.condition", "property.handover_date", "property.handover_place")


def handover(case):
    from_role, to_role = ("owner", "borrower") if case.template == "property-loan" else ("seller", "buyer")
    item = case.property
    return plain(f"{in_role(case, from_role)} will hand over {item.item} to {in_role(case, to_role)} "
                 f"at {item.handover_place} on {item.handover_date}. Recorded condition: {item.condition}.")


LOAN = (
    Rule("loan-handover", "Borrowed item and handover", ITEM_FACTS, ("parties", "start"), ("state",),
         "Identifies the movable item and records its initial condition.", (), handover),
    Rule("loan-return", "Return of borrowed item", ("parties", "property.return_date", "property.handover_place"),
         ("loan-handover",), (), "Records the date and place for return to the owner.", (),
         lambda c: plain(f"{in_role(c, 'borrower')} will return the item to {in_role(c, 'owner')} "
                         f"at {c.property.handover_place} by {c.property.return_date}. "
                         "The parties will record its condition together on return.")),
)

PURCHASE = (
    Rule("sale-handover", "Item and delivery", ITEM_FACTS, ("parties", "start"), ("state",),
         "Records the item, observed condition and place and time of handover.", (), handover),
    Rule("sale-payment", "Purchase price", ("parties", "property.price_cents"), ("sale-handover",), ("state",),
         "Records the agreed price and ties exchange of payment to handover.", (),
         lambda c: (f"{in_role(c, 'buyer')} will pay {in_role(c, 'seller')} "
                    f"{money(c.property.price_cents)} at handover. The parties will exchange a dated receipt.",
                    {"purchase-price": c.property.price_cents})),
)

TEMPLATES = {
    "roommate": ("Roommate cost-sharing agreement", HOUSING),
    "service": ("Services scope and payment agreement", SERVICE),
    "nda": ("Mutual confidentiality agreement", NDA),
    "property-loan": ("Personal property loan agreement", LOAN),
    "property-purchase": ("Personal property purchase agreement", PURCHASE),
}
