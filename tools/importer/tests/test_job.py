"""Tests for the steps of the workflows: prepare a result, publish it, and keep a raw copy."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lint"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "store"))

import commit_msg
import fetch
import front_matter
import gitrepo
import importer
import importer_fixtures
import job
import layout
import raw_copy
import store
from importer_fixtures import API, LIMITS, NORMS, Response, Site

NORM = "BOE-A-2018-16672"
URL = f"{API}/id/{NORM}"
LINK = f"https://www.boe.es/buscar/act.php?id={NORM}"
ARTICLE = f"ES/{NORM.lower()}/articulo-unico@2018-12-07.es.md"
FINAL = f"ES/{NORM.lower()}/disposicion-final-unica@2018-12-07.es.md"
BRANCH = f"import/ES/{NORM}-a0273bfbd469"
WRITTEN = sorted(
    [
        ARTICLE,
        FINAL,
        importer.cut_file("ES", NORM),
        importer.norm_file("ES", NORM),
        importer.note_file("ES", f"{NORM.lower()}/articulo-unico"),
        importer.note_file("ES", f"{NORM.lower()}/disposicion-final-unica"),
    ]
)
"""The files an import of NORM writes: its two snapshots, its norm, cut and note entries."""
SECRETS = {
    "CLOUDFLARE_ACCOUNT_ID": "0" * 32,
    "R2_ACCESS_KEY_ID": "key",
    "R2_SECRET_ACCESS_KEY": "secret",
    job.APP_CONFIGURED: "true",
}
FORM = (
    "### Jurisdiction\n\nES\n\n### Link\n\n" + LINK + "\n\n"
    "### Which provisions\n\nThe whole act, in Spanish.\n\n### Why\n\nA cell quotes it.\n\n"
    "### Before you ask\n\n- [X] I looked for these provisions in the manifest.\n"
)
ISSUE = {
    "label": {"name": "source accepted"},
    "issue": {
        "number": 12,
        "body": FORM,
        "user": {"login": "octo-cat", "id": 1234567},
        "labels": [{"name": "source request"}, {"name": "source accepted"}],
    },
}


def dispatch(target: str = NORM, **inputs: object) -> dict[str, object]:
    given = {"jurisdiction": "ES", "target": target, "requested_by": "", "requested_by_id": ""}
    return {"inputs": {**given, **inputs}}


def batch(limit: object = 1000) -> dict[str, object]:
    return {"inputs": {"jurisdiction": "ES", "limit": limit}}


def git_mirror(folder: Path) -> Path:
    """Make a mirror that is a git checkout with everything committed."""
    mirror = importer_fixtures.mirror(folder)
    gitrepo.run(mirror, "init", "-q", "-b", "main")
    commit(mirror)
    return mirror


def commit(mirror: Path) -> None:
    gitrepo.run(mirror, "add", "-A")
    gitrepo.run(
        mirror,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "test: a commit",
    )


class ReadRequest(unittest.TestCase):
    def test_a_run_started_by_hand_takes_the_inputs(self) -> None:
        cases = {
            "false": False,
            "true": True,
            False: False,
            True: True,
        }
        for given, wanted in cases.items():
            with self.subTest(given):
                ask = job.read_request("workflow_dispatch", dispatch(LINK, capture=given))
                self.assertEqual(ask, job.Ask("ES", LINK, None, wanted, None))
        asked = importer.Requester("octo-cat", 1234567)
        for number in (" 1234567 ", 1234567):
            with self.subTest(requested_by_id=number):
                given = dispatch(requested_by=" octo-cat ", requested_by_id=number)
                ask = job.read_request("workflow_dispatch", given)
                self.assertEqual(ask, job.Ask("ES", NORM, asked, True, None))
        for given, wanted in cases.items():
            with self.subTest(from_store=given):
                ask = job.read_request("workflow_dispatch", dispatch(from_store=given))
                self.assertEqual(ask, job.Ask("ES", NORM, None, True, None, stored=wanted))

    def test_an_accepted_source_request_takes_the_issue_form(self) -> None:
        for body in (FORM, FORM.replace("\n", "\r\n")):
            with self.subTest(body[:20]):
                event = json.loads(json.dumps(ISSUE))
                event["issue"]["body"] = body
                ask = job.read_request("issues", event)
                asked = importer.Requester("octo-cat", 1234567)
                self.assertEqual(ask, job.Ask("ES", LINK, asked, True, 12))

    def test_the_account_that_asked_comes_with_its_numeric_id_or_is_refused(self) -> None:
        for inputs in (
            {"requested_by": "octo-cat"},
            {"requested_by_id": "1234567"},
            {"requested_by": "octo-cat", "requested_by_id": "0"},
            {"requested_by": "octo-cat", "requested_by_id": "12a"},
            {"requested_by": "octo-cat", "requested_by_id": "-5"},
            {"requested_by": "octo-cat", "requested_by_id": True},
        ):
            with self.subTest(inputs), self.assertRaises(job.JobError):
                job.read_request("workflow_dispatch", dispatch(**inputs))
        for user in (
            {"login": "octo-cat"},
            {"login": "octo-cat", "id": "1234567"},
            {"login": "octo-cat", "id": 0},
            {"login": "octo-cat", "id": True},
        ):
            event = json.loads(json.dumps(ISSUE))
            event["issue"]["user"] = user
            with self.subTest(user), self.assertRaises(job.JobError):
                job.read_request("issues", event)

    def test_a_field_of_the_form_left_empty_is_none(self) -> None:
        body = "### Jurisdiction\n\nES\n\n### Link\n\n_No response_\n"
        self.assertEqual(job.form_field(body, "Jurisdiction"), "ES")
        self.assertIsNone(job.form_field(body, "Link"))
        self.assertIsNone(job.form_field(body, "Why"))

    def test_the_fields_read_are_labels_of_the_request_form(self) -> None:
        form = importer_fixtures.ROOT / ".github" / "ISSUE_TEMPLATE" / "request-source.yml"
        labels = re.findall(r"^      label: (.+)$", form.read_text(encoding="utf-8"), re.MULTILINE)
        self.assertLessEqual({"Jurisdiction", "Link"}, set(labels))

    def test_another_label_another_issue_or_another_event_is_refused(self) -> None:
        other_label = {**ISSUE, "label": {"name": "bug"}}
        not_a_request = json.loads(json.dumps(ISSUE))
        not_a_request["issue"]["labels"] = [{"name": "source accepted"}]
        no_labels = json.loads(json.dumps(ISSUE))
        no_labels["issue"]["labels"] = None
        for name, event in (
            ("issues", other_label),
            ("issues", not_a_request),
            ("issues", no_labels),
            ("issues", {"label": {"name": "source accepted"}}),
            ("push", dispatch()),
            ("pull_request_target", dispatch()),
        ):
            with self.subTest(name), self.assertRaises(job.JobError):
                job.read_request(name, event)

    def test_a_request_without_a_link_or_with_more_than_one_is_refused(self) -> None:
        for target in ("", "  ", f"{LINK} {LINK}", f"{LINK}\n{LINK}", "x" * 2001):
            with self.subTest(target[:30]), self.assertRaises(job.JobError):
                job.read_request("workflow_dispatch", dispatch(target))
        empty = json.loads(json.dumps(ISSUE))
        empty["issue"]["body"] = FORM.replace(LINK, "_No response_")
        with self.assertRaises(job.JobError):
            job.read_request("issues", empty)


class Run(unittest.TestCase):
    """A run's folder: a registry, a mirror that is a git checkout, a fake site."""

    def setUp(self) -> None:
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.laws = importer_fixtures.laws(self.folder / "laws")
        self.mirror = git_mirror(self.folder / "mirror")
        self.site = Site({URL: Response(body=importer_fixtures.raw(NORM))})
        self.made: list[tuple[str, bool, bool]] = []
        self.result = self.folder / "temp" / "result"
        self.output = self.folder / "output"
        self.summary = self.folder / "summary"

    def make_steps(self, spec: str, capture_pages: bool, stored: bool) -> importer.Steps:
        self.made.append((spec, capture_pages, stored))
        if stored:
            kept = importer.stored_steps(store.LocalStore(self.folder / "evidence"), self.mirror)
            return importer.Steps(
                kept.keep, kept.fetch_page, None, importer_fixtures.check, self.clock
            )

        def page(source: importer.Source, chosen: importer.Format) -> fetch.Page:
            found = fetch.fetch(source.url, source.domains, LIMITS, chosen.accept, self.site.open)
            return fetch.Page(found.url, found.data, None, importer_fixtures.FETCHED_AT)

        def made(url: str) -> str:
            return f"https://web.archive.org/web/20261210084420/{url}"

        def record(source: importer.Source, other: str, chosen: importer.Format) -> fetch.Page:
            link = chosen.norm_url(other)
            found = fetch.fetch(link, source.domains, LIMITS, chosen.accept, self.site.open)
            return fetch.Page(found.url, found.data, None, importer_fixtures.FETCHED_AT)

        keep = store.LocalStore(self.folder / "evidence")
        asked = made if capture_pages else None
        return importer.Steps(
            keep, page, asked, importer_fixtures.check, self.clock, related_page=record
        )

    def clock(self) -> str:
        return f"2026-12-10T09:00:{len(self.made):02d}Z"

    def environ(
        self, event: Mapping[str, object], name: str = "workflow_dispatch"
    ) -> dict[str, str]:
        path = self.folder / f"event-{len(self.made)}.json"
        path.write_text(json.dumps(event), encoding="utf-8")
        return {
            "GITHUB_EVENT_NAME": name,
            "GITHUB_EVENT_PATH": str(path),
            "GITHUB_OUTPUT": str(self.output),
            "GITHUB_STEP_SUMMARY": str(self.summary),
            "GITHUB_REPOSITORY": "lefttocodify/open-world-texts",
            "GITHUB_RUN_ID": "77",
        }

    def prepare(self, environ: Mapping[str, str], result: Path | None = None) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return job.prepare(
                self.mirror, self.laws, result or self.result, environ, self.make_steps
            )

    def result_files(self, result: Path | None = None) -> list[str]:
        return importer_fixtures.files((result or self.result) / job.FILES)


