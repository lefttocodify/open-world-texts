"""Check the text mirror.

    python tools/mirror check    check the snapshot files

CI runs the same command. The rules are in schemas/README.md.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import gitrepo
import snapshots

ROOT = Path(__file__).resolve().parents[2]


def check(root: Path) -> int:
    """Check every snapshot file and return the exit status."""
    checked, problems = snapshots.check_all(root, gitrepo.files(root))
    if not problems:
        print(f"{len(checked)} snapshot files")
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problems" if problems else "no problems")
    return 1 if problems else 0


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    """Run a command and return the exit status."""
    parser = argparse.ArgumentParser(
        prog="python tools/mirror", description=__doc__.splitlines()[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="check the snapshot files")
    parser.parse_args(argv)
    try:
        return check(root)
    except gitrepo.GitError as error:
        print(error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
