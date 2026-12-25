"""Check the text mirror, and write its manifest.

    python tools/mirror check                 check the snapshots and the manifest
    python tools/mirror check --base main     also check that each commit since
                                              main only adds snapshots and entries
    python tools/mirror manifest              write the manifest

CI runs the same commands. The rules are in schemas/README.md.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import append_only
import gitrepo
import licences
import manifest_files
import snapshots
import takedowns

ROOT = Path(__file__).resolve().parents[2]


def _gather(root: Path) -> tuple[dict[str, bytes], list[str]]:
    """Check every input of the manifest and build it."""
    paths = gitrepo.files(root)
    listed, problems = takedowns.load(root, paths)
    days = {path: takedown.date for path, takedown in listed.items()}
    checked, found = snapshots.check_all(root, paths, days)
    problems += found
    try:
        accepted = licences.load(root)
    except licences.LicenceError as error:
        return {}, [*problems, str(error)]
    norms, found = manifest_files.read_norm_entries(root, paths, accepted)
    problems += found
    problems += manifest_files.first_published_problems(checked, norms)
    fetched = manifest_files.raw_copies(checked, norms)
    captures, found = manifest_files.read_capture_entries(root, paths, fetched)
    problems += found
    cuts, found = manifest_files.read_cut_entries(root, paths, norms)
    problems += found
    problems += manifest_files.first_publication_entry_problems(checked, norms, cuts)
    notes, found = manifest_files.read_note_entries(root, paths, checked, norms, listed)
    problems += found
    if problems:
        return {}, problems
    entries = manifest_files.Entries(norms, captures, cuts, notes)
    built = manifest_files.build(checked, entries, accepted)
    problems += manifest_files.self_check(root, built)
    print(
        f"{len(checked)} snapshot files, {len(norms)} norm entries, "
        f"{len(captures)} capture entries, {len(cuts)} cut entries and "
        f"{len(notes)} note entries "
        f"in {sum(1 for path in built if path.count('/') == 1)} jurisdictions"
    )
    return built, problems


def check(root: Path, base: str | None, head: str) -> int:
    """Run every check and return the exit status."""
    built, problems = _gather(root)
    if built:
        problems += manifest_files.compare(root, built, gitrepo.files(root))
    if base is not None and set(base) == {"0"}:
        # git and GitHub name the commit before a branch's first push with zeros.
        print("the base is the null commit, so there is no earlier commit to compare with")
        base = None
    if base is not None:
        problems += append_only.check_range(root, base, head)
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
    checking = commands.add_parser("check", help="check the snapshots and the manifest")
    checking.add_argument(
        "--base", help="also check each commit after this one, up to --head, only adds"
    )
    checking.add_argument("--head", default="HEAD", help="the last commit to check (HEAD)")
    commands.add_parser("manifest", help="write the manifest from the snapshots and entries")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "check":
            return check(root, arguments.base, arguments.head)
        return write_manifest(root)
    except gitrepo.GitError as error:
        print(error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
