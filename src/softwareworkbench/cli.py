"""Small dependency-free SoftwareWorkbench command line interface."""

from __future__ import annotations

import argparse
import json
import sys

from .capabilities import available
from .specification import normalize_prompt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="softwareworkbench")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("capabilities")
    specify = commands.add_parser("specify")
    specify.add_argument("prompt")
    args = parser.parse_args(argv)
    if args.command == "capabilities":
        print(json.dumps(available(), sort_keys=True))
        return 0
    if args.command == "specify":
        print(normalize_prompt(args.prompt).render())
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())

