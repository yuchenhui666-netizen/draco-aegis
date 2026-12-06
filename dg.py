"""Command-line entry point for the DracoAegis reliability module."""

import argparse
import json
import sys
from pathlib import Path

from reliability import GuardError, MAX_FILE_BYTES, Reliability, VERSION, read_regular


EXIT_CODES = {
    "invalid_argument": 2,
    "conflict": 3,
    "busy": 3,
    "untracked": 4,
    "unsafe_path": 4,
    "wrong_target": 4,
    "unsafe_target_mode": 4,
    "unsupported_metadata": 4,
    "integrity_error": 5,
    "outcome_unknown": 6,
    "audit_pending": 6,
}


def parser_for_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--root", required=True, type=Path, help="Trusted, existing workspace directory.")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Register existing workspace-relative file paths exactly once.")
    init.add_argument("paths", nargs="+", metavar="PATH")
    for name, description in (
        ("check", "Hash a tracked file and optionally check an expected SHA-256."),
        ("archive", "Seal the current bytes and record them for later restore."),
        ("preview", "Review proposed content against an expected current version."),
        ("write", "Seal the old bytes, then replace the file with supplied bytes."),
        ("restore", "Seal the current bytes, then restore one archived version of the same file."),
        ("history", "List audit records, optionally filtered by tracked path."),
    ):
        child = commands.add_parser(name, help=description)
        child.add_argument("path", nargs="?" if name == "history" else None, metavar="PATH")
        if name != "history":
            child.add_argument("--expect", required=name != "check", metavar="SHA256")
        if name in ("preview", "write"):
            child.add_argument("--from", required=True, dest="source", metavar="FILE_OR_-",
                               help="Read exact bytes from an ordinary local file or from binary stdin (-).")
        if name == "write":
            child.add_argument("--expect-new", metavar="SHA256", help="Require the exact reviewed replacement bytes.")
        if name == "restore":
            child.add_argument("--id", required=True, metavar="OPERATION_ID")
            child.add_argument("--preview", action="store_true")
    inspect = commands.add_parser("inspect", help="Compare current content to one operation's recorded versions.")
    inspect.add_argument("--id", required=True, metavar="OPERATION_ID")
    verify = commands.add_parser("verify-archive", help="Verify one operation or all archive records and objects.")
    verify.add_argument("--id", metavar="OPERATION_ID")
    return parser


def dispatch(args):
    guard = Reliability(args.root)
    if args.command == "init":
        return guard.initialize(args.paths)
    if args.command == "history":
        return {"operations": guard.history(args.path)}
    if args.command == "inspect":
        return guard.inspect(args.id)
    if args.command == "verify-archive":
        return guard.verify_archive(args.id)
    if args.command == "restore":
        return guard.restore(args.path, args.id, args.expect, preview=args.preview)
    if args.command == "check":
        return guard.check(args.path, args.expect)
    if args.command == "archive":
        return guard.archive(args.path, args.expect)
    contents = (sys.stdin.buffer.read(MAX_FILE_BYTES + 1) if args.source == "-"
                else read_regular(Path(args.source)).contents)
    if args.command == "preview":
        return guard.preview(args.path, args.expect, contents)
    return guard.write(args.path, args.expect, contents, expected_new=args.expect_new)


def main() -> int:
    args = parser_for_cli().parse_args()
    try:
        output = {"ok": True, "result": dispatch(args)}
        code = 0
    except GuardError as exc:
        output = {"ok": False, "error": {"code": exc.code, "message": str(exc), **exc.details}}
        code = EXIT_CODES.get(exc.code, 1)
    except OSError as exc:
        output = {"ok": False, "error": {
            "code": "not_found" if isinstance(exc, FileNotFoundError) else "filesystem_error",
            "message": str(exc),
        }}
        code = 1
    print(json.dumps(output, ensure_ascii=True, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
