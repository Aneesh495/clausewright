"""Command-line entry point shared with the local workbench."""
import argparse
from importlib.resources import files
from getpass import getpass
import json
from pathlib import Path
import sys

from pydantic import ValidationError

from .compiler import Compiler
from .ir import redline
from .model import DraftError, MAX_INPUT, load_case, load_json


def read_case(path):
    with Path(path).open("rb") as handle:
        return load_case(handle.read(MAX_INPUT + 1))


def example():
    return load_case(files("clausewright").joinpath("data", "roommates.json").read_bytes())


def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="clausewright")
    commands = parser.add_subparsers(required=True, dest="action")
    commands.add_parser("example", help="Print the synthetic roommate example")
    compile_command = commands.add_parser("compile", help="Compile input JSON to the draft IR")
    compile_command.add_argument("case")
    compile_command.add_argument("--unavailable", action="append", default=[])
    diff = commands.add_parser("redline", help="Compare two cases by stable clause ID")
    diff.add_argument("before")
    diff.add_argument("after")
    start = commands.add_parser("serve", help="Start the local editing workspace")
    start.add_argument("--port", type=int, default=8765)
    start.add_argument("--vault", type=Path)
    export = commands.add_parser("export", help="Render and stage DOCX, PDF and JSON")
    export.add_argument("case")
    export.add_argument("directory", type=Path)
    intake = commands.add_parser("intake", help="Propose facts from a short description")
    intake.add_argument("description")
    vault = commands.add_parser("vault", help="Operate an encrypted local vault")
    vault.add_argument("path", type=Path)
    history = vault.add_subparsers(dest="operation", required=True)
    history.add_parser("create")
    history.add_parser("rotate")
    prepare = history.add_parser("prepare", help="Prepare a draft and acknowledgment receipt template")
    prepare.add_argument("case")
    prepare.add_argument("--expected")
    prepare.add_argument("--amendment", type=Path)
    save = history.add_parser("save")
    save.add_argument("case")
    save.add_argument("--expected")
    save.add_argument("--amendment", type=Path)
    save.add_argument("--receipts", type=Path)
    read = history.add_parser("read")
    read.add_argument("document_id")
    read.add_argument("--revision")
    delete = history.add_parser("delete")
    delete.add_argument("document_id")
    delete.add_argument("--expected", required=True)
    demo = commands.add_parser("demo", help="Run the synthetic roommate amendment")
    demo.add_argument("directory", type=Path)
    acceptance = commands.add_parser("acceptance", help="Capture synthetic evidence")
    acceptance.add_argument("directory", type=Path)
    acceptance.add_argument("--source", required=True)
    verify = commands.add_parser("verify", help="Verify an acceptance evidence directory")
    verify.add_argument("directory", type=Path)
    verify.add_argument("--source", required=True)
    review = commands.add_parser("review-check", help="Verify a detached finding against the reviewer roster")
    review.add_argument("packet", type=Path)
    review.add_argument("attestation", type=Path)
    review.add_argument("roster", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "example":
            emit(example().confirmed_data())
        elif args.action == "compile":
            emit(Compiler().compile(read_case(args.case), unavailable=frozenset(args.unavailable)).export())
        elif args.action == "serve":
            from .web import serve
            if not 0 <= args.port <= 65535:
                raise DraftError("invalid-port", "Use a port between 0 and 65535.")
            serve(args.port, args.vault)
        elif args.action == "export":
            from .export import export_bundle
            emit(export_bundle(Compiler().compile(read_case(args.case)).export(), args.directory))
        elif args.action == "intake":
            from .intake import propose
            emit(propose(args.description))
        elif args.action == "demo":
            from .demo import run_demo
            emit(run_demo(args.directory))
        elif args.action == "acceptance":
            from .evidence import capture
            emit(capture(args.directory, args.source))
        elif args.action == "verify":
            from .evidence import verify
            emit(verify(args.directory, args.source))
        elif args.action == "review-check":
            from .evidence import json_file
            from .review import check_attestation
            emit(check_attestation(json_file(args.packet), load_json(read_bounded(args.attestation)),
                                   load_json(read_bounded(args.roster))))
        elif args.action == "vault":
            operate_vault(args)
        elif args.action == "redline":
            compiler = Compiler()
            emit(redline(compiler.compile(read_case(args.before)), compiler.compile(read_case(args.after))))
    except ValidationError as error:
        print(json.dumps({"code": "invalid-schema", "fields": error.errors(
            include_input=False, include_context=False, include_url=False)}), file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 1
    except EOFError:
        print(json.dumps({"code": "passphrase-input", "message": "Passphrase input ended before a passphrase was read"}), file=sys.stderr)
        return 2
    except (DraftError, OSError) as error:
        print(json.dumps({"code": getattr(error, "code", "io-error"), "message": str(error)}), file=sys.stderr)
        return 2
    return 0



def operate_vault(args):
    from pydantic import TypeAdapter
    from .revision import Amendment, Receipt
    from .vault import Vault

    vault = Vault(args.path)
    secret = getpass("Vault passphrase: ")
    if args.operation == "create":
        vault.create(secret)
        emit({"status": "created"})
    elif args.operation == "rotate":
        vault.rotate(secret, getpass("Replacement passphrase: "))
        emit({"status": "rotated"})
    elif args.operation == "read":
        emit(vault.read(secret, args.document_id, args.revision).model_dump(mode="json"))
    elif args.operation == "delete":
        vault.delete(secret, args.document_id, args.expected)
        emit({"status": "deleted"})
    else:
        amendment = Amendment.model_validate_json(read_bounded(args.amendment)) if args.amendment else None
        if args.operation == "prepare":
            emit(vault.prepare(secret, read_case(args.case), args.expected, amendment))
            return
        receipts = TypeAdapter(tuple[Receipt, ...]).validate_json(read_bounded(args.receipts)) if args.receipts else ()
        emit(vault.save(secret, read_case(args.case), args.expected, amendment, receipts).model_dump(mode="json"))


def read_bounded(path):
    with path.open("rb") as handle:
        data = handle.read(MAX_INPUT + 1)
    if len(data) > MAX_INPUT:
        raise DraftError("input-limit", "Input exceeds 256 KiB")
    return data


if __name__ == "__main__":
    raise SystemExit(main())
