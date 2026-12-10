"""Tests for reading approved publishers from the main repository's registry."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import importer_fixtures
import registry


class Folders(unittest.TestCase):
    def test_the_folder_follows_the_id_as_contract_jurisdiction_1_says(self) -> None:
        cases = {
            "ES": "ES",
            "JP-13": "JP/N13",
            "US-WA/seattle": "US/WA/Seattle",
            "INT-ohada": "INT/Ohada",
            "ZZ/harbour": "ZZ/Harbour",
            "US-NY/new-york": "US/NY/NewYork",
        }
        for jurisdiction, folder in cases.items():
            with self.subTest(jurisdiction):
                self.assertEqual(registry.folder(jurisdiction), Path(folder))

    def test_anything_but_a_jurisdiction_id_is_refused(self) -> None:
        for wrong in ("es", "ES/", "../ES", "ES/../ZZ", "E", ""):
            with self.subTest(wrong=wrong), self.assertRaises(registry.RegistryError):
                registry.folder(wrong)


class Load(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        importer_fixtures.laws(self.folder)

    def write(self, text: str) -> None:
        (self.folder / "OWL" / "World" / "ES" / "jurisdiction.toml").write_text(
            text, encoding="utf-8"
        )

    def test_an_entry_gives_its_publishers(self) -> None:
        entry = registry.load(self.folder, "ES")
        self.assertEqual(entry.jurisdiction, "ES")
        self.assertEqual(
            entry.publishers,
            (
                registry.Publisher(
                    "Agencia Estatal Boletín Oficial del Estado",
                    "official",
                    ("www.boe.es", "boe.es"),
                    "es-boe-2024",
                ),
            ),
        )
        self.assertEqual(entry.domains, frozenset({"www.boe.es", "boe.es"}))

    def test_a_jurisdiction_without_an_entry_is_refused(self) -> None:
        with self.assertRaisesRegex(registry.RegistryError, "no entry for FR"):
            registry.load(self.folder, "FR")

    def test_an_entry_of_another_contract_or_jurisdiction_is_refused(self) -> None:
        cases = {
            "schema": importer_fixtures.ES_ENTRY.replace("jurisdiction/1", "jurisdiction/2"),
            "id": importer_fixtures.ES_ENTRY.replace('id = "ES"', 'id = "PT"'),
            "not toml": "schema = ",
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.write(text)
                with self.assertRaises(registry.RegistryError):
                    registry.load(self.folder, "ES")

    def test_a_publisher_listed_wrongly_is_refused(self) -> None:
        cases = {
            "tier": ('tier = "official"', 'tier = "trusted"'),
            "domains": ('["www.boe.es", "boe.es"]', '["WWW.BOE.ES"]'),
            "no domains": ('["www.boe.es", "boe.es"]', "[]"),
            "a link for a domain": ('["www.boe.es", "boe.es"]', '["https://www.boe.es/"]'),
            "licence": ('licence = "es-boe-2024"', 'licence = ""'),
        }
        for name, (old, new) in cases.items():
            with self.subTest(name):
                self.write(importer_fixtures.ES_ENTRY.replace(old, new))
                with self.assertRaises(registry.RegistryError):
                    registry.load(self.folder, "ES")


class Links(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.entry = registry.load(importer_fixtures.laws(folder), "ES")

    def test_an_https_link_on_an_approved_domain_has_its_publisher(self) -> None:
        for url in (
            "https://www.boe.es/buscar/act.php?id=BOE-A-2015-11430",
            "https://boe.es/",
            "https://WWW.BOE.ES/buscar/act.php?id=BOE-A-2015-11430",
            "https://www.boe.es:443/x",
        ):
            with self.subTest(url):
                publisher = self.entry.publisher_of(url)
                self.assertIsNotNone(publisher)

    def test_any_other_link_is_off_the_list(self) -> None:
        for url in (
            "http://www.boe.es/buscar/act.php?id=BOE-A-2015-11430",
            "https://www.boe.es.example/",
            "https://boe.es.evil.example/",
            "https://sub.www.boe.es/",
            "https://www.boe.es:8443/",
            "https://user@www.boe.es/",
            "https://www.boe.es@evil.example/",
            "ftp://www.boe.es/",
            "www.boe.es/buscar",
            "https://[::1/",
        ):
            with self.subTest(url):
                self.assertIsNone(self.entry.publisher_of(url))


if __name__ == "__main__":
    unittest.main()