class Prepare(Run):
    def test_without_the_secrets_a_run_is_a_dry_run(self) -> None:
        self.assertEqual(self.prepare(self.environ(dispatch())), 0)
        evidence = self.folder / "temp" / "evidence"
        self.assertEqual(self.made, [(f"local:{evidence}", False, False)])
        self.assertEqual(self.result_files(), WRITTEN)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "changed=true\npublish=false\n")
        summary = self.summary.read_text(encoding="utf-8")
        self.assertIn("A dry run: 6 files changed", summary)
        self.assertIn("CLOUDFLARE_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY", summary)
        self.assertIn("APP_CLIENT_ID, APP_PRIVATE_KEY", summary)
        details = json.loads((self.result / job.REQUEST).read_text(encoding="utf-8"))
        self.assertEqual(details["branch"], BRANCH)
        self.assertEqual(details["title"], f"feat(ES): import {NORM}, as updated on 2025-12-20")
        body = (self.result / job.BODY).read_text(encoding="utf-8")
        self.assertIn("Started by hand. The run: ", body)
        self.assertIn("/lefttocodify/open-world-texts/actions/runs/77", body)
        self.assertIn("  2 provisions, 2 versions: 2 files written", body)

    def test_the_commit_message_passes_the_commits_check(self) -> None:
        self.prepare(self.environ(ISSUE, "issues"))
        message = (self.result / job.MESSAGE).read_text(encoding="utf-8")
        signed = f"{message}\nSigned-off-by: a[bot] <1+a[bot]@users.noreply.github.com>\n"
        self.assertEqual(commit_msg.check_message(signed), [])
        self.assertIn(f"\n{URL}\n", message)
        self.assertIn(
            "2 new snapshot files, a new norm entry, a\nnew cut entry and 2 note entries", message
        )
        self.assertTrue(message.endswith("\n\nRequested in #12.\n"))

    def test_a_norm_as_its_gazette_first_published_it_says_so(self) -> None:
        records = importer_fixtures.RECORDS
        self.site = Site(importer_fixtures.item_pages(importer_fixtures.ITEM, *records))
        link = importer_fixtures.item_link(importer_fixtures.ITEM)
        self.assertEqual(self.prepare(self.environ(dispatch(link, capture="false"))), 0)
        details = json.loads((self.result / job.REQUEST).read_text(encoding="utf-8"))
        self.assertEqual(details["title"], "feat(ES): import BOE-A-1977-7445 as first published")
        message = (self.result / job.MESSAGE).read_text(encoding="utf-8")
        signed = f"{message}\nSigned-off-by: a[bot] <1+a[bot]@users.noreply.github.com>\n"
        self.assertEqual(commit_msg.check_message(signed), [])
        said = " ".join(message.split())
        self.assertIn("Cut from the norm as its gazette first published it", said)
        self.assertIn("read the records of BOE-A-1979-364, BOE-A-1977-9741", said)
        body = (self.result / job.BODY).read_text(encoding="utf-8")
        self.assertIn("  records of other norms read: 2", body)

    def test_an_accepted_source_request_records_who_asked(self) -> None:
        self.assertEqual(self.prepare(self.environ(ISSUE, "issues")), 0)
        data = (self.result / job.FILES / ARTICLE).read_bytes()
        fields, _ = front_matter.parse(front_matter.split(data).front_matter)
        self.assertEqual((fields["requested_by"], fields["requested_by_id"]), ("octo-cat", 1234567))
        self.assertIn("Requested in #12.", (self.result / job.BODY).read_text(encoding="utf-8"))

    def test_with_the_secrets_the_copy_goes_to_r2_and_the_pull_request_is_opened(self) -> None:
        self.assertEqual(self.prepare({**self.environ(dispatch()), **SECRETS}), 0)
        self.assertEqual(self.made, [("r2", True, False)])
        self.assertEqual(self.output.read_text(encoding="utf-8"), "changed=true\npublish=true\n")
        data = (self.result / job.FILES / ARTICLE).read_bytes()
        fields, _ = front_matter.parse(front_matter.split(data).front_matter)
        self.assertEqual(fields["capture"], "captured")
        unasked = self.folder / "unasked"
        environ = {**self.environ(dispatch(capture="false")), **SECRETS}
        gitrepo.run(self.mirror, "clean", "-q", "-f", "-d")
        gitrepo.run(self.mirror, "checkout", "-q", "--", ".")
        self.assertEqual(self.prepare(environ, unasked), 0)
        self.assertEqual(self.made[-1], ("r2", False, False))

    def test_a_run_can_cut_the_raw_copy_of_the_current_entry_from_the_store(self) -> None:
        fetched = self.folder / "fetched"
        self.prepare({**self.environ(dispatch(capture="false")), **SECRETS}, fetched)
        for path in (ARTICLE, FINAL):
            (self.mirror / path).unlink()
        commit(self.mirror)
        environ = {**self.environ(dispatch(from_store="true")), **SECRETS}
        self.assertEqual(self.prepare(environ), 0)
        self.assertEqual(self.made[-1], ("r2", False, True))
        self.assertEqual(len(self.site.requests), 1)
        self.assertEqual(self.result_files(), [ARTICLE, FINAL])
        for path in (ARTICLE, FINAL):
            with self.subTest(path):
                self.assertEqual(
                    (self.result / job.FILES / path).read_bytes(),
                    (fetched / job.FILES / path).read_bytes(),
                )
        body = (self.result / job.BODY).read_text(encoding="utf-8")
        self.assertIn("read back from the store", body)

    def test_a_norm_the_mirror_holds_already_opens_nothing(self) -> None:
        self.prepare(self.environ(dispatch()))
        commit(self.mirror)
        again = self.folder / "again"
        self.output.unlink()
        self.assertEqual(self.prepare({**self.environ(dispatch()), **SECRETS}, again), 0)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "changed=false\npublish=false\n")
        self.assertEqual(self.result_files(again), [])
        self.assertFalse((again / job.REQUEST).exists())
        self.assertIn("holds all of it already", self.summary.read_text(encoding="utf-8"))

    def test_a_checkout_with_changes_or_a_used_result_folder_is_refused(self) -> None:
        (self.mirror / "stray.txt").write_text("stray\n", encoding="utf-8")
        with self.assertRaisesRegex(job.JobError, "has changes before the import"):
            self.prepare(self.environ(dispatch()))
        (self.mirror / "stray.txt").unlink()
        self.result.mkdir(parents=True)
        (self.result / "old").write_text("old\n", encoding="utf-8")
        with self.assertRaisesRegex(job.JobError, "is not empty"):
            self.prepare(self.environ(dispatch()))
        self.assertEqual(self.site.requests, [])
        self.assertEqual(self.made, [])

    def test_a_refused_import_fails_the_run_and_says_why(self) -> None:
        off_list = dispatch(f"https://copies.example/{NORM}")
        kept = {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ}
        environ = {**self.environ(off_list), **kept}
        err = io.StringIO()
        with (
            mock.patch.dict(os.environ, environ, clear=True),
            contextlib.redirect_stderr(err),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            arguments = ["--laws", str(self.laws), "--result", str(self.result)]
            status = job.main(["prepare", *arguments, "--mirror", str(self.mirror)])
        self.assertEqual(status, 1)
        self.assertIn("refused: https://copies.example/", err.getvalue())
        self.assertIn("Refused: ", self.summary.read_text(encoding="utf-8"))
        self.assertEqual(job.changed_files(self.mirror), [])


class Collect(Run):
    def setUp(self) -> None:
        super().setUp()
        self.site = Site(importer_fixtures.pages(*NORMS))
        self.branches: list[str] = []
        self.origin = self.folder / "origin.git"
        gitrepo.run(self.folder, "clone", "-q", "--bare", str(self.mirror), str(self.origin))
        gitrepo.run(self.mirror, "remote", "add", "origin", str(self.origin))

    def reach(self, mirror: Path | None = None) -> job.Reach:
        checkout = mirror or self.mirror
        return job.Reach(
            self.make_steps,
            lambda jurisdiction: list(importer_fixtures.listing(*NORMS)),
            lambda: self.branches,
            lambda jurisdiction: importer.moved_norm_files(checkout, "origin", jurisdiction),
            lambda: "2026-12-10T09:00:00Z",
        )

    def collect(
        self, environ: Mapping[str, str], result: Path | None = None, mirror: Path | None = None
    ) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return job.collect(
                mirror or self.mirror, self.laws, result or self.result, environ, self.reach(mirror)
            )

    def norm_files(self, *norms: str) -> list[str]:
        return sorted({importer.norm_file("ES", norm) for norm in norms})

    def test_without_the_secrets_a_batch_is_a_dry_run(self) -> None:
        self.assertEqual(self.collect(self.environ(batch())), 0)
        evidence = self.folder / "temp" / "evidence"
        self.assertEqual(self.made, [(f"local:{evidence}", False, False)])
        self.assertEqual(self.result_files(), self.norm_files(*NORMS))
        self.assertEqual(self.output.read_text(encoding="utf-8"), "changed=true\npublish=false\n")
        summary = self.summary.read_text(encoding="utf-8")
        self.assertIn("## Collection", summary)
        self.assertIn("A dry run: 5 files changed", summary)
        details = json.loads((self.result / job.REQUEST).read_text(encoding="utf-8"))
        self.assertEqual(details["branch"], "collection/ES/47-d8-20261210T090000Z")
        self.assertEqual(
            details["title"], "feat(ES): record 5 norms without their texts, norm files 47 to d8"
        )
        message = (self.result / job.MESSAGE).read_text(encoding="utf-8")
        signed = f"{message}\nSigned-off-by: a[bot] <1+a[bot]@users.noreply.github.com>\n"
        self.assertEqual(commit_msg.check_message(signed), [])
        body = (self.result / job.BODY).read_text(encoding="utf-8")
        self.assertIn("  new norm entries: 5, in 5 norm files", body)
        self.assertIn("/lefttocodify/open-world-texts/actions/runs/77", body)
        self.assertFalse((self.mirror / "ES").exists())

    def test_with_the_secrets_a_batch_goes_to_r2_and_its_pull_request_is_opened(self) -> None:
        self.assertEqual(self.collect({**self.environ(batch()), **SECRETS}), 0)
        self.assertEqual(self.made, [("r2", False, False)])
        self.assertEqual(self.output.read_text(encoding="utf-8"), "changed=true\npublish=true\n")

    def test_a_batch_with_nothing_due_opens_nothing(self) -> None:
        self.collect(self.environ(batch()))
        commit(self.mirror)
        gitrepo.run(self.mirror, "push", "-q", "origin", "HEAD:main")
        again = self.folder / "again"
        self.output.unlink()
        asked = len(self.site.requests)
        self.assertEqual(self.collect({**self.environ(batch()), **SECRETS}, again), 0)
        self.assertEqual(len(self.site.requests), asked)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "changed=false\npublish=false\n")
        self.assertFalse((again / job.REQUEST).exists())
        self.assertIn("No norm of the batch needs", self.summary.read_text(encoding="utf-8"))

    def test_a_batch_leaves_the_files_of_open_branches_alone(self) -> None:
        self.branches = [f"import/ES/{NORM}-a0273bfbd469", "collection/ES/40-50-20261209T090000Z"]
        self.collect(self.environ(batch()))
        left = [norm for norm in NORMS if layout.shard(norm) not in ("47", "64")]
        self.assertEqual(self.result_files(), self.norm_files(*left))
        details = json.loads((self.result / job.REQUEST).read_text(encoding="utf-8"))
        self.assertEqual(details["branch"], "collection/ES/79-d8-20261210T090000Z")

    def test_a_batch_merged_after_the_run_started_is_not_recorded_again(self) -> None:
        # Another run's batch of the first two norm files is merged into main
        # after this run checked out main, and its branch is gone when this run
        # plans: the files it changed on main hold its norms.
        other = self.folder / "other"
        gitrepo.run(self.folder, "clone", "-q", str(self.origin), str(other))
        self.collect(self.environ(batch(2)), self.folder / "other-result", other)
        commit(other)
        gitrepo.run(other, "push", "-q", "origin", "HEAD:main")
        merged = [norm for norm in NORMS if layout.shard(norm) in ("47", "64")]
        self.assertEqual(len(merged), 2)
        asked = len(self.site.requests)
        self.collect(self.environ(batch()))
        later = " ".join(url for _, url, _ in self.site.requests[asked:])
        self.assertEqual([norm for norm in merged if f"/id/{norm}" in later], [])
        left = [norm for norm in NORMS if norm not in merged]
        self.assertEqual(self.result_files(), self.norm_files(*left))
        details = json.loads((self.result / job.REQUEST).read_text(encoding="utf-8"))
        self.assertEqual(details["branch"], "collection/ES/79-d8-20261210T090000Z")
        self.assertIn(
            "  waiting for open branches or for main: 2; left for later batches: 0",
            (self.result / job.BODY).read_text(encoding="utf-8"),
        )

    def test_only_the_jurisdiction_s_norm_files_that_main_changed_count(self) -> None:
        other = self.folder / "other"
        gitrepo.run(self.folder, "clone", "-q", str(self.origin), str(other))
        for name in (
            "manifest/ES/norms/0a.jsonl",
            "manifest/ZZ/norms/0b.jsonl",
            "manifest/ES/cuts/0c.jsonl",
            "manifest/ES/norms/notes.txt",
            "ES/boe-a-2000-1/articulo-1@2000-02-01.es.md",
        ):
            (other / name).parent.mkdir(parents=True, exist_ok=True)
            (other / name).write_text("{}\n", encoding="utf-8")
        commit(other)
        gitrepo.run(other, "push", "-q", "origin", "HEAD:main")
        self.assertEqual(importer.moved_norm_files(self.mirror, "origin", "ES"), {"0a"})
        self.assertEqual(importer.moved_norm_files(self.mirror, "origin", "ZZ"), {"0b"})
        self.assertEqual(importer.moved_norm_files(other, "origin", "ES"), set())
        with self.assertRaisesRegex(importer.ImportRefusedError, "not a remote's name"):
            importer.moved_norm_files(self.mirror, "--upload-pack=x", "ES")

    def test_a_run_that_cannot_fetch_main_is_refused_before_it_fetches_a_norm(self) -> None:
        shutil.rmtree(self.origin)
        with self.assertRaisesRegex(gitrepo.GitError, "git fetch"):
            self.collect(self.environ(batch()))
        self.assertEqual(self.site.requests, [])
        self.assertFalse(self.result.exists())

    def test_a_batch_is_started_by_hand_with_a_limit(self) -> None:
        refused = (
            ("issues", ISSUE),
            ("workflow_dispatch", batch(0)),
            ("workflow_dispatch", batch("ten")),
            ("workflow_dispatch", batch("-5")),
            ("workflow_dispatch", batch(10**7)),
            ("workflow_dispatch", {"inputs": {"limit": 5}}),
        )
        for name, event in refused:
            with self.subTest(name, event=event), self.assertRaises(job.JobError):
                job.read_batch(name, event)
        for given in ("250", 250, " 250 "):
            with self.subTest(given):
                self.assertEqual(
                    job.read_batch("workflow_dispatch", batch(given)), job.Batch("ES", 250)
                )
        only = {"inputs": {"jurisdiction": "ES"}}
        self.assertEqual(job.read_batch("workflow_dispatch", only), job.Batch("ES", 1000))


