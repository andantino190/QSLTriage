import argparse


def _apply_stub() -> None:
    print("Unimplemented")


def main() -> None:
    parser = argparse.ArgumentParser(prog="qsltriage")
    commands = parser.add_subparsers(dest="command")
    apply_parser = commands.add_parser(
        "apply", help="Apply human-approved candidates (not implemented yet)"
    )
    apply_parser.set_defaults(handler=_apply_stub)

    args = parser.parse_args()
    if not hasattr(args, "handler"):
        parser.print_help()
        return

    args.handler()
