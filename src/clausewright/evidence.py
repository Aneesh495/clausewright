"""Source-bound capture, manifest validation and semantic replay."""
from hashlib import sha256
from importlib.resources import files
from itertools import product
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time

from .compiler import Compiler
from .demo import run_demo, write_json
from .export import extract_docx, extract_pdf
from .model import DraftError, canonical, digest, load_case, load_json
from .oracle import inspect, require
from .review import make_packet
from .scenarios import STATES, TEMPLATES, VARIANTS, fixture

MAX_EVIDENCE = 24 * 1024 * 1024
COVERAGE = {
    "G01": {"status": "partial", "cases": 255, "qualified_fixture_reviews": 0},
    "G02": {"status": "engineering-verified", "cases": ["case conflicts", "address-state partition",
             "changed state", "inactive edit", "expired pack", "unavailable source", "invented signed source"]},
    "G03": {"status": "engineering-verified", "cases": ["roster swap", "weight amendment",
             "v1 migration", "revision retention", "effective dates", "retries"]},
    "G04": {"status": "engineering-verified", "cases": ["three same-draft export sets", "semantic negative controls"]},
    "G05": {"status": "blocked", "qualified_reviewers": 0, "findings": []},
}


def entries():
    for template, state, variant in product(TEMPLATES, STATES, VARIANTS):
        case, unavailable = fixture(template, state, variant)
        yield f"{template}/{state}/{variant}", case, unavailable


def locked_inputs():
    package = files("clausewright")
    names = ("model.py", "compiler.py", "terms.py", "calendar.py", "packs.py", "intake.py", "scenarios.py",
             "data/sources.json", "data/packs.json", "data/catalog.pub", "data/roommates.json")
    return {name: sha256(package.joinpath(name).read_bytes()).hexdigest() for name in names}


