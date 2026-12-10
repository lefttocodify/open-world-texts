"""Check commit messages against the project's rules.

Style kit 1: the same file in every Open World Laws repository.

Two ways to run it:

    python tools/lint/commit_msg.py <file>          one message, as a commit-msg hook
    python tools/lint/commit_msg.py --range A..B    every commit in a range, in CI

The rules are written out in docs/style.md.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

TYPES = (
    "feat",
    "fix",
    "docs",
    "style",
    "refactor",
    "perf",
    "test",
    "build",
    "ci",
    "chore",
    "revert",
)
SUBJECT_MAX = 72
BODY_MAX = 72

SUBJECT = re.compile(
    r"^(?P<type>[a-z]+)"
    r"(\((?P<scope>[A-Za-z0-9][A-Za-z0-9:._/-]*)\))?"
    r"(?P<breaking>!)?"
    r": (?P<text>\S.*)$"
)
TRAILER = re.compile(r"^[A-Za-z][A-Za-z-]*: \S")
SIGN_OFF = re.compile(r"^Signed-off-by: \S.* <[^<>@\s]+@[^<>@\s]+>$")
UNFINISHED = re.compile(r"^(fixup!|squash!|amend!|wip\b)", re.IGNORECASE)
SCISSORS = "# ------------------------ >8 ------------------------"


def message_lines(text: str) -> list[str]:
    """Return the lines git keeps: no comments, nothing below the scissors line."""
    lines: list[str] = []
    for line in text.splitlines():
        if line == SCISSORS:
            break
        if line.startswith("#"):
            continue
        lines.append(line.rstrip())
    while lines and not lines[-1]:
        lines.pop()
    return lines


def check_subject(subject: str) -> list[str]:
    """Return what is wrong with the first line of a message."""
    if UNFINISHED.match(subject):
        return ["the subject marks unfinished work; fold it into the commit it fixes"]
    match = SUBJECT.match(subject)
    if match is None:
        return ["the subject is not of the form 'type(scope): summary' or 'type: summary'"]
    problems: list[str] = []
    if match["type"] not in TYPES:
        problems.append(f"unknown type '{match['type']}'; use one of: {', '.join(TYPES)}")
    if len(subject) > SUBJECT_MAX:
        problems.append(f"the subject is {len(subject)} characters; the limit is {SUBJECT_MAX}")
    if match["text"].endswith("."):
        problems.append("the subject ends with a full stop")
    return problems


def check_body(body: list[str]) -> list[str]:
    """Return what is wrong with the lines after the subject."""
    problems: list[str] = []
    if body and body[0]:
        problems.append("the second line is not blank")
    for number, line in enumerate(body, start=2):
        exempt = "://" in line or line.startswith(("    ", "\t", ">")) or TRAILER.match(line)
        if len(line) > BODY_MAX and not exempt:
            problems.append(f"line {number} is {len(line)} characters; wrap the body at {BODY_MAX}")
    if not any(SIGN_OFF.match(line) for line in body):
        problems.append("no 'Signed-off-by: Name <email>' line; commit with 'git commit -s'")
    return problems


def check_message(text: str) -> list[str]:
    """Return every problem found in one commit message."""
    lines = message_lines(text)
    if not lines or not lines[0]:
        return ["the message is empty"]
    return check_subject(lines[0]) + check_body(lines[1:])


def git(*arguments: str) -> str:
    """Run git and return what it prints."""
    return subprocess.run(
        ["git", *arguments], check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout


def check_range(revisions: str) -> int:
    """Check every commit in a range and return the number of commits with problems."""
    failed = 0
    for commit in git("rev-list", "--reverse", revisions).split():
        problems: list[str] = []
        if len(git("rev-list", "--parents", "-n", "1", commit).split()) > 2:  # noqa: PLR2004
            problems.append("a merge commit; rebase the branch instead of merging into it")
        else:
            problems = check_message(git("log", "-n", "1", "--format=%B", commit))
        if problems:
            failed += 1
            subject = git("log", "-n", "1", "--format=%s", commit).strip()
            print(f"{commit[:12]} {subject}")
            for problem in problems:
                print(f"  - {problem}")
    return failed


def main(argv: list[str] | None = None) -> int:
    """Run the check and return the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", nargs="?", type=Path, help="a file holding one commit message")
    parser.add_argument("--range", dest="revisions", help="a git revision range, such as A..B")
    arguments = parser.parse_args(argv)
    if (arguments.file is None) == (arguments.revisions is None):
        parser.error("give either a message file or --range")
    if arguments.revisions is not None:
        return 1 if check_range(arguments.revisions) else 0
    problems = check_message(arguments.file.read_text(encoding="utf-8"))
    for problem in problems:
        print(f"commit message: {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
