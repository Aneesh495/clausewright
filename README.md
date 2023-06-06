# Clausewright

Clausewright turns confirmed agreement facts into a traceable draft. The local workbench asks for missing terms, marks conflicting facts, and shows changes side by side. Every clause links back to its confirmed inputs, dependencies and applicable reference sources. Drafts export to editable DOCX, PDF and structured JSON.

All 15 state and template pairs are unreviewed. The reference catalog points to official issue-spotting material. Clausewright keeps drafts in review when it encounters incomplete inputs, unusual contexts, conflicting records or unavailable sources.

## Quick start

Use the pinned Python 3.13.11 and uv 0.12.17.

```sh
make bootstrap
make serve
```

Open the printed loopback address. The workspace starts with a synthetic three-roommate case. Change a term, select **Compile draft**, then view **Redline**. Use **Lineage** to inspect the inputs and references that supported a particular clause. The **Records** tab tracks conflicting facts and attachment hashes. Confirmed description excerpts stay linked to their facts in **Lineage** and the draft JSON. The vault can prepare a draft acknowledgment packet and record supplied receipts against an immutable revision.

```sh
uv run clausewright example > roommates.json
uv run clausewright compile roommates.json
uv run clausewright export roommates.json build/roommate-export
make demo
make test
make acceptance
make verify
```

Each demo, export and acceptance command expects a new output directory. The browser accepts integer cents and ISO civil dates. JSON downloads are available for both editable facts and compiled drafts.

## Draft coverage

| Template | Case scope | CA | NY | TX |
| --- | --- | --- | --- | --- |
| Roommate | Co-occupant costs, lease check, deposit record, repairs and internal notices | Unreviewed | Unreviewed | Unreviewed |
| Services | Independent business services, fixed fee and acceptance | Unreviewed | Unreviewed | Unreviewed |
| Mutual NDA | Mutual business disclosure, purpose, scope and duration | Unreviewed | Unreviewed | Unreviewed |
| Property loan | Informal loan of a movable item, with pickup and return | Unreviewed | Unreviewed | Unreviewed |
| Property purchase | Private movable-item sale with handover and price | Unreviewed | Unreviewed | Unreviewed |

References cover US federal electronic records and protected trade-secret disclosure, plus state sources relevant to housing or writing requirements. The catalog records scope and source observation data. [Annotated registry](src/clausewright/data/sources.json)

The demo starts with Alex, Jordan and Sam sharing a $93.00 utility statement. Rene takes Sam's place on December 16. Alex and Jordan owe $31.00 each, Sam owes $15.00, and Rene owes $16.00. A competing deposit amount suppresses the deposit clause until resolved. Three clauses rebuild, five are reused, and the vault retains the original snapshot under its existing identity.

## Architecture and operation

![Browser and CLI to compiler, exports, vault and verifier](docs/diagrams/01-system.svg)

- [Architecture and diagrams](docs/architecture.md)
- [Architecture decisions](docs/adrs.md)
- [Data contracts and limits](docs/contracts.md)
- [Runbook and performance measurement](docs/runbook.md)
- [Walkthroughs](docs/walkthroughs.md)
- [Preview release notes](docs/RELEASE.md)

Acceptance exercises 255 synthetic cases across five templates and three states. An interval-based oracle checks the daily allocation independently of the production loop. Verification reads PDF and DOCX content and compares the rendered clauses, obligations and source ordering against the JSON draft. Four rehashed mutations must fail. The published release carries the exact source commit and observed results. The local wheel and hosted Linux release are each tested through the installed CLI, with browser coverage recorded separately.

Clausewright compiles a new agreement from confirmed facts. Covenant extracts obligations from an existing document, Lancechain coordinates milestone escrow, and Boiler Reviews plans study paths from course prerequisites. [Covenant](https://github.com/Aneesh495/covenant) · [Lancechain](https://github.com/Aneesh495/lancechain) · [Boiler Reviews](https://github.com/Aneesh495/boiler-reviews)
