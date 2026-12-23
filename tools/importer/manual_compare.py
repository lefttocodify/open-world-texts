# /// script
# requires-python = "==3.12.*"
# dependencies = ["pypdfium2==5.15.2"]
# ///
"""Show a person where the words of a manual import differ from those of its PDF raw copy.

    uv run --script tools/importer/manual_compare.py --store local:../evidence
        CU/goc-2019-406-ex5/articulo-1@2019-04-10.es.md

For each snapshot file given, this reads the PDF file that its raw_sha256 names
from the evidence store, finds the passage whose words are nearest to the
snapshot's, and prints every difference and the pages to read. It cuts no
provision, writes nothing, and decides nothing: a person still compares the
text with the pages. The PDF library is this script's alone, pinned here and in
manual_compare.py.lock; the import and the checks never load it. README.md says
what the comparison can and cannot show.
"""

from __future__ import annotations

import argparse
import importlib
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "store"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "text"))

import evidence
import front_matter
import normalise
import store

ROOT = Path(__file__).resolve().parents[2]
BREAK = "\ufffe"
"""What stands in a page's text for a hyphen at the end of a line, as PDFium gives it."""
BREAK_RE = re.compile(r"[\u00ad\ufffe](?:\r?\n)?|(?<=\w)-\r?\n(?=\w)")
EDGE = 15
"""How many words from a page's start or end a running head can reach."""
HEAD_COST = 0.01
"""What an extra word of a running head costs a passage, where any other difference costs 1: so
little that a head never hides the passage it stands in, and it is printed all the same."""
RARE = 20
"""A word that a PDF file holds no more often than this helps to find a passage."""
BUCKET = 25
AROUND = 8
"""How many of the PDF file's words are shown on each side of a passage."""
MARGIN = 60
"""How many words more than the snapshot has are searched on each side of a passage."""

type Read = Callable[[bytes], list[str]]
"""Gives the text of each page of a PDF file."""


class CompareError(Exception):
    """A snapshot file cannot be compared with its raw copy."""


@dataclass(frozen=True)
class Word:
    """A word of a PDF file."""

    forms: tuple[str, ...]
    """The word; or, where a hyphen ends a line inside it, the word without it and with it,
    since the file does not always say whether the hyphen belongs to the word."""
    page: int
    """The page of the file it is on, counted from 1."""
    head: bool
    """Whether it is of a running head: at one place near its page's start or end, at least a
    quarter of the other pages have the same word, or a number where it is a number."""


@dataclass(frozen=True)
class Difference:
    """Words that only one side has at a place, or that each side has otherwise."""

    snapshot: str
    pdf: str
    after: str
    """The snapshot's words right before the place."""
    page: int
    head: bool
    """Whether they are extra words of a running head of the PDF file's, and nothing else."""


@dataclass(frozen=True)
class Passage:
    """The passage of a PDF file whose words are nearest to a snapshot's."""

    first: int
    last: int
    """The pages it starts and ends on."""
    differences: tuple[Difference, ...]
    places: int
    """How many places of the file hold the snapshot's words exactly; 0 when none does."""
    before: str
    """The PDF file's words right before the passage, which show whether its start is missing."""
    after: str
    """Its words right after the passage, which show whether its end is missing."""


def read_pdf(data: bytes) -> list[str]:
    """Return the text of each page of a PDF file, as PDFium gives its text layer.

    Raises:
        CompareError: the library is not installed, or it cannot read the file.
    """
    try:
        pdfium = importlib.import_module("pypdfium2")
    except ModuleNotFoundError as error:
        message = "pypdfium2 is not installed: run this script with uv run --script"
        raise CompareError(message) from error
    try:
        document = pdfium.PdfDocument(data)
        return [page.get_textpage().get_text_range() for page in document]
    except pdfium.PdfiumError as error:
        message = f"the raw copy is not a PDF file that PDFium reads: {error}"
        raise CompareError(message) from error


def _near_ends(page: Sequence[str]) -> dict[int, tuple[int, str]]:
    """Return the words near a page's two ends, by their index, each with its place and form.

    The place is counted from the nearer end, and every number has one form.
    """
    size = len(page)
    return {
        index: (index if index < size - index else index - size, "#" if word.isdecimal() else word)
        for index, word in enumerate(page)
        if min(index, size - 1 - index) < EDGE
    }


def words_of(pages: Sequence[str]) -> list[Word]:
    """Return the words of a PDF file, page after page, in the matching form.

    Raises:
        CompareError: the file has no words, as one of scanned pages alone.
    """
    split = [normalise.match_form(BREAK_RE.sub(BREAK, text)).split() for text in pages]
    ends = [_near_ends(page) for page in split]
    often = Counter(sign for page in ends for sign in page.values())
    words: list[Word] = []
    for number, page in enumerate(split, 1):
        for index, word in enumerate(page):
            forms = (
                (word.replace(BREAK, ""), word.replace(BREAK, "-")) if BREAK in word else (word,)
            )
            sign = ends[number - 1].get(index)
            others = often[sign] - 1 if sign else 0
            words.append(Word(forms, number, others > 0 and others * 4 >= len(split) - 1))
    if not words:
        message = "the PDF file has no text layer to compare with, as when its pages are scans"
        raise CompareError(message)
    return words


