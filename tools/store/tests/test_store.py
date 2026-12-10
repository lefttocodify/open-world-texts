"""Tests for the evidence store: its interface, the local backend, settings and opening."""

from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import evidence
import r2
import store

ROOT = Path(__file__).resolve().parents[3]
PAGE = b"<documento>raw bytes, kept exactly</documento>\r\n"
PAGE_SHA256 = hashlib.sha256(PAGE).hexdigest()


class Keys(unittest.TestCase):
    def test_a_copy_lives_under_its_hash(self) -> None:
        self.assertEqual(store.object_key(PAGE_SHA256), f"sha256/{PAGE_SHA256}")

    def test_anything_but_a_lowercase_hash_is_refused(self) -> None:
        for wrong in (PAGE_SHA256.upper(), PAGE_SHA256[:-1], "../" + PAGE_SHA256[3:], ""):
            with self.subTest(wrong=wrong), self.assertRaises(store.StoreError):
                store.object_key(wrong)


class Local(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.store = store.LocalStore(Path(self.folder.name) / "evidence")

    def tearDown(self) -> None:
        self.folder.cleanup()

    def test_a_copy_is_kept_under_its_hash_and_read_back(self) -> None:
        self.assertFalse(self.store.has(PAGE_SHA256))
        self.assertEqual(self.store.put(PAGE), PAGE_SHA256)
        self.assertTrue(self.store.has(PAGE_SHA256))
        self.assertEqual(self.store.get(PAGE_SHA256), PAGE)
        path = Path(self.folder.name) / "evidence" / "sha256" / PAGE_SHA256
        self.assertEqual(path.read_bytes(), PAGE)

    def test_keeping_the_same_bytes_twice_changes_nothing(self) -> None:
        self.store.put(PAGE)
        self.assertEqual(self.store.put(PAGE), PAGE_SHA256)
        files = list((Path(self.folder.name) / "evidence" / "sha256").iterdir())
        self.assertEqual([path.name for path in files], [PAGE_SHA256])

    def test_a_missing_copy_is_an_error(self) -> None:
        with self.assertRaisesRegex(store.StoreError, "has no copy"):
            self.store.get(PAGE_SHA256)

    def test_a_copy_whose_bytes_changed_is_refused(self) -> None:
        self.store.put(PAGE)
        path = Path(self.folder.name) / "evidence" / "sha256" / PAGE_SHA256
        path.write_bytes(PAGE + b"tampered")
        with self.assertRaisesRegex(store.StoreError, "does not hold the bytes"):
            self.store.get(PAGE_SHA256)
        with self.assertRaisesRegex(store.StoreError, "does not hold the bytes"):
            self.store.put(PAGE)

    def test_an_empty_page_can_be_kept(self) -> None:
        self.assertEqual(self.store.put(b""), hashlib.sha256(b"").hexdigest())


class Settings(unittest.TestCase):
    def test_the_repository_settings_name_the_bucket_and_its_address(self) -> None:
        settings = store.load_settings(ROOT)
        self.assertEqual(settings.bucket, "owl-evidence")
        self.assertEqual(
            settings.public_address(PAGE_SHA256),
            f"https://evidence.lefttocodify.com/sha256/{PAGE_SHA256}",
        )

    def test_malformed_settings_are_refused(self) -> None:
        cases = {
            "missing table": "",
            "extra key": '[evidence]\nbucket = "b-1"\npublic_url = "https://x/"\nkey = "k"\n',
            "bad bucket": '[evidence]\nbucket = "Bad_Bucket"\npublic_url = "https://x/"\n',
            "plain http": '[evidence]\nbucket = "owl-evidence"\npublic_url = "http://x/"\n',
            "no final slash": '[evidence]\nbucket = "owl-evidence"\npublic_url = "https://x"\n',
            "not TOML": "[evidence\n",
        }
        for name, text in cases.items():
            with tempfile.TemporaryDirectory() as folder, self.subTest(name):
                path = Path(folder) / store.SETTINGS
                path.parent.mkdir(parents=True)
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(store.StoreError):
                    store.load_settings(Path(folder))

    def test_missing_settings_are_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as folder, self.assertRaises(store.StoreError):
            store.load_settings(Path(folder))


class Opening(unittest.TestCase):
    def test_a_local_folder(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            opened = evidence.open_store(f"local:{folder}", ROOT, {})
            self.assertIsInstance(opened, store.LocalStore)
            self.assertIn(folder, opened.name)

    def test_r2_needs_its_environment_and_names_what_is_missing(self) -> None:
        with self.assertRaisesRegex(store.StoreError, "R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY"):
            evidence.open_store("r2", ROOT, {"CLOUDFLARE_ACCOUNT_ID": "0" * 32})
        self.assertFalse(evidence.r2_configured({"CLOUDFLARE_ACCOUNT_ID": "0" * 32}))

    def test_r2_with_its_environment(self) -> None:
        environ = {
            "CLOUDFLARE_ACCOUNT_ID": "0123456789abcdef0123456789abcdef",
            "R2_ACCESS_KEY_ID": "key-id",
            "R2_SECRET_ACCESS_KEY": "very-secret",
        }
        self.assertTrue(evidence.r2_configured(environ))
        opened = evidence.open_store("r2", ROOT, environ)
        self.assertIsInstance(opened, r2.R2Store)
        self.assertEqual(opened.name, "the R2 bucket owl-evidence")
        self.assertNotIn("very-secret", repr(opened))

    def test_anything_else_is_refused(self) -> None:
        for spec in ("local:", "s3", "", "R2"):
            with self.subTest(spec=spec), self.assertRaisesRegex(store.StoreError, "no such store"):
                evidence.open_store(spec, ROOT, {})


if __name__ == "__main__":
    unittest.main()
