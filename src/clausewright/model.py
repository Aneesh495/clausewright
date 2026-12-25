"""Bounded, versioned input types and canonical serialization."""
from __future__ import annotations

from datetime import date
from hashlib import sha256
import json
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,47}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160,
                                          pattern=r"^[^\x00-\x1f\x7f\x85\u2028\u2029]*$")]
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=900,
                                         pattern=r"^[^\x00-\x1f\x7f\x85\u2028\u2029]*$")]
Money = Annotated[int, Field(ge=0, le=100_000_000)]
Days = Annotated[int, Field(ge=1, le=365)]
Template = Literal["roommate", "service", "nda", "property-loan", "property-purchase"]
Context = Literal["co-occupants", "lease-change", "sublease", "independent-business", "employment",
                  "mutual-business", "private-personal-property", "real-estate", "regulated"]
Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
FactPath = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.-]{0,95}$")]


class FactOrigin(Record):
    value: Label | Money
    confidence: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
    start: Annotated[int, Field(ge=0, lt=4000)]
    end: Annotated[int, Field(ge=1, le=4000)]
    quote: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    description_sha256: Digest

    @model_validator(mode="after")
    def span_length(self):
        if self.end - self.start != len(self.quote):
            raise ValueError("Quote must span exactly end minus start code points")
        return self


def canonical(value: object) -> bytes:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def digest(value: object) -> str:
    return sha256(canonical(value)).hexdigest()


class Party(Record):
    id: Key
    name: Label
    role: Literal["occupant", "provider", "client", "participant", "owner", "borrower", "seller", "buyer"]


class Occupancy(Record):
    party: Key
    start: date
    end: date
    weight: Annotated[int, Field(ge=1, le=1000)] = 1


class Housing(Record):
    address: Label | None = None
    city: Label | None = None
    address_state: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None = None
    lease_checked: bool | None = None
    periods: tuple[Occupancy, ...] = Field(default=(), max_length=48)
    utility_start: date | None = None
    utility_end: date | None = None
    utility_cents: Money | None = None
    payer: Key | None = None
    payment_days: Days | None = None
    allocation: Literal["equal-days", "weighted-days"] | None = None
    deposit_cents: Money | None = None
    deposit_holder: Key | None = None
    deposit_due: date | None = None
    repair_contact: Label | None = None
    notice_channel: Label | None = None


class Services(Record):
    scope: Term | None = None
    completion: date | None = None
    acceptance: Term | None = None
    price_cents: Money | None = None
    payment_days: Days | None = None


class Confidentiality(Record):
    purpose: Term | None = None
    material: Term | None = None
    end: date | None = None
    return_days: Days | None = None


class Property(Record):
    item: Term | None = None
    condition: Term | None = None
    handover_date: date | None = None
    handover_place: Label | None = None
    return_date: date | None = None
    price_cents: Money | None = None


class Observation(Record):
    field: FactPath
    proposed: str | int | bool
    origin: Label
    disposition: Literal["open", "dismissed"] = "open"
    reason: Label | None = None

    @model_validator(mode="after")
    def resolution(self):
        if isinstance(self.proposed, str) and len(self.proposed) > 160:
            raise ValueError("Observation value exceeds 160 characters")
        if self.disposition == "dismissed" and not self.reason:
            raise ValueError("A dismissed observation requires a reason")
        return self


class Attachment(Record):
    title: Label
    sha256: Digest


class Case(Record):
    schema_version: Literal[2]
    document_id: Key
    template: Template
    jurisdiction: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None = None
    effective: date | None = None
    context: Context | None = None
    parties: tuple[Party, ...] = Field(default=(), max_length=12)
    housing: Housing | None = None
    service: Services | None = None
    nda: Confidentiality | None = None
    property: Property | None = None
    observations: tuple[Observation, ...] = Field(default=(), max_length=48)
    attachments: tuple[Attachment, ...] = Field(default=(), max_length=12)
    edits: Annotated[dict[Key, Term], Field(max_length=24)] = Field(default_factory=dict)
    fact_origins: Annotated[dict[FactPath, FactOrigin], Field(max_length=24)] = Field(default_factory=dict)

    def confirmed_data(self) -> dict:
        # Preserve the legacy canonical encoding for cases without intake origins.
        data = self.model_dump(mode="json")
        if not self.fact_origins:
            del data["fact_origins"]
        return data

    @model_validator(mode="after")
    def case_bounds(self):
        if len({party.id for party in self.parties}) != len(self.parties):
            raise ValueError("Party IDs must be unique")
        sections = {"roommate": "housing", "service": "service", "nda": "nda",
                    "property-loan": "property", "property-purchase": "property"}
        for section in set(sections.values()) - {sections[self.template]}:
            if getattr(self, section) is not None:
                raise ValueError(f"{section} does not belong to the selected template")
        return self


class DraftError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


MAX_INPUT = 256 * 1024


def unique_keys(items: list[tuple[str, object]]) -> dict:
    result = {}
    for name, value in items:
        if name in result:
            raise DraftError("duplicate-key", f"Repeated JSON key {name}")
        result[name] = value
    return result


def finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("Nonfinite number")
    return value


def load_json(raw: bytes) -> object:
    if len(raw) > MAX_INPUT:
        raise DraftError("input-limit", "Input exceeds 256 KiB")
    try:
        return json.loads(raw, object_pairs_hook=unique_keys, parse_float=finite_float,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Nonfinite number")))
    except (ValueError, RecursionError) as error:
        raise DraftError("invalid-json", "Input is not valid bounded JSON") from error


def load_case(raw: bytes) -> Case:
    data = load_json(raw)
    if isinstance(data, dict) and data.get("schema_version") == 1:
        if "as_of" not in data or "effective" in data:
            raise DraftError("legacy-schema", "Version 1 requires as_of and excludes effective")
        data["effective"] = data.pop("as_of")
        data["schema_version"] = 2
    return Case.model_validate_json(canonical(data))


def field_value(value: object, path: str) -> object:
    for field in path.split("."):
        if isinstance(value, dict) and field in value:
            value = value[field]
        else:
            raise KeyError(path)
    return value