def exact_places(wanted: Sequence[str], words: Sequence[Word]) -> list[int]:
    """Return every place of a PDF file where a snapshot's words stand one after the other."""
    size = len(wanted)
    return [
        start
        for start in range(len(words) - size + 1)
        if wanted[0] in words[start].forms
        and all(
            one in word.forms for one, word in zip(wanted, words[start : start + size], strict=True)
        )
    ]


def near(wanted: Sequence[str], words: Sequence[Word]) -> range | None:
    """Return the part of a PDF file to look for a snapshot's words in, or None when it has none.

    Each word that the file holds rarely points to where the snapshot would
    start, and most of them point to one place.
    """
    where: defaultdict[str, list[int]] = defaultdict(list)
    for index, word in enumerate(words):
        for form in word.forms:
            where[form].append(index)
    votes: Counter[int] = Counter()
    for index, one in enumerate(wanted):
        if len(where.get(one, ())) <= RARE:
            votes.update((place - index) // BUCKET for place in where.get(one, ()))
    if not votes:
        return None
    best = max(votes, key=lambda bucket: (votes[bucket] + votes[bucket + 1], -bucket)) * BUCKET
    start = max(0, best - MARGIN)
    return range(start, min(len(words), best + len(wanted) + len(wanted) // 4 + 2 * MARGIN))


def align(wanted: Sequence[str], words: Sequence[Word]) -> list[tuple[int | None, int | None]]:
    """Pair a snapshot's words with those of the nearest passage, with the fewest differences.

    Returns:
        A pair of indexes for each word, with None on the side that lacks it.
        What the PDF file has before and after the passage is in no pair.
    """
    row = [0.0] * (len(words) + 1)
    steps: list[bytearray] = []
    extra = [HEAD_COST if word.head else 1.0 for word in words]
    for one in wanted:
        above, row = row, [row[0] + 1]
        step = bytearray(b"u")
        for index, word in enumerate(words):
            across = above[index] + (one not in word.forms)
            left, up = row[index] + extra[index], above[index + 1] + 1
            least = min(across, left, up)
            row.append(least)
            step += b"d" if least == across else b"l" if least == left else b"u"
        steps.append(step)
    column, line = row.index(min(row)), len(wanted)
    # The last word written otherwise costs the same as the word left out: show the former.
    column += row[column + 1 : column + 2] == [row[column]]
    pairs: list[tuple[int | None, int | None]] = []
    while line:
        step_taken = steps[line - 1][column]
        in_snapshot, in_pdf = step_taken != ord("l"), step_taken != ord("u")
        line, column = line - in_snapshot, column - in_pdf
        pairs.append((line if in_snapshot else None, column if in_pdf else None))
    return pairs[::-1]


def differences(wanted: Sequence[str], words: Sequence[Word]) -> tuple[Difference, ...]:
    """Return the differences between a snapshot's words and the nearest passage, in order."""
    found: list[Difference] = []
    ours: list[int] = []
    theirs: list[int] = []
    page = words[0].page

    def close(upto: int) -> None:
        if ours or theirs:
            found.append(
                Difference(
                    " ".join(wanted[one] for one in ours),
                    " ".join(words[one].forms[-1] for one in theirs),
                    " ".join(wanted[max(0, upto - len(ours) - 5) : upto - len(ours)]),
                    words[theirs[0]].page if theirs else page,
                    not ours and all(words[one].head for one in theirs),
                )
            )
            ours.clear()
            theirs.clear()

    seen = 0
    for one, other in align(wanted, words):
        if one is not None and other is not None and wanted[one] in words[other].forms:
            close(seen)
        else:
            ours.extend([] if one is None else [one])
            theirs.extend([] if other is None else [other])
        seen += one is not None
        page = page if other is None else words[other].page
    close(seen)
    return tuple(found)


def compare(text: str, words: Sequence[Word]) -> Passage | None:
    """Compare a snapshot's text with a PDF file, or return None when no passage is near it."""
    wanted = normalise.match_form(text).split()

    def passage(first: int, last: int, found: tuple[Difference, ...], places: int) -> Passage:
        before, after = words[max(0, first - AROUND) : first], words[last + 1 : last + 1 + AROUND]
        around = (" ".join(word.forms[-1] for word in side) for side in (before, after))
        return Passage(words[first].page, words[last].page, found, places, *around)

    places = exact_places(wanted, words)
    if places:
        return passage(places[0], places[0] + len(wanted) - 1, (), len(places))
    part = near(wanted, words)
    if part is None:
        return None
    window = words[part.start : part.stop]
    paired = [other for _, other in align(wanted, window) if other is not None]
    if not paired:
        return None
    found = differences(wanted, window)
    return passage(part.start + paired[0], part.start + paired[-1], found, 0)


def report(name: str, passage: Passage | None) -> list[str]:
    """Say what the comparison of one snapshot found, in lines of text."""
    if passage is None:
        return [f"{name}: NOT FOUND: no passage of the PDF file is near these words"]
    pages = f"page {passage.first}"
    if passage.last != passage.first:
        pages = f"pages {passage.first} to {passage.last}"
    real = sum(not one.head for one in passage.differences)
    said = "same words but for running heads" if passage.differences else "same words"
    if real:
        said = f"DIFFERS in {real} place{'s' * (real != 1)}"
    often = f"; the same words stand in {passage.places} places" if passage.places > 1 else ""
    lines = [
        f"{name}: {said}, {pages}{often}",
        f"  the PDF before it: {passage.before or '(nothing)'}",
        f"  the PDF after it:  {passage.after or '(nothing)'}",
    ]
    for one in passage.differences:
        if one.head:
            lines.append(f"  page {one.page}, the PDF also has the running head: {one.pdf}")
        else:
            lines.append(f"  page {one.page}, after «{one.after}»:")
            lines.append(f"    snapshot: {one.snapshot or '(nothing)'}")
            lines.append(f"    PDF:      {one.pdf or '(nothing)'}")
    return lines


def read_snapshot(path: Path) -> tuple[str, str]:
    """Return the text of a snapshot file, which a marker has none of, and its raw copy's SHA-256.

    Raises:
        CompareError: the file is no snapshot of a manual import with a raw copy.
    """
    try:
        parts = front_matter.split(path.read_bytes())
        fields, problems = front_matter.parse(parts.front_matter)
        text = parts.text.decode("utf-8")
    except (OSError, ValueError) as error:
        message = f"{path}: {error}"
        raise CompareError(message) from error
    raw_sha256 = fields.get("raw_sha256")
    if problems or fields.get("verification") != "manual" or not isinstance(raw_sha256, str):
        why = problems[0] if problems else "not a manual import with a raw copy"
        message = f"{path}: {why}"
        raise CompareError(message)
    return text, raw_sha256


def run(paths: Sequence[Path], held: store.Store, read: Read) -> tuple[list[str], bool]:
    """Compare snapshot files with their raw copies.

    Args:
        paths: the snapshot files.
        held: the evidence store, which holds their raw copies.
        read: gives the text of each page of a PDF file.

    Returns:
        The report, and whether every snapshot has the PDF file's words, but
        for its running heads.

    Raises:
        CompareError: a file cannot be compared.
        store.StoreError: the store does not give a raw copy.
    """
    files: dict[str, list[Word]] = {}
    lines: list[str] = []
    counts = Counter[str]()
    for path in paths:
        text, raw_sha256 = read_snapshot(path)
        if not text:
            lines.append(f"{path.as_posix()}: holds no text, as a marker or a text taken down")
            counts["no text"] += 1
            continue
        if raw_sha256 not in files:
            files[raw_sha256] = words_of(read(held.get(raw_sha256)))
        passage = compare(text, files[raw_sha256])
        lines += report(path.as_posix(), passage)
        if passage is None or any(not one.head for one in passage.differences):
            counts["to settle on the page"] += 1
        else:
            counts["heads" if passage.differences else "same words"] += 1
    lines.append(
        f"{len(paths) - counts['no text']} compared: {counts['same words']} with the same words, "
        f"{counts['heads']} but for running heads, "
        f"{counts['to settle on the page']} to settle on the page"
    )
    lines.append(
        "This compares words in their order. Whether a text starts and ends where it should, "
        "and its paragraphs, are to be read on the pages."
    )
    return lines, not counts["to settle on the page"]


def main(
    argv: list[str] | None = None, environ: Mapping[str, str] = os.environ, read: Read = read_pdf
) -> int:
    """Run the command: 0 when no words differ, 1 when some do, 2 when it cannot compare."""
    parser = argparse.ArgumentParser(
        prog="uv run --script tools/importer/manual_compare.py",
        description=__doc__.splitlines()[0],
    )
    parser.add_argument("snapshots", nargs="+", type=Path, help="the snapshot files to compare")
    parser.add_argument("--store", required=True, help="the evidence store: local:<folder> or r2")
    arguments = parser.parse_args(argv)
    try:
        held = evidence.open_store(arguments.store, ROOT, environ)
        lines, same = run(arguments.snapshots, held, read)
    except (CompareError, store.StoreError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
