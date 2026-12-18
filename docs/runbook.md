# Operator runbook

## Start and recover

Run `make bootstrap` with the pinned interpreter and uv. Use `make serve` for loopback access with the vault path set to `build/vault.sqlite`. In the **Vault** dialog, create the vault explicitly before saving. Use a passphrase unique to that vault. After restarting, enter the document ID and passphrase, then select **Read case**. The CLI accepts an exact revision digest through `--revision`. Vault secrets are prompted for by the CLI. The browser keeps drafts in page memory until the user saves or downloads them.

The browser reports stale edits if the vault head has advanced. Reload the head and compare your edits with the current case. Retry an interrupted save with the same expected parent and contents. An identical successful retry returns the existing revision. A wrong passphrase or failed authentication leaves the current snapshot untouched. If the vault path has a schema mismatch, preserve the database and restore a compatible version. Use `vault rotate` to replace its passphrase and use `vault delete --expected SNAPSHOT` to delete the document key and history from that vault.

Use `--unavailable SOURCE_ID` with `clausewright compile` to reproduce the loss of a source. Valid fact-dependent clauses can still appear in draft form, and the missing reference is called out. Source availability is an offline catalog decision with an operator override. The application fetches no official pages during drafting. For lease changes, employment, real estate or regulated contexts, the preview produces issue spotting and suppresses the substantive template clauses.

## Review and release

The catalog ships with a pinned publisher key. Rebuilding a pack requires a new version, a sealed source registry and the current trusted publisher key or an explicit key transition. Keep private signing keys outside the checkout. The bundled preview key signed only its catalog. Legal review requires an authorized roster with separately verified credentials. A detached finding binds the packet, examples and reviewer key. The preview exposes the findings verifier and continues to mark every pack unreviewed.

Build from a clean source commit with `make release`. The release workflow accepts preview tags, runs the tests and synthetic capture, installs the wheel into an isolated environment, and runs Chrome against the installed workbench. The workflow checks uploaded draft asset hashes before publication. Download `SOURCE_COMMIT`, `SHA256SUMS`, the wheel, `requirements.txt` and the evidence archive from the release. Verify the complete SHA-256 list. Extract evidence into an empty directory, then run `clausewright verify evidence --source SHA` with the installed wheel. This verifies captured content and the packaged template inputs. A stable release requires qualified findings and all mandatory gates.

## Measurement

The capture timer uses monotonic wall time across synthetic fixture compilation, demo exports, vault exercise and review packet creation. Verification time is separate. The 255 cases cover 17 scenarios for each of 15 template and state pairs. The status codes and document contents are validated separately from the hash manifest. The tests capture cursor-based concurrent saves, an expired pack, bad signatures, a rollback on a PDF font error, old-passphrase rejection, and snapshot identity checks. The browser report records its engine and the observed checks.

File storage is bounded by request and evidence limits, SQLite page limits and cleanup of release scratch directories. Compiler cost for utilities is at most 366 scans of 48 occupancy records per draft. The oracle instead partitions the statement at every roster boundary. Its agreement on synthetic cases measures arithmetic fidelity for those inputs. The campaign does not include long-duration soak, performance on customer data, accessibility certification, or document rendering compatibility across every office suite.
