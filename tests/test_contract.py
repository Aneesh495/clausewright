from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from clausewright.cli import example
from clausewright.compiler import Compiler
from clausewright.demo import synthetic_receipts, write_json
from clausewright.evidence import capture, payload_files, verify
from clausewright.export import export_bundle, render
from clausewright.intake import propose
from clausewright.model import DraftError, canonical, digest, load_case
from clausewright.packs import Catalog, catalog
from clausewright.revision import Amendment
from clausewright.review import check_attestation
from clausewright.scenarios import roommate_swap
from clausewright.vault import Vault
from clausewright.web import Workspace


SOURCE = "c" * 40


class ContractTests(unittest.TestCase):
    def test_intake_is_quote_bound_and_does_not_guess_after_decimal(self):
        text = "Roommates in Texas with deposit of $1,200.44. Utilities $93.00."
        items = propose(text)
        self.assertEqual([item["value"] for item in items], ["roommate", "TX", 120044, 9300])
        self.assertTrue(all(item["quote"] == text[item["start"]:item["end"]] for item in items))
        self.assertEqual(propose("deposit $12.7"), [])
        self.assertEqual(propose("deposit $8,2.50"), [])

    def test_intake_rejects_partial_money_tokens_but_accepts_punctuation(self):
        for text in ("deposit $500k", "deposit $1e3", "deposit $20_000",
                     "utilities $8,2.50", "utilities $12.7", "deposit $1,000,12"):
            with self.subTest(text=text):
                self.assertEqual(propose(text), [])
        text = "deposit $1,200, utilities $93.00."
        items = propose(text)
        self.assertEqual([(item["value"], item["quote"]) for item in items],
                         [(120000, "deposit $1,200"), (9300, "utilities $93.00")])

    def test_intake_does_not_reduce_money_ranges_to_single_amount(self):
        for text in ("deposit $100-$200", "deposit $100 \u2013 200",
                     "utilities $50 to $70", "utilities $50.00 \u2014 $70.00"):
            with self.subTest(text=text):
                self.assertEqual(propose(text), [])
        self.assertEqual(propose("deposit $100 - utilities $50")[0]["value"], 10000)
        self.assertEqual(propose("deposit $100 to be paid tomorrow")[0]["value"], 10000)

    def test_confirmed_origin_survives_roundtrip_and_stale_quotes_are_omitted(self):
        text = "📎 utilities $93.00 for these roommates."
        proposal = next(item for item in propose(text) if item["field"] == "housing.utility_cents")
        key = proposal.pop("field")
        case = example().confirmed_data()
        case["fact_origins"] = {key: proposal}
        resaved = load_case(canonical(case))
        compiler = Compiler()
        previous = compiler.compile(resaved)
        original = next(clause for clause in previous.clauses if clause.id == "utilities")
        self.assertEqual(original.fact_origins[key]["quote"], "utilities $93.00")
        self.assertEqual(proposal["description_sha256"], sha256(text.encode()).hexdigest())
        case["housing"]["utility_cents"] = 9700
        changed = compiler.compile(load_case(canonical(case)))
        self.assertFalse(changed.fact_origins)
        self.assertNotIn("fact_origins",changed.export())

    def test_schema_migration_and_duplicate_key_handling(self):
        old = example().model_dump(mode="json")
        old["as_of"] = old.pop("effective")
        old["schema_version"] = 1
        self.assertEqual(load_case(canonical(old)), example())
        with self.assertRaisesRegex(DraftError, "Repeated"):
            load_case(b'{"schema_version":1,"schema_version":2}')

    def test_pack_bounds_and_signatures(self):
        path = files("clausewright").joinpath("data")
        sources = json.loads(path.joinpath("sources.json").read_bytes())
        envelope = json.loads(path.joinpath("packs.json").read_bytes())
        payload = deepcopy(envelope["payload"])
        private = Ed25519PrivateKey.generate()
        sign = lambda: {"payload": payload, "signature": private.sign(canonical(payload)).hex()}
        key = private.public_key().public_bytes_raw()
        expired = deepcopy(payload["packs"][1])
        expired.update(id="ca-older", **{"from": "2026-11-01", "until": "2026-12-01"})
        payload["packs"].append(expired)
        registry = Catalog(sign(), sources, key)
        self.assertEqual(registry.select("CA","roommate",date(2026,11,30)).state,"ca-older")
        self.assertEqual(registry.select("CA","roommate",date(2026,12,1)).state,"ca-2026.12.1")
        self.assertEqual(registry.select("CA","roommate",date(2026,10,1)).readiness,"unavailable")
        self.assertEqual(catalog().select("CA","roommate",date(2026,12,1),frozenset({"ca-deposit"})).readiness,
                         "unavailable")
        payload["packs"][1]["templates"]["roommate"].append("invented")
        with self.assertRaisesRegex(DraftError, "Catalog signature"):
            Catalog(sign(), sources, key)
        with self.assertRaises(DraftError):
            Catalog(envelope, sources, key)

    def test_date_weight_and_roster_history(self):
        original, changed, resolved = roommate_swap()
        data = resolved.model_dump(mode="json")
        housing = data["housing"]
        housing["periods"][0]["end"] = "2026-12-16"
        housing["periods"].append({"party":"alex","start":"2026-12-16","end":"2027-01-01","weight":2})
        housing["allocation"] = "weighted-days"
        weighted = load_case(canonical(data))
        draft = Compiler().compile(weighted)
        amounts = next(i.amounts for i in draft.clauses if i.id == "utilities")
        self.assertEqual(amounts, {"alex":3900,"jordan":2700,"sam":1500,"rene":1200})
        with TemporaryDirectory() as root:
            vault = Vault(Path(root) / "docs.sqlite")
            secret = "vault test passphrase"
            vault.create(secret)
            initial = Compiler().compile(original)
            first = vault.save(secret, original, receipts=synthetic_receipts(original, initial.revision_id))
            self.assertEqual(vault.save(secret, original, first.id), first)
            amendment = Amendment(prior_revision=first.id,effective=date(2026,12,16),changed_terms="Swap and reweight")
            with self.assertRaisesRegex(DraftError, "bind the exact amendment"):
                vault.save(secret, weighted, first.id, amendment,
                           synthetic_receipts(weighted, draft.revision_id))
            self.assertEqual(vault.save(secret, weighted, first.id, amendment).amendment, amendment)
            self.assertEqual(vault.read(secret, original.document_id, first.id), first)
            with self.assertRaises(DraftError):
                vault.save(secret, changed, first.id)
            housing["periods"][0]["weight"] = 2
            with self.assertRaisesRegex(DraftError,"earlier occupancy"):
                vault.save(secret, load_case(canonical(data)), first.id, amendment)

    def test_vault_packet_read_only_and_roundtrips_prior_acknowledged_revision(self):
        original, conflicting, resolved = roommate_swap()
        secret = "test packet passphrase"
        with TemporaryDirectory() as root:
            vault = Vault(Path(root) / "vault")
            vault.create(secret)
            packet = vault.prepare(secret,original)
            self.assertEqual(packet["status"], "draft")
            with self.assertRaisesRegex(DraftError, "Document was not found"):
                vault.read(secret, original.document_id)
            first = vault.save(secret,original,receipts=synthetic_receipts(original,packet["draft"]["revision_id"]))
            with self.assertRaisesRegex(DraftError, "current head changed"):
                vault.prepare(secret,resolved)
            amendment = Amendment(prior_revision=first.id,effective=date(2026,12,16),changed_terms="Occupant swap")
            with self.assertRaisesRegex(DraftError, "Resolve draft issues"):
                vault.prepare(secret,conflicting,first.id,amendment)
            pending = vault.save(secret,conflicting,first.id,amendment)
            packet = vault.prepare(secret,resolved,pending.id,amendment)
            self.assertEqual({p["id"] for p in packet["affected_parties"]},{"alex","jordan","sam","rene"})
            self.assertEqual({r["amendment_sha256"] for r in packet["receipts"]},{digest(amendment)})
            self.assertEqual(packet["redline"]["before"],first.draft["revision_id"])
            self.assertEqual(packet["redline"]["after"],packet["draft"]["revision_id"])
            self.assertTrue(any(change["id"] == "utilities" and change["state"] == "changed"
                                for change in packet["redline"]["changes"]))
            last = vault.save(secret,resolved,pending.id,amendment,
                              synthetic_receipts(resolved,packet["draft"]["revision_id"],amendment))
            self.assertEqual(vault.read(secret, original.document_id),last)
            self.assertEqual(vault.read(secret, original.document_id, first.id),first)

    def test_vault_restart_revocation_and_deletion(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "db"
            vault = Vault(path)
            secret, replacement = "long initial secret", "long different secret"
            vault.create(secret)
            case = example()
            initial = vault.save(secret, case)
            self.assertEqual(vault.save(secret, case), initial)
            restarted = Vault(path)
            restarted.rotate(secret, replacement)
            with self.assertRaisesRegex(DraftError,"Passphrase or vault"):
                restarted.read(secret, case.document_id)
            self.assertEqual(restarted.read(replacement, case.document_id), initial)
            self.assertNotIn(b"Oakland", path.read_bytes())
            restarted.delete(replacement, case.document_id, initial.id)
            with self.assertRaisesRegex(DraftError,"Document was not found"):
                restarted.read(replacement, case.document_id)

    def test_concurrent_vault_writes_keep_one_head(self):
        with TemporaryDirectory() as root, ThreadPoolExecutor(max_workers=2) as threads:
            vault = Vault(Path(root) / "docs.sqlite")
            secret = "concurrent secret phrase"
            vault.create(secret)
            case = example()
            first = vault.save(secret, case)
            def update(amount):
                data = case.model_dump(mode="json")
                data["housing"]["deposit_cents"] = amount
                try:
                    return vault.save(secret,load_case(canonical(data)),first.id).id
                except DraftError as error:
                    return error.code
            outcomes = list(threads.map(update,[10000,12300]))
            self.assertEqual(outcomes.count("vault-stale"),1)
            self.assertIn(vault.read(secret, case.document_id).id,outcomes)
            self.assertEqual(vault.read(secret, case.document_id, first.id),first)

    def test_atomic_export_rolls_back_on_unsupported_pdf_glyph(self):
        changed = example().model_dump(mode="json")
        changed["parties"][0]["name"] = "Example 🐈"
        draft = Compiler().compile(load_case(canonical(changed))).export()
        with TemporaryDirectory() as root:
            directory = Path(root) / "draft"
            with self.assertRaisesRegex(DraftError,"character"):
                export_bundle(draft,directory)
            self.assertEqual(list(Path(root).iterdir()),[])
            self.assertTrue(render(draft,"docx").startswith(b"PK"))

    def test_loopback_http_rejects_foreign_origin_and_invalid_schema(self):
        with Workspace(0,None) as workspace:
            thread = Thread(target=workspace.serve_forever,daemon=True)
            thread.start()
            url = "http://" + workspace.authority
            try:
                with urlopen(url + "/") as response:
                    self.assertIn(workspace.token.encode(),response.read())
                    self.assertEqual(response.headers["Cache-Control"],"no-store")
                for origin, expected in [("http://example.test",403),(url,422)]:
                    req = Request(url + "/api/compile",data=b'{"case":{"schema_version":99}}',headers={
                        "Origin":origin,"X-Clausewright":workspace.token,"Content-Type":"application/json"})
                    with self.assertRaises(HTTPError) as error:
                        urlopen(req)
                    self.assertEqual(error.exception.code,expected)
            finally:
                workspace.shutdown()
                thread.join()

    def test_qualified_signer_must_bind_exact_packet_and_scope(self):
        private = Ed25519PrivateKey.generate()
        roster = {"sample": {"key": private.public_key().public_bytes_raw().hex(),
                             "verified_qualification": True, "jurisdictions": ["CA"]}}
        packet = {"examples":[{"id":"one","facts":{"jurisdiction":"CA"}}]}
        packet["packet_id"] = digest(packet)
        payload = {"reviewer_id":"sample","packet_id":packet["packet_id"],
                   "findings":[{"id":"one","outcome":"blocked","note":"Synthetic fixture review"}]}
        envelope = {"payload":payload,"signature":private.sign(canonical(payload)).hex()}
        self.assertEqual(check_attestation(packet,envelope,roster)["reviewed"],1)
        payload["findings"][0]["outcome"] = "supported"
        with self.assertRaises(DraftError):
            check_attestation(packet,envelope,roster)


def rewritten_fixture(root, edit):
    path = root / "fixtures.ndjson"
    rows = path.read_bytes().splitlines()
    data = json.loads(rows[0])
    edit(data["draft"])
    rows[0] = canonical(data)
    path.write_bytes(b"\n".join(rows) + b"\n")


def change_deposit(draft):
    deposit = next(c for c in draft["clauses"] if c["id"] == "deposit")
    deposit["amounts"]["landlord-deposit"] = 180000
    deposit["text"] = deposit["text"].replace("$1,200.00","$1,800.00")
    deposit["sha256"] = digest({key:value for key,value in deposit.items() if key != "sha256"})


def change_reference(draft):
    clause = draft["clauses"][0]
    clause["sources"] = ["invented"]
    clause["sha256"] = digest({key:value for key,value in clause.items() if key != "sha256"})


def corrupt_pdf(root):
    directory = root / "demo" / "original"
    draft = json.loads(directory.joinpath("draft.json").read_bytes())
    change_deposit(draft)
    directory.joinpath("draft.pdf").write_bytes(render(draft,"pdf"))
    directory.joinpath("SHA256SUMS").write_text("".join(
        f"{sha256(directory.joinpath('draft.' + ext).read_bytes()).hexdigest()}  draft.{ext}\n"
        for ext in ("docx","json","pdf")))


class EvidenceTests(unittest.TestCase):
    def test_rehashed_semantic_mutations(self):
        with TemporaryDirectory() as temp:
            root = Path(temp) / "evidence"
            self.assertEqual(capture(root,SOURCE)["fixtures"],255)
            controls = [
                ("substituted-jurisdiction",lambda p: rewritten_fixture(p,lambda d: d.update(jurisdiction="NY"))),
                ("increased-deposit",lambda p: rewritten_fixture(p,change_deposit)),
                ("invented-citation",lambda p: rewritten_fixture(p,change_reference)),
                ("substituted-pdf",corrupt_pdf),
            ]
            for name, mutate in controls:
                with self.subTest(name=name):
                    target = Path(temp) / name
                    shutil.copytree(root,target)
                    mutate(target)
                    manifest = json.loads((target / "manifest.json").read_bytes())
                    manifest["files"] = payload_files(target)
                    write_json(target / "manifest.json",manifest)
                    with self.assertRaises(DraftError) as error:
                        verify(target,SOURCE)
                    self.assertEqual(error.exception.code,"evidence-semantic")
                    self.assertNotIn("payload files", str(error.exception))


if __name__ == "__main__":
    unittest.main()


class ServePortTests(unittest.TestCase):
    def test_serve_rejects_port_outside_range(self):
        import subprocess
        import sys

        for port in ("-1", "65536", "70000"):
            with self.subTest(port=port):
                result = subprocess.run([str(Path(sys.executable).with_name("clausewright")), "serve", "--port", port],
                                        capture_output=True, text=True, timeout=10, check=False)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(json.loads(result.stderr)["code"], "invalid-port")

class VaultPassphraseTests(unittest.TestCase):
    def test_vault_reports_closed_passphrase_input(self):
        import subprocess
        import sys

        with TemporaryDirectory() as folder:
            vault = Path(folder) / "vault.sqlite"
            result = subprocess.run([str(Path(sys.executable).with_name("clausewright")), "vault", str(vault), "create"],
                                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=False)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertIn('"passphrase-input"', result.stderr)
            self.assertFalse(vault.exists())
