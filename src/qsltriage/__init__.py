import argparse
import getpass
import sys
from pathlib import Path

from . import check, fetch


def _apply_stub(args: argparse.Namespace) -> None:
    print("Unimplemented")


def _fetch(args: argparse.Namespace) -> None:
    password = getpass.getpass("eQSL password: ")
    result = fetch.fetch_and_save(
        args.username,
        password,
        qth_nickname=args.qth_nickname,
        received_since=args.received_since,
        output_dir=args.output_dir,
    )
    if result.empty:
        print("No unconfirmed eQSL entries were found.")
        return
    print(f"Saved {result.records} record(s): {result.adif_path} and {result.csv_path}")
    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)


def _check(args: argparse.Namespace) -> None:
    result = check.run_check(args.inbox, args.config, args.output_dir)
    print(f"Saved {result.candidates} candidate(s): {result.candidate_path}")
    if result.adif_path is not None:
        print(f"Saved matched ADIF records: {result.adif_path}")
    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)


def _received_since(value: str) -> str:
    try:
        fetch._validate_received_since(value)
    except fetch.FetchError as error:
        raise argparse.ArgumentTypeError(str(error)) from None
    return value


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="qsltriage")
    commands = parser.add_subparsers(dest="command")
    fetch_parser = commands.add_parser(
        "fetch", help="Download unconfirmed eQSL Inbox records"
    )
    fetch_parser.add_argument("username", help="eQSL callsign or username")
    fetch_parser.add_argument("--qth-nickname", help="Optional eQSL QTH profile")
    fetch_parser.add_argument(
        "--received-since",
        type=_received_since,
        metavar="YYYYMMDD",
        help="Only request records received on or after this date",
    )
    fetch_parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for new ADIF and CSV files (default: output)",
    )
    fetch_parser.set_defaults(handler=_fetch)

    check_parser = commands.add_parser(
        "check", help="Compare an Inbox ADIF with configured WSJT-X/JTDX ADIF logs"
    )
    check_parser.add_argument("inbox", type=Path, help="Fetched Inbox ADIF file")
    check_parser.add_argument(
        "--config",
        type=Path,
        default=Path("config.yaml"),
        help="YAML log-source configuration (default: config.yaml)",
    )
    check_parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for new candidate JSON and matched ADIF files (default: output)",
    )
    check_parser.set_defaults(handler=_check)

    apply_parser = commands.add_parser(
        "apply", help="Apply human-approved candidates (not implemented yet)"
    )
    apply_parser.set_defaults(handler=_apply_stub)

    args = parser.parse_args(argv)
    if not hasattr(args, "handler"):
        parser.print_help()
        return

    try:
        args.handler(args)
    except (check.CheckError, fetch.FetchError) as error:
        print(f"qsltriage: {error}", file=sys.stderr)
        raise SystemExit(1) from None
