"""Check the text mirror, and write its manifest.

    python tools/mirror check       check the snapshots and the manifest
    python tools/mirror manifest    write the manifest

CI runs the same commands. The rules are in schemas/README.md.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import gitrepo
import licences
import manifest_files
import snapshots

ROOT = Path(__file__).resolve().parents[2]


def _gather(root: Path) -> tuple[dict[str, bytes], list[str]]:
    """Check every input of the manifest and build it."""
    paths = gitrepo.files(root)
    checked, problems = snapshots.check_all(root, paths)
    try:
        accepted = licences.load(root)
    except licences.LicenceError as error:
        return {}, [*problems, str(error)]
    norms, found = manifest_files.read_norm_entries(root, paths, accepted)
    problems += found
    if problems:
        return {}, problems
    built = manifest_files.build(checked, norms, accepted)
    problems += manifest_files.self_check(root, built)
    print(
        f"{len(checked)} snapshot files and {len(norms)} norm entries "
        f"in {sum(1 for path in built if path.count('/') == 1)} jurisdictions"
    )
    return built, problems


def check(root: Path) -> int:
    """Run every check and return the exit status."""
    built, problems = _gather(root)
    if built:
        problems += manifest_files.compare(root, built, gitrepo.files(root))
    for problem in problems:
        print(problem)
    print(f"{len(problems)} problems" if problems else "no problems")
    return 1 if problems else 0


def write_manifest(root: Path) -> int:
    """Write the manifest and return the exit status."""
    built, problems = _gather(root)
    if problems:
        for problem in problems:
            print(problem)
        print("the manifest was not written")
        return 1
    for done in manifest_files.write(root, built, gitrepo.files(root)):
        print(done)
    print("the manifest is up to date")
    return 0


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    """Run a command and return the exit status."""
    parser = argparse.ArgumentParser(
        prog="python tools/mirror", description=__doc__.splitlines()[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="check the snapshots and the manifest")
    commands.add_parser("manifest", help="write the manifest from the snapshots and norm entries")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "check":
            return check(root)
        return write_manifest(root)
    except gitrepo.GitError as error:
        print(error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
