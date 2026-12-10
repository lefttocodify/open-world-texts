"""Check the layout of Lean source files.

Style kit 1: the same file in every Open World Laws repository.

    python tools/lint/lean_style.py <file.lean>...

This is a check of how a file is written, not of what it proves: line length,
whitespace, a module comment, and a few words that must not appear in code.
The rules are written out in docs/style.md.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

LINE_MAX = 100
FORBIDDEN = (
    (re.compile(r"(?<![\w.'])sorry(?![\w'])"), "'sorry' leaves a proof unfinished"),
    (re.compile(r"(?<![\w.'])native_decide(?![\w'])"), "'native_decide' trusts compiled code"),
    (re.compile(r"^\s*(private\s+|protected\s+)?axiom\s"), "a new axiom"),
    (re.compile(r"set_option\s+autoImplicit\s+true"), "'autoImplicit true'"),
    (re.compile(r"set_option\s+relaxedAutoImplicit\s+true"), "'relaxedAutoImplicit true'"),
)
# What ends the current stretch of text, for each state the scanner can be in.
ENDS = {
    "code": re.compile(r"""/-|--|'"'|\""""),
    "block": re.compile(r"/-|-/"),
    "line": re.compile(r"\n"),
    "string": re.compile(r"""\\.|\"""", re.DOTALL),
}


def code_only(text: str) -> str:
    """Return the text with comments and string contents replaced by spaces.

    Line breaks are kept, so a position in the result is the same position in
    the file. Block comments nest, as they do in Lean.
    """
    out = list(text)

    def blank(start: int, end: int) -> None:
        for index in range(start, end):
            if out[index] != "\n":
                out[index] = " "

    state = "code"
    depth = 0
    start = 0
    position = 0
    while (match := ENDS[state].search(text, position)) is not None:
        found = match.group()
        position = match.end()
        if state == "code":
            start = match.start()
            if found == "/-":
                state, depth = "block", 1
            elif found == "--":
                state = "line"
            elif found == '"':
                state = "string"
            else:
                blank(start, position)
        elif state == "block":
            depth += 1 if found == "/-" else -1
            if depth == 0:
                blank(start, position)
                state = "code"
        elif state == "line":
            blank(start, match.start())
            state = "code"
        elif found == '"':
            blank(start, position)
            state = "code"
    if state != "code":
        blank(start, len(text))
    return "".join(out)


def check_file(path: Path) -> list[str]:
    """Return every problem found in one file, as 'path:line: message'."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return [f"{path}:1: the file is not UTF-8"]
    problems: list[str] = []
    if "\r" in text:
        problems.append(f"{path}:1: the file has carriage returns; use LF line endings")
    if text and not text.endswith("\n"):
        problems.append(f"{path}:1: the file does not end with a line break")
    if "/-!" not in text:
        problems.append(f"{path}:1: no module comment ('/-! ... -/') saying what the file is for")
    lines = text.split("\n")
    for number, line in enumerate(lines, start=1):
        if "\t" in line:
            problems.append(f"{path}:{number}: a tab; indent with spaces")
        if line != line.rstrip():
            problems.append(f"{path}:{number}: whitespace at the end of the line")
        if len(line) > LINE_MAX and "://" not in line:
            problems.append(f"{path}:{number}: {len(line)} characters; the limit is {LINE_MAX}")
    for number, line in enumerate(code_only(text).split("\n"), start=1):
        for pattern, what in FORBIDDEN:
            if pattern.search(line):
                problems.append(f"{path}:{number}: {what} is not allowed")
    return problems


def main(argv: list[str] | None = None) -> int:
    """Check each file named on the command line and return the exit status."""
    paths = [Path(argument) for argument in (sys.argv[1:] if argv is None else argv)]
    problems = [problem for path in paths for problem in check_file(path)]
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
