"""Pinned issue-spotting references and signed pack resolution."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from importlib.resources import files
from types import MappingProxyType

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .model import DraftError, canonical, digest, load_json


@dataclass(frozen=True)
class Reference:
    id: str
    jurisdiction: str
    citation: str
    url: str
    scope: str
    observed: str
    revision: str
    effective: str | None
    status: str

    def provenance(self) -> dict:
        return vars(self).copy()


@dataclass(frozen=True)
class Selection:
    state: str | None
    federal: str | None
    references: tuple[Reference, ...]
    problems: tuple[str, ...]
    readiness: str


class Catalog:
    def __init__(self, envelope: dict, sources: dict, verification_key: bytes):
        try:
            payload = envelope["payload"]
            Ed25519PublicKey.from_public_bytes(verification_key).verify(
                bytes.fromhex(envelope["signature"]), canonical(payload)
            )
            if (payload["schema_version"] != 1 or sources["schema_version"] != 1
                    or payload["registry_sha256"] != digest(sources)):
                raise ValueError("registry/version mismatch")
            self.references = MappingProxyType({
                item["id"]: Reference(**item) for item in sources["references"]
            })
            if len(self.references) != len(sources["references"]):
                raise ValueError("duplicate source IDs")
            self.packs = tuple(payload["packs"])
            seen = set()
            for pack in self.packs:
                start = date.fromisoformat(pack["from"])
                end = date.fromisoformat(pack["until"]) if pack["until"] else date.max
                if end <= start or pack["id"] in seen:
                    raise ValueError("invalid pack interval or duplicate version")
                seen.add(pack["id"])
                for ids in pack["templates"].values():
                    if len(set(ids)) != len(ids) or any(
                        source_id not in self.references
                        or self.references[source_id].jurisdiction != pack["jurisdiction"]
                        for source_id in ids
                    ):
                        raise ValueError("unknown, repeated, or out-of-jurisdiction source")
        except (InvalidSignature, KeyError, ValueError, TypeError) as error:
            raise DraftError("catalog-integrity", "Catalog signature, version or references are invalid") from error

    def select(self, state: str | None, template: str, on: date | None,
               unavailable: frozenset[str] = frozenset()) -> Selection:
        problems = []
        selected = {}
        refs = []
        for scope in ("US", state):
            candidates = [p for p in self.packs if p["jurisdiction"] == scope
                          and template in p["templates"] and on
                          and date.fromisoformat(p["from"]) <= on
                          and (p["until"] is None or on < date.fromisoformat(p["until"]))]
            if len(candidates) != 1:
                problems.append(f"No unique {scope or 'state'} pack for the chosen date and template.")
                continue
            pack = candidates[0]
            selected[scope] = pack["id"]
            for source_id in pack["templates"][template]:
                source = self.references[source_id]
                if (source_id in unavailable or source.status != "observed"
                        or (source.effective and on.isoformat() < source.effective)):
                    problems.append(f"Source {source_id} is unavailable for this compilation.")
                else:
                    refs.append(source)
        readiness = "unavailable" if problems else "unreviewed"
        return Selection(selected.get(state), selected.get("US"), tuple(refs), tuple(problems), readiness)


@lru_cache(maxsize=1)
def catalog() -> Catalog:
    resources = files("clausewright").joinpath("data")
    return Catalog(load_json(resources.joinpath("packs.json").read_bytes()),
                   load_json(resources.joinpath("sources.json").read_bytes()),
                   bytes.fromhex(resources.joinpath("catalog.pub").read_text().strip()))
