# Architecture

The browser and CLI share a strict case model, clause graph and compiler. Meaningful matching input and lineage keys let the compiler reuse clauses within a comparison. The draft IR drives issue review, exports and redlines. The encrypted vault stores immutable snapshots of the compiled output with its original facts.

Each diagram links to the editable DOT source and the rendered SVG. Use `dot -Tsvg INPUT -o OUTPUT` after editing. Re-render the corresponding SVG when the implementation changes.

| Diagram | Scope |
| --- | --- |
| [System](diagrams/01-system.svg) · [DOT](diagrams/01-system.dot) | Browser and CLI, model, compiler and downstream consumers |
| [Intake](diagrams/02-intake.svg) · [DOT](diagrams/02-intake.dot) | Text proposals and confirmed fact admission |
| [Pack resolution](diagrams/03-packs.svg) · [DOT](diagrams/03-packs.dot) | Publisher key, source registry, scope and date selection |
| [Roommate dependencies](diagrams/04-roommate.svg) · [DOT](diagrams/04-roommate.dot) | Clause prerequisites and deposit conflict |
| [Allocation](diagrams/05-allocation.svg) · [DOT](diagrams/05-allocation.dot) | Day-based production and interval-based oracle |
| [Incremental redline](diagrams/06-redline.svg) · [DOT](diagrams/06-redline.dot) | Prior and next clause fingerprints |
| [Export contracts](diagrams/07-exports.svg) · [DOT](diagrams/07-exports.dot) | Ordered render rows, encoders and independent extraction |
| [Vault keys](diagrams/08-vault.svg) · [DOT](diagrams/08-vault.dot) | Key hierarchy, authenticated encryption and rotation |
| [Revision lifecycle](diagrams/09-revisions.svg) · [DOT](diagrams/09-revisions.dot) | Parent and receipt relationships |
| [Fixture verification](diagrams/10-evidence.svg) · [DOT](diagrams/10-evidence.dot) | Workload, semantic controls and outcome checks |
| [Review](diagrams/11-review.svg) · [DOT](diagrams/11-review.dot) | Locked inputs, blinded packet, operator roster and findings |
| [Release](diagrams/12-release.svg) · [DOT](diagrams/12-release.dot) | Tagged archive, installed wheel, hosted stage and verification |
