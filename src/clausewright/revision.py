"""Immutable revision and externally captured acknowledgment records."""
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .ir import redline_exports
from .model import Case, Digest, DraftError, Key, Label, Record, canonical, digest, load_case


class Receipt(Record):
    party: Key
    draft_revision: Digest
    amendment_sha256: Digest | None = None
    consent: Literal["recorded"]
    method: Literal["external", "synthetic"]
    reference: Label
    recorded_at: datetime

    @model_validator(mode="after")
    def timezone_required(self):
        if self.recorded_at.utcoffset() is None:
            raise ValueError("Receipt timestamp requires a UTC offset")
        return self


class Amendment(Record):
    prior_revision: Digest
    effective: date
    changed_terms: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Snapshot(Record):
    schema_version: Literal[1] = 1
    id: Digest
    parent: Digest | None
    case: dict
    draft: dict
    amendment: Amendment | None
    receipts: tuple[Receipt, ...] = Field(max_length=24)

    @model_validator(mode="after")
    def integrity(self):
        value = self.model_dump(mode="json", exclude={"id"})
        if digest(value) != self.id:
            raise ValueError("Snapshot identity does not match its content")
        return self


def snapshot(case: Case, draft: dict, parent: Snapshot | None = None,
             amendment: Amendment | None = None, receipts: tuple[Receipt, ...] = (),
             *, base: Snapshot | None = None) -> Snapshot:
    if any(receipt.amendment_sha256 != (digest(amendment) if amendment else None) for receipt in receipts):
        raise DraftError("receipt-amendment", "Receipts must bind the exact amendment, including its effective date")
    if any(receipt.draft_revision != draft["revision_id"] for receipt in receipts):
        raise DraftError("receipt-revision", "Receipts must identify the exact draft revision")
    if len({r.party for r in receipts}) != len(receipts):
        raise DraftError("receipt-party", "Provide at most one receipt per affected party")
    parties = {party.id for party in case.parties}
    if parent:
        old = load_case(canonical(parent.case))
        if case.document_id != old.document_id:
            raise DraftError("document-identity", "A new document ID requires a separate history")
        if parent.amendment and not parent.receipts and (not base or amendment != parent.amendment):
            raise DraftError("amendment-required", "A pending amendment retains its base and effective date")
        if amendment:
            prior = base if base else parent
            prior_case = load_case(canonical(prior.case))
            validate_transition(prior_case, case, prior, amendment)
            parties.update(party.id for party in prior_case.parties)
        elif parent.receipts:
            if parent.draft["revision_id"] != draft["revision_id"]:
                raise DraftError("amendment-required", "An acknowledged revision needs an effective amendment")
            if receipts and tuple(sorted(receipts, key=lambda receipt: receipt.party)) != parent.receipts:
                raise DraftError("receipt-immutable", "An acknowledged snapshot already has a fixed receipt set")
            return parent
    elif amendment:
        raise DraftError("prior-revision", "An amendment needs an existing prior revision")
    receipt_parties = {r.party for r in receipts}
    if receipt_parties and (receipt_parties != parties or len({r.method for r in receipts}) != 1):
        raise DraftError("receipt-party", "Record a consistent acknowledgment from every affected party")
    if receipts:
        require_acknowledgment_ready(draft)
    body = {
        "schema_version": 1, "parent": parent.id if parent else None,
        "case": case.confirmed_data(), "draft": draft,
        "amendment": amendment.model_dump(mode="json") if amendment else None,
        "receipts": [receipt.model_dump(mode="json") for receipt in sorted(receipts, key=lambda r: r.party)],
    }
    return Snapshot.model_validate_json(canonical({"id": digest(body), **body}))


def validate_transition(old: Case, new: Case, parent: Snapshot, amendment: Amendment) -> None:
    if not parent.receipts or amendment.prior_revision != parent.id:
        raise DraftError("prior-revision", "Amendment must cite the immediately prior acknowledged snapshot")
    if new.template != old.template or new.jurisdiction != old.jurisdiction or new.effective != old.effective:
        raise DraftError("amendment-scope", "A template, jurisdiction or original effective date change needs separate review")
    lower = parent.amendment.effective if parent.amendment else old.effective
    if lower and amendment.effective <= lower:
        raise DraftError("amendment-date", "Amendment must take effect after the prior version took effect")
    if old.housing and new.housing:
        def pre_effective(case):
            return sorted((p.party, p.start, min(p.end, amendment.effective),
                           p.weight if case.housing.allocation == "weighted-days" else 1)
                          for p in case.housing.periods if p.start < amendment.effective)
        if pre_effective(old) != pre_effective(new):
            raise DraftError("amendment-history", "Amendment changes earlier occupancy dates or weights")


def require_acknowledgment_ready(draft: dict) -> None:
    if any(issue["code"] != "legal-review" for issue in draft["issues"]):
        raise DraftError("unresolved-draft", "Resolve draft issues before recording acknowledgments")


def acknowledgment_packet(case: Case, draft: dict, parent: Snapshot | None,
                          amendment: Amendment | None, *, base: Snapshot | None) -> dict:
    require_acknowledgment_ready(draft)
    pending = snapshot(case, draft, parent, amendment, base=base)
    if pending.receipts:
        raise DraftError("receipt-immutable", "This revision already has a fixed acknowledgment record")
    parties = {}
    change_report = None
    if amendment:
        prior = base if base else parent
        parties.update({p["id"]: p["name"] for p in prior.case["parties"]})
        change_report = redline_exports(prior.draft, draft)
    parties.update({party.id: party.name for party in case.parties})
    amendment_digest = digest(amendment) if amendment else None
    return {
        "schema_version": 1,
        "status": "draft",
        "expected_head": parent.id if parent else None,
        "draft": draft,
        "amendment": amendment.model_dump(mode="json") if amendment else None,
        "redline": change_report,
        "affected_parties": [{"id": key, "name": name} for key, name in sorted(parties.items())],
        "receipts": [
            {"party": key, "draft_revision": draft["revision_id"], "amendment_sha256": amendment_digest,
             "consent": "recorded", "method": "external", "reference": "", "recorded_at": None}
            for key in sorted(parties)
        ],
    }
