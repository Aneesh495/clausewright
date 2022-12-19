"""Small deterministic draft IR and stable-ID structural redlines."""
from dataclasses import asdict, dataclass

from .model import digest


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class Clause:
    id: str
    title: str
    text: str
    explanation: str
    facts: dict
    sources: tuple[str, ...]
    requires: tuple[str, ...]
    amounts: dict[str, int]
    alternatives: tuple[str, ...]
    edited: bool = False

    def fingerprint(self) -> str:
        return digest(asdict(self))


@dataclass(frozen=True)
class Draft:
    document_id: str
    revision_id: str
    input_sha256: str
    title: str
    effective: str | None
    jurisdiction: str | None
    template: str
    pack: str | None
    federal_pack: str | None
    readiness: str
    issues: tuple[Issue, ...]
    clauses: tuple[Clause, ...]
    sources: tuple[dict, ...]
    computed: tuple[str, ...]
    reused: tuple[str, ...]

    def export(self) -> dict:
        value = asdict(self)
        for key in ("computed", "reused"):
            del value[key]
        return {"schema_version": 1, "status": "draft", **value,
                "clauses": [{**asdict(c), "sha256": c.fingerprint()} for c in self.clauses]}


def redline(before: Draft, after: Draft) -> dict:
    old = {clause.id: clause for clause in before.clauses}
    new = {clause.id: clause for clause in after.clauses}
    return {
        "schema_version": 1,
        "before": before.revision_id,
        "after": after.revision_id,
        "same_document": before.document_id == after.document_id,
        "jurisdictions": [before.jurisdiction, after.jurisdiction],
        "packs": [before.pack, after.pack],
        "changes": [
            {"id": key, "state": "added" if key not in old else "removed" if key not in new
             else "unchanged" if old[key].fingerprint() == new[key].fingerprint()
             else "lineage" if old[key].text == new[key].text else "changed",
             "before": asdict(old[key]) if key in old else None,
             "after": asdict(new[key]) if key in new else None}
            for key in dict.fromkeys((*old, *new))
        ],
    }
