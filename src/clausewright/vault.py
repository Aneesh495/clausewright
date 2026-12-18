"""Local encrypted revision storage with transactional updates and key revocation."""
from contextlib import contextmanager
import hmac
import os
from pathlib import Path
import sqlite3

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .compiler import Compiler
from .model import Case, DraftError, canonical
from .revision import Amendment, Receipt, Snapshot, acknowledgment_packet, snapshot


SCHEMA = 1
MAX_PAGES = 8192
MAX_REVISION = 1024 * 1024
MAX_SNAPSHOTS = 512
MAX_DOCUMENTS = 128


def _derive(secret: str, salt: bytes) -> bytes:
    if not 12 <= len(secret) <= 256:
        raise DraftError("vault-passphrase", "Use a passphrase between 12 and 256 characters")
    return Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(secret.encode())


def _seal(key: bytes, associated: bytes, data: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, associated)


def _open(key: bytes, associated: bytes, data: bytes) -> bytes:
    if len(data) < 28:
        raise DraftError("vault-integrity", "Encrypted record is truncated")
    return AESGCM(key).decrypt(data[:12], data[12:], associated)


def _index(root: bytes, domain: bytes, name: str) -> bytes:
    return hmac.digest(root, domain + name.encode(), "sha256")


class Vault:
    def __init__(self, path: Path):
        self.path = path.absolute()

    def create(self, secret: str) -> None:
        salt = os.urandom(16)
        wrapped = _seal(_derive(secret, salt), b"clausewright-root-v1", os.urandom(32))
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            descriptor = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as error:
            raise DraftError("vault-exists", "Vault already exists at this path") from error
        os.close(descriptor)
        try:
            with self._connect() as db:
                db.execute("CREATE TABLE metadata(salt BLOB NOT NULL, wrapped BLOB NOT NULL)")
                db.execute("INSERT INTO metadata VALUES (?, ?)", (salt, wrapped))
                db.execute("CREATE TABLE documents(id BLOB PRIMARY KEY, wrapped BLOB NOT NULL, head BLOB)")
                db.execute("CREATE TABLE revisions(id BLOB PRIMARY KEY, doc BLOB NOT NULL "
                           "REFERENCES documents(id) ON DELETE CASCADE, ciphertext BLOB NOT NULL)")
                db.execute("CREATE INDEX revisions_doc ON revisions(doc)")
                db.execute("PRAGMA user_version = 1")
        except BaseException:
            self.path.unlink(missing_ok=True)
            raise

    @contextmanager
    def _connect(self, *, read_only=False):
        try:
            db = sqlite3.connect(f"{self.path.as_uri()}?mode={'ro' if read_only else 'rw'}",
                                 uri=True, isolation_level=None, timeout=3)
        except sqlite3.Error as error:
            raise DraftError("vault-unavailable", "Cannot open the existing vault") from error
        try:
            db.execute("PRAGMA foreign_keys = ON")
            if not read_only:
                db.execute("PRAGMA secure_delete = ON")
                db.execute(f"PRAGMA max_page_count = {MAX_PAGES}")
            db.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
            yield db
            db.commit()
        except sqlite3.Error as error:
            db.rollback()
            code = "vault-busy" if error.sqlite_errorcode in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED} else (
                "vault-capacity" if error.sqlite_errorcode == sqlite3.SQLITE_FULL else "vault-storage"
            )
            raise DraftError(code, "The vault transaction could not be completed") from error
        finally:
            db.close()

    def _root(self, db, secret):
        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA:
            raise DraftError("vault-schema", "Vault schema is incompatible")
        record = db.execute("SELECT salt, wrapped FROM metadata LIMIT 1").fetchone()
        if not record:
            raise DraftError("vault-integrity", "Vault credential record is missing")
        salt, wrapped = record
        try:
            return _open(_derive(secret, salt), b"clausewright-root-v1", wrapped)
        except InvalidTag as error:
            raise DraftError("vault-authentication", "Passphrase or vault credential record is invalid") from error

    @staticmethod
    def _document(db, root, doc):
        row = db.execute("SELECT wrapped, head FROM documents WHERE id = ?", (doc,)).fetchone()
        if not row:
            raise DraftError("vault-document", "Document was not found")
        try:
            return _open(root, b"document:" + doc, row[0]), row[1]
        except InvalidTag as error:
            raise DraftError("vault-integrity", "Document key failed authentication") from error

    @staticmethod
    def _revision(db, doc, key, revision):
        row = db.execute("SELECT ciphertext FROM revisions WHERE id = ? AND doc = ?", (revision, doc)).fetchone()
        if not row:
            raise DraftError("vault-revision", "Revision was not found")
        try:
            plain = _open(key, b"revision:" + doc + revision, row[0])
        except InvalidTag as error:
            raise DraftError("vault-integrity", "Revision failed authentication") from error
        return Snapshot.model_validate_json(plain)

    def read(self, secret: str, document_id: str, revision_id: str | None = None) -> Snapshot:
        with self._connect(read_only=True) as db:
            root = self._root(db, secret)
            doc = _index(root, b"doc:", document_id)
            key, head = self._document(db, root, doc)
            rev = _index(root, b"rev:", revision_id) if revision_id else head
            return self._revision(db, doc, key, rev)

    def _parents(self, db, root, doc, key, expected_index):
        parent = self._revision(db, doc, key, expected_index) if expected_index else None
        base = None
        if parent and parent.amendment and not parent.receipts:
            base = self._revision(db, doc, key, _index(root, b"rev:", parent.amendment.prior_revision))
        return parent, base

    def prepare(self, secret: str, case: Case, expected: str | None = None,
                amendment: Amendment | None = None) -> dict:
        draft = Compiler().compile(case).export()
        with self._connect(read_only=True) as db:
            root = self._root(db, secret)
            doc = _index(root, b"doc:", case.document_id)
            expected_index = _index(root, b"rev:", expected) if expected else None
            record = db.execute("SELECT head FROM documents WHERE id = ?", (doc,)).fetchone()
            if (record[0] if record else None) != expected_index:
                raise DraftError("vault-stale", "The current head changed. Reload before preparing a packet.")
            if record is None:
                return acknowledgment_packet(case, draft, None, amendment, base=None)
            key, _ = self._document(db, root, doc)
            parent, base = self._parents(db, root, doc, key, expected_index)
            return acknowledgment_packet(case, draft, parent, amendment, base=base)

    def save(self, secret: str, case: Case, expected: str | None = None,
             amendment: Amendment | None = None, receipts: tuple[Receipt, ...] = ()) -> Snapshot:
        draft = Compiler().compile(case).export()
        with self._connect() as db:
            root = self._root(db, secret)
            doc = _index(root, b"doc:", case.document_id)
            head = db.execute("SELECT head FROM documents WHERE id = ?", (doc,)).fetchone()
            if not head:
                if expected is not None:
                    raise DraftError("vault-stale", "The expected document no longer exists")
                if db.execute("SELECT count(*) FROM documents").fetchone()[0] >= MAX_DOCUMENTS:
                    raise DraftError("vault-capacity", "Vault document limit reached")
                key = os.urandom(32)
                db.execute("INSERT INTO documents VALUES (?, ?, NULL)",
                           (doc, _seal(root, b"document:" + doc, key)))
            else:
                key, _ = self._document(db, root, doc)
            expected_index = _index(root, b"rev:", expected) if expected else None
            parent, base = self._parents(db, root, doc, key, expected_index)
            revision = snapshot(case, draft, parent, amendment, receipts, base=base)
            revision_index = _index(root, b"rev:", revision.id)
            current = head[0] if head else None
            if current == revision_index:
                return revision
            if current != expected_index:
                raise DraftError("vault-stale", "The current head changed. Reload before editing.")
            if db.execute("SELECT count(*) FROM revisions WHERE doc = ?", (doc,)).fetchone()[0] >= MAX_SNAPSHOTS:
                raise DraftError("vault-capacity", "This document has reached its revision limit")
            raw = canonical(revision)
            if len(raw) > MAX_REVISION:
                raise DraftError("vault-capacity", "Revision exceeds one MiB")
            db.execute("INSERT INTO revisions VALUES (?, ?, ?)",
                       (revision_index, doc, _seal(key, b"revision:" + doc + revision_index, raw)))
            db.execute("UPDATE documents SET head = ? WHERE id = ?", (revision_index, doc))
            return revision

    def delete(self, secret: str, document_id: str, expected: str) -> None:
        with self._connect() as db:
            root = self._root(db, secret)
            doc = _index(root, b"doc:", document_id)
            _, head = self._document(db, root, doc)
            if head != _index(root, b"rev:", expected):
                raise DraftError("vault-stale", "The current head changed. Reload before deleting.")
            db.execute("DELETE FROM documents WHERE id = ?", (doc,))

    def rotate(self, secret: str, replacement: str) -> None:
        if secret == replacement:
            raise DraftError("vault-passphrase", "Choose a different replacement passphrase")
        salt = os.urandom(16)
        new_key = _derive(replacement, salt)
        with self._connect() as db:
            root = self._root(db, secret)
            db.execute("UPDATE metadata SET salt = ?, wrapped = ?",
                       (salt, _seal(new_key, b"clausewright-root-v1", root)))
