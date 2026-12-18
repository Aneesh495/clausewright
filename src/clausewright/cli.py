"""Command-line entry point shared with the local workbench."""
import argparse
from importlib.resources import files
import json
from pathlib import Path
import sys

from pydantic import ValidationError

from .compiler import Compiler
from .ir import redline
from .model import DraftError, MAX_INPUT, load_case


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
    args = parser.parse_args(argv)
    try:
        if args.action == "example":
            emit(example().model_dump(mode="json"))
        elif args.action == "compile":
            emit(Compiler().compile(read_case(args.case), unavailable=frozenset(args.unavailable)).export())
        elif args.action == "redline":
            compiler = Compiler()
            emit(redline(compiler.compile(read_case(args.before)), compiler.compile(read_case(args.after))))
    except ValidationError as error:
        print(json.dumps({"code": "invalid-schema", "fields": error.errors(
            include_input=False, include_context=False, include_url=False)}), file=sys.stderr)
        return 2
    except (DraftError, OSError) as error:
        print(json.dumps({"code": getattr(error, "code", "io-error"), "message": str(error)}), file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
