"""Tests for text extraction, version 1: the vectors, the readers and the tree."""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import extract

VECTORS = Path(__file__).resolve().parent / "vectors" / "extraction.json"
ERRORS = {"document type": "document type", "not well-formed": "not well-formed"}


def vectors() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(VECTORS.read_text(encoding="utf-8"))
    return document


def run(case: dict[str, Any]) -> extract.Extraction:
    if case["format"] == "xml":
        return extract.extract_xml(case["input"].encode("utf-8"))
    return extract.extract_html(case["input"])


class Vectors(unittest.TestCase):
    def test_the_file_names_its_format(self) -> None:
        self.assertEqual(vectors()["schema"], "text-extraction-vectors/1")

    def test_both_formats_have_vectors(self) -> None:
        self.assertEqual({case["format"] for case in vectors()["cases"]}, {"xml", "html"})

    def test_cases(self) -> None:
        for case in vectors()["cases"]:
            with self.subTest(case["name"]):
                if "error" in case:
                    with self.assertRaisesRegex(extract.ExtractionError, ERRORS[case["error"]]):
                        run(case)
                else:
                    result = run(case)
                    self.assertEqual(result.text, case["text"])
                    self.assertEqual(list(result.losses), case["losses"])

    def test_the_same_input_gives_the_same_text(self) -> None:
        for case in vectors()["cases"]:
            if "error" not in case:
                with self.subTest(case["name"]):
                    self.assertEqual(run(case), run(case))


class ReadingXml(unittest.TestCase):
    def test_the_tree_keeps_tags_attributes_and_content_in_order(self) -> None:
        root = extract.read_xml(
            b'<bloque id="a1" tipo="precepto">uno<p class="x">dos</p>tres</bloque>'
        )
        self.assertEqual(root.tag, "bloque")
        self.assertEqual(root.attributes, {"id": "a1", "tipo": "precepto"})
        self.assertEqual(root.children[0], "uno")
        self.assertEqual(root.elements("p")[0].attributes, {"class": "x"})
        self.assertEqual(root.children[2], "tres")
        self.assertEqual(root.text(), "unodostres")

    def test_the_encoding_comes_from_the_declaration(self) -> None:
        data = '<?xml version="1.0" encoding="ISO-8859-1"?><p>Espa\xf1a</p>'.encode("latin-1")
        self.assertEqual(extract.extract_xml(data).text, "Espa\xf1a")

    def test_the_encoding_comes_from_a_byte_order_mark(self) -> None:
        data = "<p>\u7b2c\u4e00\u6761</p>".encode("utf-16")
        self.assertEqual(extract.extract_xml(data).text, "\u7b2c\u4e00\u6761")

    def test_an_external_entity_is_never_read(self) -> None:
        data = b'<!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]><r>&x;</r>'
        with self.assertRaisesRegex(extract.ExtractionError, "document type"):
            extract.read_xml(data)

    def test_entity_expansion_is_never_reached(self) -> None:
        entities = "".join(
            f'<!ENTITY e{level} "&e{level - 1};&e{level - 1};&e{level - 1};">'
            for level in range(1, 10)
        )
        data = f'<!DOCTYPE r [<!ENTITY e0 "laugh">{entities}]><r>&e9;</r>'.encode()
        with self.assertRaisesRegex(extract.ExtractionError, "document type"):
            extract.read_xml(data)

    def test_bytes_after_the_document_element_are_refused(self) -> None:
        with self.assertRaisesRegex(extract.ExtractionError, "not well-formed"):
            extract.read_xml(b"<r/><r/>")


class ReadingHtml(unittest.TestCase):
    def test_names_are_lowercase_and_the_first_of_a_repeated_attribute_counts(self) -> None:
        root = extract.read_html("<DIV ID=one id=two Data-X='a &amp; b' hidden>x</DIV>")
        (division,) = root.elements()
        self.assertEqual(division.tag, "div")
        self.assertEqual(division.attributes, {"id": "one", "data-x": "a & b", "hidden": ""})

    def test_an_unquoted_value_ends_at_white_space_or_the_tag_end(self) -> None:
        (link,) = extract.read_html("<a href=/x/y/ title = t>z</a>").elements()
        self.assertEqual(link.attributes, {"href": "/x/y/", "title": "t"})

    def test_void_elements_hold_nothing(self) -> None:
        (paragraph,) = extract.read_html("<p>a<br>b<img src=x>c</p>").elements()
        self.assertEqual(
            [child for child in paragraph.children if isinstance(child, str)], ["a", "b", "c"]
        )
        self.assertTrue(all(not element.children for element in paragraph.elements()))

    def test_the_root_is_nameless(self) -> None:
        root = extract.read_html("text")
        self.assertEqual((root.tag, root.children), ("", ["text"]))


class Tree(unittest.TestCase):
    def test_an_element_is_known_by_its_local_name_in_lowercase(self) -> None:
        self.assertEqual(extract.Element("h:TD").name, "td")
        self.assertEqual(extract.Element("\u0130").name, "\u0130")

    def test_descendants_are_in_document_order(self) -> None:
        root = extract.read_xml(b"<a><b><c/></b><d/></a>")
        self.assertEqual([element.tag for element in root.descendants()], ["b", "c", "d"])

    def test_first_finds_the_first_child_with_a_tag(self) -> None:
        root = extract.read_xml(b'<a><b n="1"/><b n="2"/></a>')
        first = root.first("b")
        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual(first.attributes["n"], "1")
        self.assertIsNone(root.first("z"))

    def test_one_element_of_a_page_can_be_extracted(self) -> None:
        root = extract.read_xml(b'<t><b id="a1"><p>uno</p></b><b id="a2"><p>dos</p></b></t>')
        chosen = next(
            element for element in root.descendants() if element.attributes.get("id") == "a2"
        )
        self.assertEqual(extract.extract(chosen).text, "dos")

    def test_extraction_leaves_the_tree_as_it_was(self) -> None:
        root = extract.read_html("<table><tr><td>a<td>b</table><pre>\n x\n</pre><p>c<br>d")
        before = copy.deepcopy(root)
        extract.extract(root)
        self.assertEqual(root, before)


if __name__ == "__main__":
    unittest.main()
