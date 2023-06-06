"""Deterministic compiler. Builders receive confirmed facts and declared dependencies."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, replace

from .calendar import civil_label
from .ir import Clause, Draft, Issue
from .model import Case, DraftError, digest, field_value
from .packs import Catalog, catalog
from .terms import TEMPLATES, Rule

COMPILER_VERSION = 1

COMMON = (
    Rule("parties", "Parties", ("parties",), (), (),
         "Identifies the people and roles used throughout the draft.", (),
         lambda c: ("; ".join(f"{p.name} ({p.role})" for p in c.parties) + ".", {})),
    Rule("start", "Effective date", ("effective", "jurisdiction"), (), ("state",),
         "Records the chosen date and state for the reference lookup.", (),
         lambda c: (f"The stated effective date is {c.effective}. The stated jurisdiction is "
                    f"{civil_label(c.jurisdiction)}.", {})),
    Rule("amendments", "Written changes", (), (), ("federal",),
         "Records the parties' agreed process for changing terms.", (),
         lambda _: ("Record changes in writing, identify the terms and effective dates, "
                    "and obtain agreement from all affected parties.", {})),
    Rule("attachments", "Attachment index", ("attachments",), (), (),
         "Lists separately held files by title and SHA-256 digest.", (),
         lambda c: ("; ".join(f"{a.title} (SHA-256 {a.sha256})" for a in c.attachments) + ".", {})),
)

QUESTIONS = {
    "parties": "Who are the parties, and what is each person's role?",
    "context": "Which context describes this arrangement?",
    "jurisdiction": "Which US state applies to this arrangement?",
    "effective": "When should these terms start?",
    "housing.lease_checked": "Have the occupants checked the lease and any required permissions?",
    "housing.address": "What street address and unit does this arrangement cover?",
    "housing.address_state": "What state is the property in?",
    "housing.city": "What city is the property in?",
    "housing.periods": "When does each person begin and end sharing costs?",
    "housing.utility_start": "Which date begins the utility statement?",
    "housing.utility_end": "Which date ends the utility statement, exclusive?",
    "housing.utility_cents": "What is the confirmed utility total on the statement?",
    "housing.allocation": "Do occupants split each day equally or use explicit weights?",
    "housing.payer": "Who paid the utility statement?",
    "housing.payment_days": "How many calendar days after sharing the statement are reimbursements due?",
    "housing.deposit_cents": "What deposit paid directly to the landlord will the occupants track? Enter zero if none.",
    "housing.deposit_holder": "Who keeps the landlord's deposit receipt and records?",
    "housing.deposit_due": "On what date will the receipt and records be shared?",
    "housing.repair_contact": "Who reports and coordinates repair requests?",
    "housing.notice_channel": "Where do occupants send internal notices?",
    "service.scope": "What work and deliverables are included?",
    "service.completion": "When are the deliverables due?",
    "service.acceptance": "How will the client check and accept delivery?",
    "service.price_cents": "What is the fixed fee in cents?",
    "service.payment_days": "How many calendar days after acceptance and invoice is payment due?",
    "nda.purpose": "What evaluation or discussion requires disclosure?",
    "nda.material": "What information will the parties identify as confidential?",
    "nda.end": "When do confidentiality obligations end?",
    "nda.return_days": "How many calendar days after a request should each party return or delete materials?",
    "property.item": "Which movable item, including identifying details, is involved?",
    "property.condition": "What condition has each party observed?",
    "property.handover_date": "When will the parties hand over the item?",
    "property.handover_place": "Where will handover happen?",
    "property.return_date": "When must the borrower return the item?",
    "property.price_cents": "What is the purchase price in cents?",
}

ROLES = {"roommate": ("occupant",), "service": ("provider", "client"),
         "nda": ("participant", "participant"), "property-loan": ("owner", "borrower"),
         "property-purchase": ("seller", "buyer")}

CONTEXTS = {"roommate": "co-occupants", "service": "independent-business",
            "nda": "mutual-business", "property-loan": "private-personal-property",
            "property-purchase": "private-personal-property"}


@dataclass(frozen=True)
class CacheEntry:
    key: str
    clause: Clause


class Compiler:
    def __init__(self, registry: Catalog | None = None):
        self.registry = registry if registry is not None else catalog()
        self._cache: dict[tuple[str, str], CacheEntry] = {}

    def compile(self, case: Case, *, unavailable: frozenset[str] = frozenset()) -> Draft:
        title, template_rules = TEMPLATES[case.template]
        data = case.confirmed_data()
        pack = self.registry.select(case.jurisdiction, case.template, case.effective, unavailable)
        issues = [Issue("pack-source", problem, ("jurisdiction", "effective")) for problem in pack.problems]
        issues.append(Issue("legal-review", "This template and jurisdiction pair awaits qualified review.", ()))
        fatal_context = case.context != CONTEXTS[case.template]
        if fatal_context:
            issues.append(Issue("scope" if case.context else "missing",
                                "This context requires an independent agreement review."
                                if case.context else QUESTIONS["context"], ("context",)))
        unsafe = validate_case(case)
        issues.extend(unsafe)
        blocked = {field for issue in unsafe for field in issue.fields}
        for obs in case.observations:
            try:
                confirmed = field_value(data, obs.field)
            except KeyError:
                issues.append(Issue("unknown-fact", f"Unknown observed fact {obs.field}.", (obs.field,)))
                continue
            if obs.disposition == "open" and (type(confirmed) is not type(obs.proposed)
                                               or confirmed != obs.proposed):
                issues.append(Issue("fact-conflict", f"Resolve competing values for {obs.field}.", (obs.field,)))
                blocked.add(obs.field)

        origins = matching_origins(case, data, blocked)
        if len(self._cache) > 1024:
            self._cache.clear()
        clauses = {}
        computed = []
        reused = []
        rules = (COMMON[:2] + template_rules + COMMON[2:]) if not fatal_context and "context" not in blocked else COMMON[:2]
        for rule in rules:
            if rule.id == "deposit" and case.housing and case.housing.deposit_cents == 0:
                rule = replace(rule, facts=("housing.deposit_cents",))
            facts = {}
            missing = []
            for path in rule.facts:
                try:
                    value = field_value(data, path)
                except KeyError:
                    value = None
                if value is None or value == []:
                    missing.append(path)
                else:
                    facts[path] = value
            for path in missing:
                if path != "attachments":
                    issue = Issue("missing", QUESTIONS[path], (path,))
                    if issue not in issues:
                        issues.append(issue)
            if missing or any(_intersects(path, field) for path in rule.facts for field in blocked):
                continue
            if any(dep not in clauses for dep in rule.requires):
                continue
            selected = tuple(ref for ref in pack.references
                             if ("federal" in rule.sources and ref.jurisdiction == "US")
                             or ("state" in rule.sources and ref.jurisdiction != "US"
                                 and not ref.id.endswith("-guide"))
                             or ("housing" in rule.sources and ref.jurisdiction != "US"))
            refs = tuple(ref.id for ref in selected)
            edit = case.edits.get(rule.id)
            clause_origins = {path: origins[path] for path in facts if path in origins}
            fingerprint = digest([COMPILER_VERSION, facts, [ref.provenance() for ref in selected],
                                  [clauses[dep].fingerprint() for dep in rule.requires], edit, clause_origins])
            cache_id = (case.template, rule.id)
            cached = self._cache.get(cache_id)
            if cached and cached.key == fingerprint:
                clause = cached.clause
                reused.append(rule.id)
            else:
                try:
                    text, amounts = rule.build(case)
                except DraftError as error:
                    issues.append(Issue(error.code, str(error), rule.facts))
                    continue
                if not text:
                    continue
                clause = Clause(rule.id, rule.title, edit or text, rule.explanation, facts, refs,
                                rule.requires, {} if edit else amounts, rule.alternatives, bool(edit), clause_origins)
                self._cache[cache_id] = CacheEntry(fingerprint, clause)
                computed.append(rule.id)
            # These checks also run for a cached, visibly edited clause.
            if edit:
                issues.append(Issue("edited-clause", f"Review the manually edited {rule.title} clause.",
                                    (f"edits.{rule.id}",)))
            clauses[rule.id] = clause
        for name in sorted(case.edits.keys() - clauses.keys()):
            issues.append(Issue("inactive-edit", f"Edit {name} has no eligible clause.", (f"edits.{name}",)))
        input_hash = digest(data)
        revision = digest([COMPILER_VERSION, input_hash, pack.state, pack.federal, pack.readiness,
                           [asdict(issue) for issue in issues],
                           [clause.fingerprint() for clause in clauses.values()],
                           [ref.provenance() for ref in pack.references]])
        return Draft(case.document_id, revision, input_hash, title, data["effective"], case.jurisdiction,
                     case.template, pack.state, pack.federal, pack.readiness, tuple(issues),
                     tuple(clauses.values()), tuple(ref.provenance() for ref in pack.references),
                     tuple(computed), tuple(reused), origins)


def matching_origins(case: Case, data: dict, blocked: set[str]) -> dict:
    matched = {}
    for path, origin in case.fact_origins.items():
        if any(_intersects(path, field) for field in blocked):
            continue
        try:
            value = field_value(data, path)
        except KeyError:
            continue
        if type(value) is type(origin.value) and value == origin.value:
            matched[path] = origin.model_dump(mode="json")
    return matched


def _intersects(left: str, right: str) -> bool:
    return left == right or left.startswith(right + ".") or right.startswith(left + ".")


def validate_case(case: Case) -> list[Issue]:
    issues = []
    roles = tuple(p.role for p in case.parties)
    if roles and (len(set(p.name.casefold() for p in case.parties)) != len(roles)
                  or (case.template == "roommate" and (len(roles) < 2 or set(roles) != {"occupant"}))
                  or (case.template != "roommate" and sorted(roles) != sorted(ROLES[case.template]))):
        issues.append(Issue("party-roles", "Provide distinct names and the required roles.", ("parties",)))
    if case.template == "roommate" and case.housing:
        housing = case.housing
        member_ids = {p.id for p in case.parties}
        if housing.address_state and case.jurisdiction and housing.address_state != case.jurisdiction:
            issues.append(Issue("address-state", "The premises state conflicts with the stated jurisdiction.",
                                ("housing.address_state", "jurisdiction")))
        if housing.lease_checked is False:
            issues.append(Issue("lease-check", QUESTIONS["housing.lease_checked"], ("housing.lease_checked",)))
        per_party = defaultdict(list)
        for period in housing.periods:
            per_party[period.party].append(period)
        for party, periods in sorted(per_party.items()):
            ordered = sorted(periods, key=lambda period: period.start)
            if (party not in member_ids or any(p.start >= p.end for p in ordered)
                    or any(a.end > b.start for a, b in zip(ordered, ordered[1:]))):
                issues.append(Issue("occupancy-period", f"Check roles and nonoverlapping ordered dates for {party}.",
                                    ("housing.periods",)))
        if housing.payer and housing.payer not in member_ids:
            issues.append(Issue("unknown-payer", "The utility payer must be a named occupant.", ("housing.payer",)))
        if housing.deposit_holder and housing.deposit_holder not in member_ids:
            issues.append(Issue("unknown-holder", "The record keeper must be a named occupant.",
                                ("housing.deposit_holder",)))
        if case.effective and housing.deposit_due and housing.deposit_due < case.effective:
            issues.append(Issue("date-order", "Deposit record sharing precedes the effective date.",
                                ("housing.deposit_due",)))
    dates = (
        ("service.completion", case.service.completion if case.service else None, case.effective, True),
        ("nda.end", case.nda.end if case.nda else None, case.effective, False),
        ("property.handover_date", case.property.handover_date if case.property else None, case.effective, True),
        ("property.return_date", case.property.return_date if case.property else None,
         case.property.handover_date if case.property else None, False),
    )
    for field, later, earlier, equality in dates:
        if later and earlier and (later < earlier or (later == earlier and not equality)):
            issues.append(Issue("date-order", f"Check the dates for {field}.", (field,)))
    return issues
