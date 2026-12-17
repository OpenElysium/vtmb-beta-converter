"""Portable entry point. A double-click prompts for the source directory."""

import sys

from .cli import main

args = sys.argv[1:]
if not args or args == ["--up"]:
    value = input("Drop a prototype folder here, then press Enter: ").strip().strip('"')
    if not value:
        raise SystemExit(2)
    args.append(value)
raise SystemExit(main(args))
