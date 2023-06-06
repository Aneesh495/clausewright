"""Same-origin, loopback-only workspace API."""
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
import secrets
from threading import BoundedSemaphore
from typing import Annotated

from pydantic import Field, ValidationError

from .cli import example
from .compiler import Compiler
from .export import render
from .intake import propose
from .ir import redline
from .model import Digest, DraftError, MAX_INPUT, Record, canonical, load_case, load_json
from .packs import catalog
from .revision import Amendment, Receipt
from .vault import Vault

TYPES = {"json": "application/json", "pdf": "application/pdf",
         "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8")}


class VaultChange(Record):
    case: dict
    expected: Digest | None = None
    amendment: Amendment | None = None
    receipts: Annotated[tuple[Receipt, ...], Field(max_length=24)] = ()


def vault_record(revision):
    return {"id": revision.id, "amendment": revision.amendment.model_dump(mode="json") if revision.amendment else None,
            "receipt_count": len(revision.receipts)}


class Workspace(ThreadingHTTPServer):
    request_queue_size = 16
    daemon_threads = True

    def __init__(self, port: int, vault: Path | None):
        self.token = secrets.token_urlsafe(32)
        self.vault = Vault(vault) if vault else None
        self.slots = BoundedSemaphore(8)
        super().__init__(("127.0.0.1", port), Request)
        self.authority = f"127.0.0.1:{self.server_port}"

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, address)

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Request(BaseHTTPRequestHandler):
    server: Workspace
    server_version = "Clausewright"
    sys_version = ""

    def setup(self):
        self.request.settimeout(6)
        super().setup()

    def log_message(self, *_):
        pass

    def respond(self, status, body, kind="application/json", attachment=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()
        self.wfile.write(body)

    def json(self, value, status=HTTPStatus.OK):
        self.respond(status, canonical(value))

    def error(self, status, code, message):
        self.json({"code": code, "message": message}, status)

    def authorized_host(self):
        host = self.headers.get_all("Host") or []
        if host == [self.server.authority]:
            return True
        self.error(HTTPStatus.FORBIDDEN, "origin", "Open the printed loopback URL.")
        return False

    def do_GET(self):
        if not self.authorized_host():
            return
        if self.path in STATIC:
            name, kind = STATIC[self.path]
            content = files("clausewright").joinpath("static", name).read_bytes()
            if self.path == "/":
                content = content.replace(b"__CSRF__", self.server.token.encode())
            self.respond(HTTPStatus.OK, content, kind)
        elif self.path == "/api/example":
            self.json(example())
        elif self.path == "/api/catalog":
            self.json({"vault": self.server.vault is not None,
                       "packs": catalog().packs,
                       "sources": [r.provenance() for r in catalog().references.values()]})
        else:
            self.error(HTTPStatus.NOT_FOUND, "route", "Route was not found.")

    def do_POST(self):
        if not self.authorized_host():
            return
        origin = self.headers.get("Origin")
        if (origin != f"http://{self.server.authority}" or
                not secrets.compare_digest(self.headers.get("X-Clausewright", ""), self.server.token)):
            self.error(HTTPStatus.FORBIDDEN, "origin", "Workspace origin validation failed.")
            return
        try:
            lengths = self.headers.get_all("Content-Length") or []
            if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
                raise DraftError("length", "One exact content length is required")
            length = int(lengths[0])
            if length > MAX_INPUT or self.headers.get("Transfer-Encoding"):
                raise DraftError("input-limit", "Request exceeds the input bounds")
            if self.headers.get_content_type() != "application/json":
                raise DraftError("media-type", "Use application/json")
            body = load_json(self.rfile.read(length))
            if not isinstance(body, dict):
                raise DraftError("invalid-schema", "Request must be an object")
            self.dispatch(body)
        except ValidationError as error:
            self.json({"code": "invalid-schema", "message": "Check the listed fields.",
                       "fields": error.errors(include_input=False, include_context=False, include_url=False)},
                      HTTPStatus.UNPROCESSABLE_ENTITY)
        except (DraftError, TimeoutError, KeyError, TypeError, ValueError) as error:
            self.error(HTTPStatus.BAD_REQUEST, getattr(error, "code", "request"),
                       str(error) if isinstance(error, DraftError) else "Request was incomplete or invalid.")
        except OSError:
            self.error(HTTPStatus.INTERNAL_SERVER_ERROR, "io-error", "Local input or storage operation failed.")

    def dispatch(self, body):
        if self.path == "/api/intake":
            self.json(propose(body["description"]))
            return
        if self.path.startswith("/api/vault/"):
            self.vault(body)
            return
        if self.path not in {"/api/compile", "/api/export"}:
            self.error(HTTPStatus.NOT_FOUND, "route", "Route was not found.")
            return
        compiler = Compiler()
        before = compiler.compile(load_case(canonical(body["before"]))) if body.get("before") else None
        draft = compiler.compile(load_case(canonical(body["case"])))
        if self.path == "/api/export":
            kind = body["format"]
            self.respond(HTTPStatus.OK, render(draft.export(), kind), TYPES[kind], f"draft.{kind}")
            return
        self.json({"draft": draft.export(), "redline": redline(before, draft) if before else None,
                   "computed": draft.computed, "reused": draft.reused})

    def vault(self, body):
        vault = self.server.vault
        if vault is None:
            raise DraftError("vault-disabled", "Configure a local vault path when starting the workspace")
        secret = body["secret"]
        if not isinstance(secret, str):
            raise DraftError("vault-passphrase", "Enter a passphrase")
        action = self.path.rsplit("/", 1)[-1]
        if action == "create":
            vault.create(secret)
            self.json({"status": "created"})
        elif action in {"save", "prepare"}:
            change = VaultChange.model_validate_json(canonical({
                key: body[key] for key in VaultChange.model_fields if key in body
            }))
            case = load_case(canonical(change.case))
            if action == "prepare":
                self.json(vault.prepare(secret, case, change.expected, change.amendment))
            else:
                revision = vault.save(secret, case, change.expected, change.amendment, change.receipts)
                self.json(vault_record(revision))
        elif action == "read":
            revision = vault.read(secret, body["document_id"], body.get("revision"))
            self.json({**vault_record(revision), "case": revision.case, "can_edit": not revision.receipts})
        elif action == "delete":
            vault.delete(secret, body["document_id"], body["expected"])
            self.json({"status": "deleted"})
        elif action == "rotate":
            vault.rotate(secret, body["replacement"])
            self.json({"status": "rotated"})
        else:
            self.error(HTTPStatus.NOT_FOUND, "route", "Vault operation was not found.")


def serve(port, vault):
    with Workspace(port, vault) as workspace:
        print(f"http://{workspace.authority}", flush=True)
        try:
            workspace.serve_forever()
        except KeyboardInterrupt:
            pass
