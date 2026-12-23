"""Tests for comparing the words of a manual import with its PDF raw copy, on made-up pages."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "store"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mirror"))

import front_matter
import importer_fixtures
import manual_compare
import store
from manual_compare import Passage, compare, words_of

WORDS = (
    "alpha",
    "bravo",
    "charlie",
    "delta",
    "echo",
    "foxtrot",
    "golf",
    "hotel",
    "india",
    "juliett",
    "kilo",
    "lima",
)
PARAGRAPHS = [" ".join(f"{word}{number}" for word in WORDS) for number in range(12)]
"""Twelve paragraphs, no word of which stands in another."""


def pages(size: int = 3) -> list[str]:
    """Return the paragraphs in pages of so many, each under a running head and its number."""
    parts = [PARAGRAPHS[start : start + size] for start in range(0, len(PARAGRAPHS), size)]
    return [f"{70 + n}\r\nThe Gazette\r\n" + "\r\n".join(part) for n, part in enumerate(parts)]


def pdf(text: str) -> bytes:
    """Return a PDF file of one page that prints a line of text."""
    stream = f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode()
    bodies = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 200]/Contents 4 0 R"
        b"/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    data, table = b"%PDF-1.7\n", b"xref\n0 6\n0000000000 65535 f \n"
    for number, body in enumerate(bodies, 1):
        table += b"%010d 00000 n \n" % len(data)
        data += b"%d 0 obj%s endobj\n" % (number, body)
    end = b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % len(data)
    return data + table + end


class Compare(unittest.TestCase):
    def compared(self, text: str, given: list[str] | None = None) -> Passage:
        """Compare a text with pages, which have to hold a passage near it."""
        passage = compare(text, words_of(pages() if given is None else given))
        assert passage is not None
        return passage

    def test_the_same_words_are_found_with_what_stands_around_them(self) -> None:
        passage = self.compared(PARAGRAPHS[4].replace(" ", "\n", 3) + "\n")
        self.assertEqual((passage.first, passage.last, passage.places), (2, 2, 1))
        self.assertEqual(passage.differences, ())
        self.assertTrue(passage.before.endswith("kilo3 lima3"))
        self.assertTrue(passage.after.startswith("alpha5 bravo5"))

    def test_words_that_stand_in_several_places_are_counted(self) -> None:
        self.assertEqual(self.compared("same here", ["same here and same here"]).places, 2)

    def test_a_changed_a_missing_and_an_added_word_are_each_shown(self) -> None:
        cases = {
            "changed": (("echo4", "other"), ("other", "echo4")),
            "missing": (("echo4 ", ""), ("", "echo4")),
            "added": (("echo4", "echo4 not"), ("not", "")),
        }
        for name, ((old, new), (ours, theirs)) in cases.items():
            passage = self.compared(PARAGRAPHS[4].replace(old, new))
            with self.subTest(name):
                self.assertEqual(passage.places, 0)
                [one] = passage.differences
                self.assertEqual((one.snapshot, one.pdf, one.page), (ours, theirs, 2))
                self.assertFalse(one.head)
                self.assertTrue(one.after.endswith("echo4" if name == "added" else "delta4"))

    def test_a_change_of_the_first_or_the_last_word_is_shown(self) -> None:
        for old in ("alpha4", "lima4"):
            [one] = self.compared(PARAGRAPHS[4].replace(old, "other")).differences
            with self.subTest(old):
                self.assertEqual((one.snapshot, one.pdf), ("other", old))

    def test_words_missing_at_an_end_stand_around_the_passage(self) -> None:
        text = PARAGRAPHS[4].removeprefix("alpha4 ").removesuffix(" lima4")
        passage = self.compared(text)
        self.assertEqual(passage.differences, ())
        self.assertTrue(passage.before.endswith("lima3 alpha4"))
        self.assertTrue(passage.after.startswith("lima4 alpha5"))

    def test_a_running_head_is_shown_and_told_from_other_words(self) -> None:
        passage = self.compared(f"{PARAGRAPHS[2]}\n{PARAGRAPHS[3]}")
        self.assertEqual((passage.first, passage.last), (1, 2))
        [one] = passage.differences
        self.assertEqual((one.snapshot, one.pdf, one.head), ("", "71 The Gazette", True))

    def test_words_left_out_at_the_edge_of_a_page_are_a_difference(self) -> None:
        text = f"{PARAGRAPHS[2]}\n{PARAGRAPHS[3]}".replace(" lima2", "")
        [one] = self.compared(text).differences
        self.assertEqual((one.pdf, one.head), ("lima2 71 The Gazette", False))

    def test_a_hyphen_at_the_end_of_a_line_is_read_as_the_snapshot_has_it(self) -> None:
        for sign in ("\u00ad\r\n", "\ufffe", "\ufffe\r\n", "-\r\n", "-\n"):
            given = [f"the ex{sign}officio member of the board"]
            with self.subTest(sign):
                for text in ("the exofficio member", "the ex-officio member"):
                    self.assertEqual(self.compared(text, given).places, 1)
                self.assertEqual(self.compared("the ex officio member", given).places, 0)
        self.assertEqual(self.compared("an ex-officio one", ["an ex-officio one"]).places, 1)
        self.assertEqual(self.compared("an exofficio one", ["an ex-officio one"]).places, 0)

    def test_words_that_are_nowhere_near_are_not_found(self) -> None:
        self.assertIsNone(compare("nothing of the kind", words_of(pages())))
        self.assertIsNone(compare("alpha4 " * 3, words_of(["zulu"])))

    def test_a_file_with_no_text_layer_is_refused(self) -> None:
        for given in ([], ["", "\r\n"]):
            with self.assertRaisesRegex(manual_compare.CompareError, "no text layer"):
                words_of(given)


class Command(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.reads = 0

    def snapshot(self, name: str, text: str, raw: bytes = b"raw", **fields: str) -> str:
        """Write a snapshot of a manual import cut from a raw copy, and return its path."""
        example = next((importer_fixtures.ROOT / "CU").glob("*/articulo-1@*.md"))
        given, _ = front_matter.parse(front_matter.split(example.read_bytes()).front_matter)
        kept = store.LocalStore(self.folder / "evidence").put(raw)
        front = front_matter.render({**given, "raw_sha256": kept, **fields})
        path = self.folder / name
        path.write_bytes(front_matter.OPEN + front + front_matter.OPEN + text.encode())
        return str(path)

    def read(self, data: bytes) -> list[str]:
        self.assertEqual(data, b"raw")
        self.reads += 1
        return pages()

    def main(self, *paths: str, read: manual_compare.Read | None = None) -> tuple[int, str, str]:
        """Run the command line, and return its status and what it printed."""
        out, err = io.StringIO(), io.StringIO()
        given = ["--store", f"local:{self.folder / 'evidence'}", *paths]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = manual_compare.main(given, {}, read or self.read)
        return status, out.getvalue(), err.getvalue()

    def test_snapshots_with_the_same_words_pass_and_a_file_is_read_once(self) -> None:
        one = self.snapshot("1.md", PARAGRAPHS[1] + "\n")
        two = self.snapshot("2.md", f"{PARAGRAPHS[2]}\n{PARAGRAPHS[3]}\n")
        marker = self.snapshot("3.md", "")
        status, out, err = self.main(one, two, marker)
        self.assertEqual((status, err, self.reads), (0, "", 1))
        self.assertIn(f"{one}: same words, page 1\n  the PDF before it: ", out)
        self.assertIn(f"{two}: same words but for running heads, pages 1 to 2\n", out)
        self.assertIn("  page 2, the PDF also has the running head: 71 The Gazette\n", out)
        self.assertIn(f"{marker}: holds no text", out)
        self.assertIn(
            "2 compared: 1 with the same words, 1 but for running heads, 0 to settle", out
        )

    def test_a_difference_and_a_text_not_found_give_status_1(self) -> None:
        other = self.snapshot("1.md", PARAGRAPHS[1].replace("echo1", "other") + "\n")
        status, out, _ = self.main(other)
        self.assertEqual(status, 1)
        self.assertIn(f"{other}: DIFFERS in 1 place, page 1\n", out)
        self.assertIn("after «alpha1 bravo1 charlie1 delta1»:\n", out)
        self.assertIn("    snapshot: other\n    PDF:      echo1\n", out)
        nowhere = self.snapshot("2.md", "nothing of the kind\n")
        status, out, _ = self.main(nowhere)
        self.assertEqual(status, 1)
        self.assertIn(f"{nowhere}: NOT FOUND", out)

    def test_what_cannot_be_compared_gives_status_2(self) -> None:
        lost = self.snapshot("1.md", "a\n", raw_sha256="0" * 64)
        cases = {
            "has no copy": lost,
            "not a manual import": self.snapshot("2.md", "a\n", verification="fetched"),
            "No such file": str(self.folder / "none.md"),
            "does not start with": str(self.folder / "plain.md"),
        }
        (self.folder / "plain.md").write_text("a\n", encoding="utf-8")
        for said, path in cases.items():
            status, out, err = self.main(path)
            with self.subTest(said):
                self.assertEqual((status, out), (2, ""))
                self.assertRegex(err, f"^refused: .*{said}")

    def test_the_library_is_pinned_the_same_everywhere(self) -> None:
        folder = Path(manual_compare.__file__).parent
        script = Path(manual_compare.__file__).read_text(encoding="utf-8")
        lock = (folder / "manual_compare.py.lock").read_text(encoding="utf-8")
        [version] = re.findall(r'^# dependencies = \["pypdfium2==([0-9.]+)"\]$', script, re.M)
        self.assertIn(f'name = "pypdfium2"\nversion = "{version}"\n', lock)
        readme = (folder / "README.md").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"pypdfium2==([0-9.]+)", readme), [version])

    @unittest.skipUnless(importlib.util.find_spec("pypdfium2"), "pypdfium2 is not installed")
    def test_a_real_pdf_file_is_read(self) -> None:
        path = self.snapshot("1.md", "one line of text\n", pdf("Here is one line of text."))
        status, out, _ = self.main(path, read=manual_compare.read_pdf)
        self.assertEqual(status, 1)
        self.assertIn("    snapshot: text\n    PDF:      text.\n", out)
        same = self.snapshot("2.md", "one line of\n", pdf("Here is one line of text."))
        self.assertEqual(self.main(same, read=manual_compare.read_pdf)[0], 0)
        page = self.snapshot("3.md", "a\n", b"<html>")
        status, _, err = self.main(page, read=manual_compare.read_pdf)
        self.assertEqual((status, "not a PDF file" in err), (2, True))


if __name__ == "__main__":
    unittest.main()
