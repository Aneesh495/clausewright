# Data contracts

## Input and draft

A `Case` has schema version 2 and one document ID. Enter one supported template, context, jurisdiction, original effective date, and its typed section. A stable party ID links roster periods, shares and receipts. Party roles depend on the template. Invalid structure returns `invalid-schema`. A valid case with missing facts produces issue records. The v1 conversion maps `as_of` to `effective` when exactly one is present. Case JSON and draft JSON are distinct document formats.

Cents are nonnegative integers up to 100,000,000. Occupancy and billing dates are half-open civil dates. Billing spans one to 366 days. Calendar days apply to payment and return periods. The three state packs use local civil dates. Court deadlines, business days, time zones and holidays require separate handling. Weights are integers from 1 to 1000. Each person's intervals must be disjoint. The compiler rejects any uncovered bill day. Equal fractional remainder ties use the stable party ID.

An observation stores a fact path, competing value, origin and status. An open competing value with a different type or value blocks clauses that use that fact. A dismissed observation requires a written reason. The draft IR preserves stable clause IDs, dependencies, confirmed fact values and source IDs. Manually edited clauses carry an edit flag and a review issue. Removing the edit restores generated terms. A confirmed description excerpt stores the extracted value, heuristic confidence, original text SHA-256, and a half-open Unicode code-point span. Changes to the confirmed value invalidate its excerpt in compiled lineage. The case stores the excerpt while the original description stays local to the editor unless saved separately.

Pack payloads bind the versioned source registry with a SHA-256 digest and an Ed25519 signature. Each source records its ID, scope, URL, observation date and revision description. The pack interval describes preview selection. Source effective dates are null when no qualified effective-date assessment exists. A raw HTTP SHA-256 records fetched bytes where available. A web-observed entry records a failed raw fetch with its observation date. The digest and signing key authenticate the stored catalog as shipped. Legal approval requires a separate qualified review.

## Saved revisions and data privacy

Encrypted history stores version 1 snapshots over the case, generated draft, optional amendment, receipt set and parent hash. Later revisions link to the exact prior identity. An amendment records an effective date, terms summary and prior acknowledged snapshot. A pending amendment retains its base and date when edited. Each receipt identifies the party, exact draft revision, optional amendment digest, capture timestamp, declared consent and external or synthetic origin. The CLI records evidence supplied by the operator. An exact receipt set remains immutable once it has been saved. The browser and CLI can prepare a read-only packet with the exact draft, amendment digest and affected parties. The operator supplies the reference and timestamp for each record. Provider integrations and legal validity determinations remain outside the preview.

The vault wraps a random root key using scrypt and AES-GCM. Each document gets a random encryption key. Deterministic HMAC indexes conceal document IDs and revision hashes in SQLite metadata. AES-GCM authenticates each stored payload against its document and revision indexes. Root key rewrapping revokes the previous passphrase for the current vault. Old backups can still open with the credentials from when they were copied. Deletion removes all current SQLite revisions and the wrapped document key. Filesystem backups, snapshots, export files and printed copies require separate handling. The format leaks record counts and approximate sizes. Browser facts and passphrases exist in process memory while being used.

## Bounds

| Limit | Value |
| --- | --- |
| Individual request / JSON case | 256 KiB |
| Extracted description | 4,000 characters, 24 proposals |
| Parties / periods / observations / attachment references | 12 / 48 / 48 / 12 |
| Compiler cache | Clears at more than 1,024 entries |
| Vault | 8,192 SQLite pages, 128 documents and 512 revisions per document |
| Encrypted revision payload | 1 MiB |
| Loopback | 8 handlers, 6-second socket timeout |
| Acceptance evidence | 24 MiB, at most 64 payload files |
| PDF evidence verification | 100 pages maximum |

The bundled PDF font supports a limited set of scripts. An unsupported glyph produces `pdf-glyph`. Unicode text can still be downloaded individually as DOCX or JSON. The three-format CLI export stages every file before renaming the directory into place. A failed render removes the staged set.