PDF = b"%PDF-1.7 made up\n%%EOF\n"
PDF_SHA256 = store.digest(PDF)
COPY = "https://news.example/a.pdf"
PLACE = {"warc_file": "crawl-data/a_1.warc.gz", "warc_offset": "700", "warc_length": "50"}


def kept(raw_sha256: str = PDF_SHA256, **inputs: str) -> dict[str, object]:
    given = {"raw_sha256": raw_sha256, "warc_file": "", "warc_offset": "", "warc_length": ""}
    return {"inputs": {**given, **inputs}}


class Copy(Run):
    def setUp(self) -> None:
        super().setUp()
        page = "https://laws.zz.example/acts/2025/7/en"
        archive = "https://web.archive.org/web/20261209090000"
        manual = {"verification": "manual", "raw_sha256": PDF_SHA256}
        importer_fixtures.write_entries(self.mirror, {**manual, "capture_url": f"{archive}/{page}"})
        commit(self.mirror)
        self.site = Site({f"{archive}id_/{page}": Response(body=PDF)})
        self.evidence = self.folder / "evidence"

    def test_a_run_keeps_the_raw_copy_and_gives_what_it_read_back(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = job.copy(
                self.mirror, f"local:{self.evidence}", self.environ(kept()), self.site.open
            )
        self.assertEqual(status, 0)
        self.assertEqual(store.LocalStore(self.evidence).get(PDF_SHA256), PDF)
        line = f"read back: key sha256/{PDF_SHA256}, {len(PDF)} bytes, SHA-256 {PDF_SHA256}\n"
        self.assertIn(line, out.getvalue())
        self.assertIn(line, self.summary.read_text(encoding="utf-8"))
        self.assertEqual(job.changed_files(self.mirror), [])

    def test_the_inputs_name_the_raw_copy_and_the_place_of_its_record(self) -> None:
        place = raw_copy.Place("crawl-data/a_1.warc.gz", range(700, 750))
        for event, wanted in (
            (kept(f" {PDF_SHA256} "), (PDF_SHA256, None, None)),
            (kept(**PLACE), (PDF_SHA256, place, None)),
            (kept(address=COPY), (PDF_SHA256, None, COPY)),
            ({"inputs": {"raw_sha256": PDF_SHA256}}, (PDF_SHA256, None, None)),
            ({"inputs": None}, ("", None, None)),
        ):
            with self.subTest(event):
                self.assertEqual(job.read_copy("workflow_dispatch", event), wanted)

    def test_a_place_that_is_not_whole_or_another_event_is_refused(self) -> None:
        for wrong in (
            {"warc_file": ""},
            {"warc_offset": ""},
            {"warc_length": ""},
            {"warc_file": "https://archive.example/a.warc.gz"},
            {"warc_offset": "-7"},
            {"warc_length": "9" * 13},
        ):
            with self.subTest(wrong), self.assertRaisesRegex(job.JobError, "place of a record"):
                job.read_copy("workflow_dispatch", kept(**{**PLACE, **wrong}))
        with self.assertRaisesRegex(job.JobError, "does not run on 'push'"):
            job.read_copy("push", kept())

    def test_an_address_that_is_not_one_https_link_alone_is_refused(self) -> None:
        for wrong in (
            {"address": "http://news.example/a.pdf"},
            {"address": f"{COPY}\n::notice::a line"},
            {"address": f"{COPY} {COPY}"},
            {"address": COPY, **PLACE},
        ):
            with self.subTest(wrong), self.assertRaisesRegex(job.JobError, "one https link"):
                job.read_copy("workflow_dispatch", kept(**wrong))

    def test_a_run_given_an_address_keeps_the_copy_and_says_so(self) -> None:
        manual = {"verification": "manual", "raw_sha256": PDF_SHA256, "capture_url": None}
        importer_fixtures.write_entries(self.mirror, manual)
        self.site = Site({COPY: Response(body=PDF)})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            event = self.environ(kept(address=COPY))
            job.copy(self.mirror, f"local:{self.evidence}", event, self.site.open)
        self.assertEqual(store.LocalStore(self.evidence).get(PDF_SHA256), PDF)
        self.assertIn(f"taken from {COPY}, an address given by hand\n", out.getvalue())

    def test_a_refused_copy_fails_the_run_and_says_why(self) -> None:
        for spec, asked, message in (
            ("r2", PDF_SHA256, "the R2 store needs CLOUDFLARE_ACCOUNT_ID"),
            (f"local:{self.evidence}", "0" * 64, "no snapshot with verification: manual"),
        ):
            err = io.StringIO()
            with (
                self.subTest(spec),
                mock.patch.dict(os.environ, self.environ(kept(asked)), clear=True),
                contextlib.redirect_stderr(err),
            ):
                status = job.main(["copy", "--store", spec, "--mirror", str(self.mirror)])
                self.assertEqual(status, 1)
                self.assertIn(f"refused: {message}", err.getvalue())
                self.assertIn(f"Refused: {message}", self.summary.read_text(encoding="utf-8"))
        self.assertFalse(self.evidence.exists())


class FakeApi:
    """The GitHub API: an answer for each method and path, and a log of every call."""

    def __init__(self, answers: Mapping[tuple[str, str], tuple[int, object]]) -> None:
        self.answers = dict(answers)
        self.calls: list[tuple[str, str, Mapping[str, object] | None]] = []

    def __call__(
        self, method: str, path: str, body: Mapping[str, object] | None
    ) -> tuple[int, object]:
        self.calls.append((method, path, body))
        return self.answers.get((method, path), (404, {"message": "Not Found"}))


REPO = "/repos/lefttocodify/open-world-texts"
BASE = "b" * 40
ANSWERS: dict[tuple[str, str], tuple[int, object]] = {
    ("GET", "/users/import-app%5Bbot%5D"): (200, {"id": 1234, "login": "import-app[bot]"}),
    ("GET", f"{REPO}/git/commits/{BASE}"): (200, {"sha": BASE, "tree": {"sha": "t0"}}),
    ("POST", f"{REPO}/git/trees"): (201, {"sha": "t1"}),
    ("POST", f"{REPO}/git/commits"): (201, {"sha": "c1"}),
    ("POST", f"{REPO}/git/refs"): (201, {"ref": f"refs/heads/{BRANCH}"}),
    ("POST", f"{REPO}/pulls"): (201, {"number": 8, "html_url": "https://github.com/x/pull/8"}),
    ("POST", f"{REPO}/issues/8/labels"): (200, [{"name": "kind: text"}]),
}


class Publish(Run):
    def setUp(self) -> None:
        super().setUp()
        self.prepare(self.environ(ISSUE, "issues"))
        self.fresh = importer_fixtures.mirror(self.folder / "fresh")
        self.publish_environ = {
            "GITHUB_REPOSITORY": "lefttocodify/open-world-texts",
            "GITHUB_SHA": BASE,
            "APP_SLUG": "import-app",
            "GITHUB_STEP_SUMMARY": str(self.summary),
        }

    def publish(self, api: FakeApi) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return job.publish(self.result, self.fresh, self.publish_environ, api)

    def test_publish_opens_the_pull_request_from_the_run_s_commit(self) -> None:
        api = FakeApi(ANSWERS)
        self.assertEqual(self.publish(api), 0)
        self.assertEqual(
            [(method, path) for method, path, _ in api.calls],
            [
                ("GET", "/users/import-app%5Bbot%5D"),
                ("GET", f"{REPO}/git/ref/heads/{BRANCH}"),
                ("GET", f"{REPO}/git/commits/{BASE}"),
                ("POST", f"{REPO}/git/trees"),
                ("POST", f"{REPO}/git/commits"),
                ("POST", f"{REPO}/git/refs"),
                ("POST", f"{REPO}/pulls"),
                ("POST", f"{REPO}/issues/8/labels"),
            ],
        )
        bodies = [body for _, _, body in api.calls]
        tree, made, ref, pull, labels = bodies[3:]
        assert tree is not None and made is not None and ref is not None and pull is not None
        self.assertEqual(tree["base_tree"], "t0")
        entries = tree["tree"]
        assert isinstance(entries, list)
        self.assertEqual([entry["path"] for entry in entries], WRITTEN)
        self.assertEqual({entry["mode"] for entry in entries}, {"100644"})
        first = (self.result / job.FILES / ARTICLE).read_text(encoding="utf-8")
        self.assertEqual(entries[0]["content"], first)
        message = str(made["message"])
        sign_off = "Signed-off-by: import-app[bot] <1234+import-app[bot]@users.noreply.github.com>"
        self.assertTrue(message.endswith(f"\n\n{sign_off}\n"))
        self.assertEqual(commit_msg.check_message(message), [])
        self.assertEqual((made["tree"], made["parents"]), ("t1", [BASE]))
        self.assertEqual(ref, {"ref": f"refs/heads/{BRANCH}", "sha": "c1"})
        self.assertEqual((pull["head"], pull["base"]), (BRANCH, "main"))
        self.assertEqual(pull["title"], f"feat(ES): import {NORM}, as updated on 2025-12-20")
        self.assertEqual(labels, {"labels": ["kind: text"]})
        self.assertIn("Opened https://github.com/x/pull/8.", self.summary.read_text("utf-8"))

    def test_a_branch_that_exists_already_opens_nothing(self) -> None:
        api = FakeApi({**ANSWERS, ("GET", f"{REPO}/git/ref/heads/{BRANCH}"): (200, {})})
        self.assertEqual(self.publish(api), 0)
        self.assertEqual([method for method, _, _ in api.calls], ["GET", "GET"])
        self.assertIn(f"The branch {BRANCH} exists already", self.summary.read_text("utf-8"))

    def test_publish_takes_only_new_snapshot_files_and_manifest_files(self) -> None:
        root = self.result / job.FILES
        for path, data in (
            (".github/workflows/x.yml", b"on: push\n"),
            ("tools/importer/importer.py", b"print()\n"),
            ("README.md", b"# A\n"),
            ("manifest/ES/norms/zz.jsonl", b"{}\n"),
            ("manifest/nowhere.json", b"{}\n"),
            ("ES/boe-a-2018-16672/articulo-unico@2018-12-07.es.txt", b"x\n"),
        ):
            with self.subTest(path):
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(data)
                api = FakeApi(ANSWERS)
                with self.assertRaises(job.JobError):
                    self.publish(api)
                self.assertEqual(api.calls, [])
                (root / path).unlink()
        (root / "manifest.json").write_bytes(b"\xff\xfe")
        with self.assertRaisesRegex(job.JobError, "not UTF-8"):
            self.publish(FakeApi(ANSWERS))
        (root / "manifest.json").unlink()
        (root / "manifest.json").symlink_to(root / ARTICLE)
        with self.assertRaisesRegex(job.JobError, "not a regular file"):
            self.publish(FakeApi(ANSWERS))
        (root / "manifest.json").unlink()
        (self.fresh / ARTICLE).parent.mkdir(parents=True)
        (self.fresh / ARTICLE).write_bytes(b"already\n")
        with self.assertRaisesRegex(job.JobError, "holds already"):
            self.publish(FakeApi(ANSWERS))

    def test_a_branch_the_import_does_not_make_is_refused(self) -> None:
        path = self.result / job.REQUEST
        details = json.loads(path.read_text(encoding="utf-8"))
        batch = "collection/ES/00-13-20261210T090000Z"
        path.write_text(json.dumps({**details, "branch": batch}), encoding="utf-8")
        api = FakeApi({**ANSWERS, ("GET", f"{REPO}/git/ref/heads/{batch}"): (200, {})})
        self.assertEqual(self.publish(api), 0)
        self.assertIn(f"The branch {batch} exists already", self.summary.read_text("utf-8"))
        for branch in ("main", "import/ES/../main", "import/ES/x y", "collection/ES/../x"):
            with self.subTest(branch):
                path.write_text(json.dumps({**details, "branch": branch}), encoding="utf-8")
                api = FakeApi(ANSWERS)
                with self.assertRaisesRegex(job.JobError, "not a branch"):
                    self.publish(api)
                self.assertEqual(api.calls, [])

    def test_an_answer_the_run_does_not_expect_stops_it(self) -> None:
        refused = (422, {"message": "Validation Failed"})
        api = FakeApi({**ANSWERS, ("POST", f"{REPO}/pulls"): refused})
        with self.assertRaisesRegex(
            job.JobError, r"the pull request: .* 422 \(Validation Failed\)"
        ):
            self.publish(api)
        api = FakeApi({**ANSWERS, ("GET", f"{REPO}/git/ref/heads/{BRANCH}"): (401, {})})
        with self.assertRaisesRegex(job.JobError, "answered 401"):
            self.publish(api)
        self.assertNotIn("POST", [method for method, _, _ in api.calls])

    def test_the_api_must_be_https(self) -> None:
        with self.assertRaises(job.JobError):
            job.github_api("http://api.github.com", "token")
        job.github_api("https://api.github.com", "token")


if __name__ == "__main__":
    unittest.main()
