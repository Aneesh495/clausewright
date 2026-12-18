# Walkthroughs

## 1. Draft a three-roommate change

Start `make serve` and open the local address. The example shows three occupancy rows, a $93.00 bill and a $1,200.00 landlord-held deposit. Add Rene under **Parties**. Under **Terms**, shorten Sam's occupancy end date to December 16 and add Rene for December 16 through January 1. The end date is exclusive. Compile and inspect **Redline**. The bill includes 15 Sam days and 16 Rene days. Alex's and Jordan's shares stay at $31.00.

Under **Records**, add an open `housing.deposit_cents` observation of `150000` from a competing record. Compile. The deposit clause disappears, and the issue lists the contested field. Dismiss the observation with a reason after checking the receipt. Compile again and inspect the restored clause and source. [Roommate terms](../src/clausewright/terms.py) · [Calendar allocation](../src/clausewright/calendar.py) · [Operator demo](../src/clausewright/demo.py)

## 2. Check how the same facts behave across states

Copy the starter JSON. Change only `jurisdiction` from CA to NY. Compile and inspect the address-state issue. The compiler omits the premises clause and any clause that needs it. Change the address and premises state only if the actual facts change. Compile again and run `clausewright redline old.json new.json`. The displayed pack selection changes, including on clauses with unchanged terms and updated source lineage. Check the sources in the preview's **Lineage** view. [Pack resolver](../src/clausewright/packs.py) · [Compiler](../src/clausewright/compiler.py) · [Redline data model](../src/clausewright/ir.py)

## 3. Preserve a prior acknowledged snapshot

Run `clausewright demo build/amendment`. Compare the original and resolved cases with the three entries in `snapshots.json`. The pending amendment points to the original snapshot and has zero receipts. The final snapshot points to the pending revision and includes four synthetic receipts. The initial signed-record identity is still retrievable in the vault during the demo. For operator-supplied records, create the local vault, save the base case with its receipt JSON, then pass its ID to the next save with `--expected`. Provide `--amendment` with the base digest and date. An amendment receipt includes `amendment_sha256`, the digest of the canonical amendment JSON. [Revision model](../src/clausewright/revision.py) · [Encrypted vault](../src/clausewright/vault.py)

## 4. Reproduce the evidence and prepare reviewer handoff

Run `make test acceptance verify` from a clean checkout. Open the manifest, export directories and verifier summary. Four tests substitute jurisdiction, deposit, citation and rendered PDF terms while updating file checksums. Confirmation depends on the extracted terms and independent checks. Send the blinded packet to qualified reviewers through an authorized channel. Keep the fixture lookup within the operator workspace. Use `clausewright review-check PACKET ATTESTATION ROSTER` to verify detached findings. A roster entry includes an Ed25519 key, credential review flag and allowed jurisdictions. The operator must verify those qualifications independently. [Evidence verifier](../src/clausewright/evidence.py) · [Independent checks](../src/clausewright/oracle.py) · [Review packet](../src/clausewright/review.py)
