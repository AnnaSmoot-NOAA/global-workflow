#!/usr/bin/env python
"""
Write the environment variables added or changed between two `env -0` snapshots as YAML.
"""

import argparse
import sys
from pathlib import Path

import yaml

# Bash bookkeeping that changes between snapshots but is not configuration.
IGNORE = {"_", "OLDPWD", "PWD", "SHLVL"}


def read_env(path: Path) -> dict[str, str]:
    entries = path.read_bytes().split(b"\0")
    return dict(e.decode().split("=", 1) for e in entries if e)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--header", action="append", default=[], help="Comment line for output")
    args = parser.parse_args()
    before, after = read_env(args.before), read_env(args.after)
    changed = {
        k: v for k, v in sorted(after.items()) if k not in IGNORE and before.get(k) != v
    }
    removed = sorted(set(before) - set(after) - IGNORE)
    if removed:
        sys.exit(f"Variables unexpectedly unset by config: {removed}")
    for line in args.header:
        print(f"# {line}")
    yaml.safe_dump(changed, sys.stdout, default_flow_style=False, sort_keys=True)


if __name__ == "__main__":
    main()