def payload_files(root):
    output = {}
    size = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise DraftError("evidence-path", "Evidence contains a symbolic link")
        if not path.is_file() or path == root / "manifest.json":
            continue
        size += path.stat().st_size
        if size > MAX_EVIDENCE or len(output) >= 64:
            raise DraftError("evidence-limit", "Evidence exceeds 24 MiB or 64 files")
        output[path.relative_to(root).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return output


def capture(root: Path, source: str):
    require(bool(re.fullmatch(r"[a-f0-9]{40}", source)), "Source must be a 40-digit Git commit SHA")
    root.mkdir(parents=True, exist_ok=False)
    start = time.monotonic_ns()
    compiler = Compiler()
    records = []
    with (root / "fixtures.ndjson").open("wb") as output:
        for name, case, unavailable in entries():
            draft = compiler.compile(load_case(canonical(case)), unavailable=frozenset(unavailable)).export()
            record = json.loads(canonical({"id": name, "case": case, "unavailable": unavailable, "draft": draft}))
            inspect(case, record["draft"], name.rsplit("/", 1)[-1])
            output.write(canonical(record) + b"\n")
            records.append(record)
    run_demo(root / "demo")
    inputs = locked_inputs()
    blinded = make_packet(records, source, inputs)
    write_json(root / "review-packet.json", blinded.packet)
    write_json(root / "review-index.json", blinded.index)
    manifest = {"schema_version": 1, "source": source, "workload": "synthetic",
                "locked_inputs": inputs, "gates": COVERAGE, "cases": len(records),
                "duration_ms": (time.monotonic_ns() - start) // 1_000_000, "files": payload_files(root)}
    write_json(root / "manifest.json", manifest)
    return verify(root, source)


def json_file(path):
    if path.stat().st_size > MAX_EVIDENCE:
        raise DraftError("evidence-limit", "Evidence JSON exceeds its bound")
    return json.loads(path.read_bytes())


def evidence_names():
    names = {"fixtures.ndjson", "review-packet.json", "review-index.json", "demo/snapshots.json",
             "demo/redline.json", "demo/summary.json"}
    for name in ("original", "conflict", "resolved"):
        names.add(f"demo/{name}.case.json")
        names.update(f"demo/{name}/{file}" for file in ("draft.json", "draft.docx", "draft.pdf", "SHA256SUMS"))
    return names


def verify(root: Path, source: str):
    manifest = load_json((root / "manifest.json").read_bytes()[:256 * 1024 + 1])
    require(manifest["schema_version"] == 1 and manifest["workload"] == "synthetic"
            and manifest["source"] == source and re.fullmatch(r"[a-f0-9]{40}", source)
            and isinstance(manifest.get("duration_ms"), int) and manifest["duration_ms"] >= 0,
            "Evidence schema, workload, duration or source mismatch")
    require(manifest["locked_inputs"] == locked_inputs() and manifest["gates"] == COVERAGE,
            "Locked inputs or gate accounting mismatch")
    require(set(manifest["files"]) == evidence_names() and payload_files(root) == manifest["files"],
            "Evidence payload files or SHA-256 mismatch")
    compiler = Compiler()
    records = []
    with (root / "fixtures.ndjson").open("rb") as rows:
        for name, case, unavailable in entries():
            record = load_json(rows.readline(256 * 1024 + 1))
            require(record["id"] == name and record["case"] == case and record["unavailable"] == unavailable,
                    "Fixture content or coverage changed")
            draft = record["draft"]
            inspect(case, draft, name.rsplit("/", 1)[-1])
            expected = compiler.compile(load_case(canonical(case)), unavailable=frozenset(unavailable))
            require(canonical(draft) == canonical(expected.export()), "Draft differs from deterministic replay")
            records.append(record)
        require(not rows.read(1), "Unexpected trailing fixture data")
    require(len(records) == manifest["cases"] == 255, "Wrong fixture count")
    blinded = make_packet(records, source, locked_inputs())
    require(json_file(root / "review-packet.json") == blinded.packet
            and json_file(root / "review-index.json") == blinded.index, "Blinded packet or keeper index differs")
    demo(root / "demo")
    return {"verified": True, "source": source, "fixtures": len(records), "export_sets": 3,
            "qualified_reviews": 0, "gates": COVERAGE}


def expected_document(draft):
    """Independent paragraph checklist for what every renderer must visibly include."""
    lines = [draft["title"], "DRAFT FOR REVIEW", "Jurisdiction: " + (draft["jurisdiction"] or "unconfirmed"),
             "Effective date: " + (draft["effective"] or "unconfirmed"),
             "Document ID: " + draft["document_id"], "Revision: " + draft["revision_id"],
             "Packs: " + (draft["pack"] or "unavailable") + " / " + (draft["federal_pack"] or "unavailable"),
             "Pack readiness: " + draft["readiness"], "Open issues"]
    for item in draft["issues"]:
        lines += [f"[{item['code']}] {item['message']}"]
    lines += ["Draft terms"]
    for item in draft["clauses"]:
        lines += [f"[{item['id']}] {item['title']}", item["text"]]
        if item["sources"]:
            lines += ["Reference IDs: " + ", ".join(item["sources"])]
    lines += ["Source references"]
    for ref in draft["sources"]:
        lines += [f"[{ref['id']}] {ref['citation']}", ref["url"], ref["scope"],
                  f"Source observation: {ref['observed']} / {ref['revision']}"]
    return lines


def demo(root):
    from .ir import redline
    from .revision import Snapshot
    from .scenarios import roommate_swap

    compiler, drafts = Compiler(), []
    example_cases = roommate_swap()
    for name, case in zip(("original", "conflict", "resolved"), example_cases, strict=True):
        require(canonical(json_file(root / f"{name}.case.json")) == canonical(case.confirmed_data()), "Demo facts changed")
        draft = compiler.compile(case)
        saved = json_file(root / name / "draft.json")
        drafts.append(draft)
        inspect(case.model_dump(mode="json"), saved, "competing-fact" if name == "conflict" else "baseline")
        require(canonical(draft.export()) == canonical(saved), "Demo draft differs on replay")
        expected = expected_document(saved)
        docx, pdf = (root / name / "draft.docx").read_bytes(), (root / name / "draft.pdf").read_bytes()
        require(extract_docx(docx) == expected, "DOCX changed visible terms or ordering")
        require(" ".join(extract_pdf(pdf).split()) == " ".join(" ".join(expected).split()),
                "PDF changed visible terms or ordering")
        expected_manifest = "".join(f"{sha256((root / name / f'draft.{ext}').read_bytes()).hexdigest()}  draft.{ext}\n"
                                    for ext in ("docx", "json", "pdf"))
        require((root / name / "SHA256SUMS").read_text() == expected_manifest, "Export manifest differs")
    require(canonical(json_file(root / "redline.json")) == canonical(redline(*drafts[:2])), "Redline disagrees")
    original, pending, resolved = [Snapshot.model_validate_json(canonical(item))
                                   for item in json_file(root / "snapshots.json")]
    require([canonical(item.case) for item in (original, pending, resolved)] ==
            [canonical(case.confirmed_data()) for case in example_cases], "Vault snapshots changed the confirmed facts")
    require([canonical(item.draft) for item in (original, pending, resolved)] ==
            [canonical(draft.export()) for draft in drafts], "Vault snapshots changed compared to exports")
    require(original.parent is None and pending.parent == original.id and resolved.parent == pending.id
            and pending.amendment == resolved.amendment and pending.amendment.prior_revision == original.id
            and pending.amendment.effective.isoformat() == "2026-12-16", "Amendment failed identity or period check")
    require({r.party for r in original.receipts} == {"alex", "jordan", "sam"} and not pending.receipts
            and {r.party for r in resolved.receipts} == {"alex", "jordan", "sam", "rene"}
            and all(r.method == "synthetic" and r.draft_revision == item.draft["revision_id"]
                    and r.amendment_sha256 == (digest(item.amendment) if item.amendment else None)
                    for item in (original,resolved) for r in item.receipts), "Synthetic receipts do not bind the revisions")
    summary = json_file(root / "summary.json")
    require(summary == {"initial_snapshot": original.id, "pending_snapshot": pending.id,
                        "new_snapshot": resolved.id, "restored_snapshot": original.id,
                        "computed": list(drafts[1].computed), "reused": list(drafts[1].reused),
                        "demo": "synthetic", "amendment_effective": "2026-12-16"}, "Demo summary is inconsistent")
    require(set(drafts[1].computed) == {"parties", "occupancy", "utilities"}
            and set(drafts[1].reused) == {"start", "premises", "repairs", "notice", "amendments"},
            "Incremental computation revisited unaffected builders")
