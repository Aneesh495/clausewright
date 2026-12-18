# Architecture decisions

## 01. Strict facts as the intake boundary

The editor and CLI submit the same typed JSON case. Accepting raw text as the compiler input would let wording changes affect terms invisibly. Strict types preserve the distinction between dollars and cents, confirmed and missing facts, and parties and roles. Inputs with duplicate keys fail before they can choose a value implicitly. Tradeoff: a user must confirm structured values after describing an agreement.

## 02. Evidence spans as proposals

Pattern extraction returns a source span and heuristic score. A user may confirm a proposal, retain a competing value as an observation, or ignore it. An accepted excerpt keeps its offsets and the input digest alongside the confirmed value. A general text model could identify more expressions but would need a calibration set and a corresponding privacy model. The preview favors a small verifiable grammar. Tradeoff: names, complex promises and implicit dates still require entry by hand.

## 03. Half-open civil dates

Store business facts as dates with an exclusive end. A departing occupant ends on the incoming occupant's start day. Inclusive endpoints would need a precedence rule for transition days and can double-count. Tradeoff: the UI must clearly label the exclusive endpoint. Calendar-day promises stay visible as calendar days.

## 04. Exact utility shares

Split a statement equally over its billed days and split each day's portion over that day's occupants. Use rational values until the final cent allocation. Break remainder ties by stable party ID. Rounding each day's amount could drift across a long period. Tradeoff: exact fractions cost more than floats, so the billing interval and roster count are bounded.

## 05. Signed catalog and bounded source scope

Resolve the federal and one state pack for the chosen template and effective date. A signed payload binds the independent source registry. Statute URLs supplied in free text cannot become catalog references. Catalog integrity has its own gate, and legal review has a different authority and evidence trail. Tradeoff: a source update requires a new sealed version and reviewer work.

## 06. Declared clause dependencies

Clause rules declare which fields and prior clauses their builders use. Conflict and scope checks run before the builders. A cache key includes inputs, prior clause fingerprints, selected references and a local edit. A new IR for each request would be simpler but hide which rules an amendment affected. Tradeoff: changes to clause logic require keeping declarations and the compiler epoch aligned.

## 07. One draft projection for three formats

DOCX and PDF render an ordered projection of the same draft JSON. Independent extractors verify visible text and order. Three bespoke render templates would drift as source references and draft labels change. Tradeoff: PDF uses a conservative layout and has a smaller character repertoire than DOCX. The user can still export structured and editable formats independently.

## 08. Optimistic encrypted history

The vault serializes writes in SQLite, checks the expected head and commits a complete encrypted revision plus its new head. The revision digest makes an exact replay idempotent. A flat encrypted file would simplify export but make concurrent head updates and deletion harder to reason about. Tradeoff: the operator must reload after a stale-head result.

## 09. Split document keys and credentials

Random document keys are wrapped by a vault root key. A credential change rewraps that root. Document deletion removes the wrapped document key and cascades to revisions. One password-derived payload key would make credential rotation rewrite each revision and would couple deletion to shared key lifetime. Tradeoff: copied vault backups preserve the keys from the copy date.

## 10. Receipts bind an immutable amendment

A receipt covers the draft hash and, for an amendment, the amendment hash. The receipt records the operator's consent evidence and its origin. The change keeps prior version IDs intact and checks that earlier occupancy and weights are preserved. A mutable signature flag would allow the underlying effective date or roster to move. Tradeoff: acknowledging a corrected draft requires a fresh receipt set.

## 11. Independent proof checks after hashing

An evidence digest identifies bytes. The verifier additionally checks expected cases, typed obligations, ordered references and visible PDF and DOCX contents. The interval oracle uses roster boundaries and does not share the compiler's daily allocation loop. Rehashed semantic controls require a rejection beyond an ordinary checksum failure. Tradeoff: deliberately duplicated decisive computations need maintenance as the product scope grows.

## 12. Blinded review and preview-only delivery

Lock the production inputs and synthetic cases before emitting a blinded packet. Verify detached findings with an operator-owned roster whose credentials are checked independently. The release workflow publishes preview tags from clean archives after clean install, browser and artifact checks. Tradeoff: the release remains partial until qualified reviewers examine the coverage and supply signed findings.
