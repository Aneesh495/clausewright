"""The three-roommate operator demonstration and captured artifacts."""
from datetime import date, datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .compiler import Compiler
from .export import export_bundle
from .ir import redline
from .model import digest
from .revision import Amendment, Receipt
from .scenarios import roommate_swap
from .vault import Vault


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def synthetic_receipts(case, draft_revision, amendment=None):
    return tuple(Receipt(party=party.id, draft_revision=draft_revision, consent="recorded",
                         method="synthetic", reference="fixture-" + party.id,
                         amendment_sha256=digest(amendment) if amendment else None,
                         recorded_at=datetime(2026, 12, 19, tzinfo=timezone.utc)) for party in case.parties)


def run_demo(path: Path) -> dict:
    path.mkdir(parents=True, exist_ok=False)
    original, conflicting, resolved = roommate_swap()
    compiler = Compiler()
    before = compiler.compile(original)
    after = compiler.compile(conflicting)
    settlement = compiler.compile(resolved)
    with TemporaryDirectory(prefix="clausewright-demo-") as scratch:
        vault = Vault(Path(scratch) / "demo.sqlite")
        secret = "synthetic demonstration passphrase"
        vault.create(secret)
        first = vault.save(secret, original, receipts=synthetic_receipts(original, before.revision_id))
        amendment = Amendment(prior_revision=first.id, effective=date(2026, 12, 16),
                              changed_terms="Sam leaves. Rene starts sharing costs on December 16.")
        middle = vault.save(secret, conflicting, first.id, amendment)
        last = vault.save(secret, resolved, middle.id, amendment,
                          synthetic_receipts(resolved, settlement.revision_id, amendment))
        restored = vault.read(secret, original.document_id, first.id)
        chain = [item.model_dump(mode="json") for item in (first, middle, last)]
        if restored != first:
            raise AssertionError("Historical snapshot changed while applying amendment")
    for name, case, draft in (("original", original, before), ("conflict", conflicting, after),
                              ("resolved", resolved, settlement)):
        write_json(path / f"{name}.case.json", case.model_dump(mode="json"))
        export_bundle(draft.export(), path / name)
    write_json(path / "snapshots.json", chain)
    write_json(path / "redline.json", redline(before, after))
    summary = {"initial_snapshot": first.id, "pending_snapshot": middle.id, "new_snapshot": last.id,
               "restored_snapshot": restored.id, "computed": after.computed, "reused": after.reused,
               "demo": "synthetic", "amendment_effective": amendment.effective.isoformat()}
    write_json(path / "summary.json", summary)
    return summary
