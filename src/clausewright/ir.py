"""Small deterministic draft IR and stable-ID structural redlines."""
from dataclasses import asdict, dataclass, field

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
    fact_origins: dict = field(default_factory=dict)

    def export(self) -> dict:
        value = asdict(self)
        if not self.fact_origins:
            del value["fact_origins"]
        return value

    def fingerprint(self) -> str:
        return digest(self.export())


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
    fact_origins: dict = field(default_factory=dict)

    def export(self) -> dict:
        value = asdict(self)
        for key in ("computed", "reused", "clauses"):
            del value[key]
        if not self.fact_origins:
            del value["fact_origins"]
        return {"schema_version": 1, "status": "draft", **value,
                "clauses": [{**c.export(), "sha256": c.fingerprint()} for c in self.clauses]}


def redline(before: Draft, after: Draft) -> dict:
    return redline_exports(before.export(), after.export())


def redline_exports(before: dict, after: dict) -> dict:
    """Compare captured drafts without recompiling either one under a newer catalog."""
    old = {clause["id"]: clause for clause in before["clauses"]}
    new = {clause["id"]: clause for clause in after["clauses"]}
    return {
        "schema_version": 1,
        "before": before["revision_id"],
        "after": after["revision_id"],
        "same_document": before["document_id"] == after["document_id"],
        "jurisdictions": [before["jurisdiction"], after["jurisdiction"]],
        "packs": [before["pack"], after["pack"]],
        "changes": [
            {"id": key, "state": "added" if key not in old else "removed" if key not in new
             else "unchanged" if old[key]["sha256"] == new[key]["sha256"]
             else "lineage" if old[key]["text"] == new[key]["text"] else "changed",
             "before": _redline_clause(old.get(key)),
             "after": _redline_clause(new.get(key))}
            for key in dict.fromkeys((*old, *new))
        ],
    }


def _redline_clause(clause: dict | None) -> dict | None:
    if clause is None:
        return None
    return {key: value for key, value in clause.items() if key != "sha256"}
