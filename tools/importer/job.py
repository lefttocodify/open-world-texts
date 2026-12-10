"""Run the import in the import workflow, and open the pull request with what it wrote.

    python tools/importer/job.py prepare --laws ../laws --result "$RUNNER_TEMP/result"
    python tools/importer/job.py publish --result "$RUNNER_TEMP/result"

The workflow, .github/workflows/import.yml, runs prepare in one job and
publish in a second one, so that the job that reads fetched pages never holds
the key that writes to the repository. prepare reads the request from the
event that started the run, imports the norm into the checkout, and leaves
the files that changed, the commit message and the pull request's text in
the result folder. publish checks that folder again, then commits the files
on a new branch and opens the pull request through the GitHub API, with a
token of the mirror's GitHub App. README.md says how a maintainer starts a run.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import shutil
import sys
import textwrap
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mirror"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "store"))

import capture
import evidence
import fetch
import gitrepo
import importer
import layout
import r2
import registry
import store

ACCEPTED_LABEL = "source accepted"
"""The label a maintainer adds to a source request to have it imported."""
REQUEST_LABEL = "source request"
TEXT_LABEL = "kind: text"
BASE_BRANCH = "main"
APP_CONFIGURED = "APP_CONFIGURED"
"""Set by the workflow to true when the App's client id and private key are both set."""
APP_SETTINGS = ("APP_CLIENT_ID", "APP_PRIVATE_KEY")
NO_RESPONSE = "_No response_"
TARGET_MAX = 2000
RESULT_MAX = 64 * 1024 * 1024
"""The most bytes publish accepts in the files of one result."""
FILES, REQUEST, MESSAGE, BODY = "files", "request.json", "message.txt", "body.md"
WRAP = 72
BRANCH_RE = re.compile(r"import/[A-Za-z0-9-]+/[A-Za-z0-9-]+")
SHARD_RE = re.compile(r"manifest/(?P<folder>[^/]+)/(?:snapshots|norms|captures)/[0-9a-f]{2}\.jsonl")
PART_RE = re.compile(r"manifest/(?P<folder>[^/]+)\.json")
HEADING_RE = re.compile(r"^### (.+?)[ \t]*$", re.MULTILINE)
OK, CREATED, NOT_FOUND = 200, 201, 404


class JobError(Exception):
    """The run cannot go on: the request, the result or the API refuses it."""


@dataclass(frozen=True)
class Ask:
    """What a run was asked to import, and by whom."""

    jurisdiction: str
    target: str
    requested_by: str | None
    capture: bool
    issue: int | None
    """The source request the run came from; None for a run started by hand."""
    stored: bool = False
    """Cut the raw copy of the norm's current entry, from the evidence store, without fetching."""


def form_field(body: str, label: str) -> str | None:
    """Return the answer to one field of an issue form, or None when it was left empty.

    GitHub writes each field of an issue form as a heading, "### <label>",
    followed by the answer.
    """
    text = body.replace("\r\n", "\n")
    headings = list(HEADING_RE.finditer(text))
    for index, heading in enumerate(headings):
        if heading[1] != label:
            continue
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        answer = text[heading.end() : end].strip()
        return None if not answer or answer == NO_RESPONSE else answer
    return None


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _from_issue(event: Mapping[str, object]) -> Ask:
    """Read a source request that a maintainer accepted."""
    label, issue = event.get("label"), event.get("issue")
    if not isinstance(label, dict) or label.get("name") != ACCEPTED_LABEL:
        message = f"the run was not started by the label '{ACCEPTED_LABEL}'"
        raise JobError(message)
    if not isinstance(issue, dict):
        message = "the event has no issue"
        raise JobError(message)
    labels = issue.get("labels")
    items = labels if isinstance(labels, list) else []
    names = {item.get("name") for item in items if isinstance(item, dict)}
    if REQUEST_LABEL not in names:
        message = f"the issue is not a source request: it has no label '{REQUEST_LABEL}'"
        raise JobError(message)
    body = _text(issue.get("body"))
    user = issue.get("user")
    number = issue.get("number")
    return Ask(
        jurisdiction=form_field(body, "Jurisdiction") or "",
        target=form_field(body, "Official link") or "",
        requested_by=(_text(user.get("login")) if isinstance(user, dict) else "") or None,
        capture=True,
        issue=number if isinstance(number, int) else None,
    )


def read_request(event_name: str, event: Mapping[str, object]) -> Ask:
    """Read what to import from the event that started the run.

    A run started by hand takes the inputs of the workflow. A run started by
    the label "source accepted" on a source request takes the jurisdiction and
    the official link from the issue form, and the issue's author as the
    account that asked.

    Raises:
        JobError: the event is not one the workflow runs on, or the request
            lacks a jurisdiction or a link.
    """
    if event_name == "workflow_dispatch":
        given = event.get("inputs")
        inputs = given if isinstance(given, dict) else {}
        ask = Ask(
            jurisdiction=_text(inputs.get("jurisdiction")),
            target=_text(inputs.get("target")),
            requested_by=_text(inputs.get("requested_by")) or None,
            capture=inputs.get("capture", True) in (True, "true"),
            issue=None,
            stored=inputs.get("from_store", False) in (True, "true"),
        )
    elif event_name == "issues":
        ask = _from_issue(event)
    else:
        message = f"the import workflow does not run on {event_name!r}"
        raise JobError(message)
    if not ask.jurisdiction or not ask.target:
        message = "the request needs a jurisdiction and an official link or a norm's identifier"
        raise JobError(message)
    if len(ask.target) > TARGET_MAX or any(char.isspace() for char in ask.target):
        message = "the official link must be one link, on one line"
        raise JobError(message)
    return ask


def changed_files(mirror: Path) -> list[str]:
    """Return the files of a checkout that are new or changed since its commit, sorted.

    Raises:
        JobError: a file is gone, renamed or in conflict, which an import never makes.
        gitrepo.GitError: the folder is not a checkout.
    """
    output = gitrepo.run(
        mirror, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames"
    )
    changed: list[str] = []
    for entry in output.decode("utf-8").split("\0"):
        if not entry:
            continue
        state, path = entry[:2], entry[3:]
        if state not in ("??", " M", "M ", "MM", "A ", "AM"):
            message = f"{path}: '{state}' in git status, which an import never makes"
            raise JobError(message)
        changed.append(path)
    return sorted(changed)


def branch_name(report: importer.Report) -> str:
    """Return the branch of an import's pull request: one for each norm and raw copy."""
    folder = layout.folder_of(report.source.jurisdiction)
    return f"import/{folder}/{report.cut.norm.norm}-{report.copy.raw_sha256[:12]}"


def subject(report: importer.Report) -> str:
    """Return the subject of an import's commit, which is also the pull request's title."""
    norm = report.cut.norm
    updated = f", as updated on {norm.updated}" if norm.updated else ""
    return f"feat({report.source.jurisdiction}): import {norm.norm}{updated}"


def _paragraph(text: str) -> str:
    return "\n".join(textwrap.wrap(text, WRAP, break_long_words=False, break_on_hyphens=False))


def commit_message(report: importer.Report, ask: Ask) -> str:
    """Return an import's commit message, without the sign-off that publish adds."""
    cut, copy = report.cut, report.copy
    written = len(report.written)
    files = f"{written} new snapshot file{'s' if written != 1 else ''}"
    entry = "a new norm entry" if report.norm_file else "no new norm entry"
    paragraphs = [
        _paragraph(
            f"Cut from the publisher's page, fetched at {copy.page.fetched_at}, whose raw "
            f"copy is {copy.raw_sha256} in the evidence store:"
        )
        + f"\n{copy.page.url}",
        _paragraph(
            f"{cut.provisions} provisions and {len(cut.versions)} versions: {files} and "
            f"{entry}, and the manifest, written by the import workflow."
        ),
    ]
    if ask.issue is not None:
        paragraphs.append(f"Requested in #{ask.issue}.")
    return f"{subject(report)}\n\n" + "\n\n".join(paragraphs) + "\n"


def pull_request_body(report: importer.Report, ask: Ask, run_url: str | None) -> str:
    """Return the text of an import's pull request."""
    origin = f"Requested in #{ask.issue}." if ask.issue is not None else "Started by hand."
    if ask.stored:
        origin += " It cut the raw copy of the norm's current entry, read back from the store."
    run = f" The run: {run_url}" if run_url else ""
    lines = [
        f"The import workflow imported {report.cut.norm.norm} for "
        f"{report.source.jurisdiction}. {origin}{run}",
        "",
        "```text",
        *importer.summary(report),
        "```",
        "",
        "The mirror's checks judge this pull request like any other, and a maintainer "
        "reviews it. The text stays under its publisher's terms, which NOTICE gives with "
        "the credit the publisher asks for.",
    ]
    return "\n".join(lines) + "\n"


def missing_settings(environ: Mapping[str, str]) -> list[str]:
    """Return what a run lacks to keep raw copies and to open pull requests."""
    missing = [name for name in r2.ENVIRONMENT if not environ.get(name)]
    if environ.get(APP_CONFIGURED) != "true":
        missing.extend(APP_SETTINGS)
    return missing


def _append(name: str | None, text: str) -> None:
    """Add text to one of the files the runner reads after a step, when there is one."""
    if name:
        with Path(name).open("a", encoding="utf-8") as out:
            out.write(text)


MakeSteps = Callable[[str, bool, bool], importer.Steps]
"""Build the import's steps from a store spec, whether to ask for a capture, and whether to cut
the raw copy of the norm's current entry instead of fetching."""


def live_steps(mirror: Path, environ: Mapping[str, str]) -> MakeSteps:
    """Return what builds the steps of a real run: the store a spec names, and fetching."""

    def make(spec: str, capture_pages: bool, stored: bool) -> importer.Steps:
        keep = evidence.open_store(spec, mirror, environ)
        if stored:
            return importer.stored_steps(keep, mirror)
        return importer.fetching_steps(keep, mirror, capture_pages=capture_pages)

    return make


def _run_url(environ: Mapping[str, str]) -> str | None:
    if not environ.get("GITHUB_RUN_ID") or not environ.get("GITHUB_REPOSITORY"):
        return None
    server = environ.get("GITHUB_SERVER_URL", "https://github.com")
    return f"{server}/{environ['GITHUB_REPOSITORY']}/actions/runs/{environ['GITHUB_RUN_ID']}"


def prepare(
    mirror: Path,
    laws: Path,
    result: Path,
    environ: Mapping[str, str],
    make_steps: MakeSteps | None = None,
) -> int:
    """Import the norm a run was asked for, and leave what changed in the result folder.

    Without the evidence store's secrets or the mirror's GitHub App, the run is a dry
    run: it keeps the raw copy in a folder that ends with the run, asks for no
    capture, and opens no pull request. A run that cuts the raw copy the
    mirror keeps asks for no capture either: the page was fetched before.

    Raises:
        JobError, importer.ImportRefusedError and the errors of the import:
            the request or the import is refused.
    """
    event = json.loads(Path(environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    ask = read_request(environ.get("GITHUB_EVENT_NAME", ""), event)
    if result.exists() and any(result.iterdir()):
        message = f"{result} is not empty"
        raise JobError(message)
    if changed_files(mirror):
        message = f"the checkout in {mirror} has changes before the import"
        raise JobError(message)
    missing = missing_settings(environ)
    spec = evidence.R2 if not missing else f"{evidence.LOCAL}{result.parent / 'evidence'}"
    asks_capture = ask.capture and not ask.stored and not missing
    steps = (make_steps or live_steps(mirror, environ))(spec, asks_capture, ask.stored)
    request = importer.Request(ask.jurisdiction, ask.target, ask.requested_by)
    report = importer.import_norm(request, mirror, laws, steps)
    changed = changed_files(mirror)
    lines = importer.summary(report)
    result.mkdir(parents=True, exist_ok=True)
    if changed:
        for path in changed:
            target = result / FILES / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(mirror / path, target)
        details = {**asdict(ask), "norm": report.cut.norm.norm, "branch": branch_name(report)}
        details["title"] = subject(report)
        (result / REQUEST).write_text(json.dumps(details, indent=2) + "\n", encoding="utf-8")
        (result / MESSAGE).write_text(commit_message(report, ask), encoding="utf-8")
        body = pull_request_body(report, ask, _run_url(environ))
        (result / BODY).write_text(body, encoding="utf-8")
    publish = bool(changed) and not missing
    _append(
        environ.get("GITHUB_OUTPUT"),
        f"changed={str(bool(changed)).lower()}\npublish={str(publish).lower()}\n",
    )
    if not changed:
        verdict = "The mirror holds all of it already, so there is no pull request to open."
    elif publish:
        verdict = f"{len(changed)} files changed; the next job opens the pull request."
    else:
        verdict = (
            f"A dry run: {len(changed)} files changed, kept as this run's artifact. Nothing "
            f"was kept in the evidence store and no pull request is opened, because the "
            f"environment evidence lacks {', '.join(missing)}."
        )
    _append(
        environ.get("GITHUB_STEP_SUMMARY"),
        "## Import\n\n```text\n" + "\n".join(lines) + "\n```\n\n" + verdict + "\n",
    )
    print("\n".join([*lines, verdict]))
    return 0


def _refusal(path: str, mirror: Path) -> str | None:
    """Say why publish refuses a file of a result, or None when it takes it."""
    if path.startswith("/") or ".." in path.split("/") or "\\" in path:
        return "not a path inside the mirror"
    if path == layout.MANIFEST_FILE:
        return None
    for pattern in (PART_RE, SHARD_RE):
        match = pattern.fullmatch(path)
        if match is not None:
            folder_ok = layout.is_jurisdiction_folder(match["folder"])
            return None if folder_ok else "not a manifest file of a jurisdiction"
    try:
        layout.parse_snapshot_path(path)
    except layout.LayoutError:
        return "neither a snapshot file nor a manifest file"
    if (mirror / path).exists():
        return "a snapshot file the mirror holds already"
    return None


def read_result(result: Path, mirror: Path) -> dict[str, str]:
    """Read the files of a result, after checking each one again.

    The result comes from the job that read fetched pages, so publish trusts
    nothing in it: it takes only new snapshot files and manifest files, each a
    regular file of UTF-8 text. The mirror's checks then judge the pull
    request as they judge any other.

    Raises:
        JobError: a file is not one an import writes.
    """
    root = result / FILES
    files: dict[str, str] = {}
    total = 0
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            message = f"{relative}: not a regular file"
            raise JobError(message)
        if path.is_dir():
            continue
        reason = _refusal(relative, mirror)
        if reason is not None:
            message = f"{relative}: {reason}"
            raise JobError(message)
        data = path.read_bytes()
        total += len(data)
        if total > RESULT_MAX:
            message = f"the result is larger than {RESULT_MAX} bytes"
            raise JobError(message)
        try:
            files[relative] = data.decode("utf-8")
        except UnicodeDecodeError as error:
            message = f"{relative}: not UTF-8 text"
            raise JobError(message) from error
    if not files:
        message = "the result holds no files"
        raise JobError(message)
    return files


Api = Callable[[str, str, Mapping[str, object] | None], tuple[int, object]]
"""Send one request to the GitHub API, a method, a path and a JSON body, and return the
status and the JSON of the answer."""


def github_api(base_url: str, token: str) -> Api:
    """Return a client of the GitHub API that authenticates with a token.

    Raises:
        JobError: the API's address is not https.
    """
    parts = urlsplit(base_url)
    if parts.scheme != "https" or not parts.hostname:
        message = f"the GitHub API must be an https address, not {base_url!r}"
        raise JobError(message)
    host, prefix = parts.hostname, parts.path.rstrip("/")

    def call(method: str, path: str, body: Mapping[str, object] | None) -> tuple[int, object]:
        connection = http.client.HTTPSConnection(host, timeout=60)
        try:
            data = json.dumps(body).encode("utf-8") if body is not None else None
            connection.request(
                method,
                prefix + path,
                body=data,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "User-Agent": "open-world-texts-import",
                    "Content-Type": "application/json",
                },
            )
            response = connection.getresponse()
            raw = response.read()
        except (OSError, http.client.HTTPException) as error:
            message = f"{method} {path}: {error}"
            raise JobError(message) from error
        finally:
            connection.close()
        try:
            parsed: object = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            parsed = None
        return response.status, parsed

    return call


def _answer(answer: tuple[int, object], wanted: int, what: str) -> object:
    """Return the JSON of an answer with the status wanted.

    Raises:
        JobError: the API answered something else.
    """
    status, data = answer
    if status != wanted:
        detail = data.get("message") if isinstance(data, dict) else None
        message = f"{what}: the GitHub API answered {status}" + (f" ({detail})" if detail else "")
        raise JobError(message)
    return data


def _object(answer: tuple[int, object], wanted: int, what: str) -> dict[str, object]:
    """Return the JSON object of an answer with the status wanted.

    Raises:
        JobError: the API answered something else, or no object.
    """
    data = _answer(answer, wanted, what)
    if not isinstance(data, dict):
        message = f"{what}: the GitHub API answered with no object"
        raise JobError(message)
    return data


def _field(data: Mapping[str, object], *names: str) -> object:
    """Return a field of a JSON object, a level for each name, or None."""
    value: object = data
    for name in names:
        value = value.get(name) if isinstance(value, dict) else None
    return value


def publish(result: Path, mirror: Path, environ: Mapping[str, str], api: Api) -> int:
    """Commit a result's files on a new branch, from the run's commit, and open the pull request.

    Raises:
        JobError: the result or the API refuses.
    """
    files = read_result(result, mirror)
    details = json.loads((result / REQUEST).read_text(encoding="utf-8"))
    branch, title = str(details.get("branch")), str(details.get("title"))
    if BRANCH_RE.fullmatch(branch) is None:
        message = f"{branch!r} is not a branch the import makes"
        raise JobError(message)
    repo, base = f"/repos/{environ['GITHUB_REPOSITORY']}", environ["GITHUB_SHA"]
    bot = f"{environ['APP_SLUG']}[bot]"
    user = _object(api("GET", f"/users/{quote(bot)}", None), OK, f"the account {bot}")
    sign_off = f"Signed-off-by: {bot} <{user.get('id')}+{bot}@users.noreply.github.com>"
    status, _ = api("GET", f"{repo}/git/ref/heads/{quote(branch)}", None)
    if status == OK:
        verdict = f"The branch {branch} exists already, and so does its pull request."
        _append(environ.get("GITHUB_STEP_SUMMARY"), f"\n{verdict}\n")
        print(verdict)
        return 0
    if status != NOT_FOUND:
        message = f"the branch {branch}: the GitHub API answered {status}"
        raise JobError(message)
    commit = _object(api("GET", f"{repo}/git/commits/{base}", None), OK, f"the commit {base}")
    entries = [
        {"path": path, "mode": "100644", "type": "blob", "content": text}
        for path, text in files.items()
    ]
    tree = {"base_tree": _field(commit, "tree", "sha"), "tree": entries}
    made = _object(api("POST", f"{repo}/git/trees", tree), CREATED, "the tree")
    text = (result / MESSAGE).read_text(encoding="utf-8").rstrip("\n")
    new_commit = {"message": f"{text}\n\n{sign_off}\n", "tree": made.get("sha"), "parents": [base]}
    new = _object(api("POST", f"{repo}/git/commits", new_commit), CREATED, "the commit")
    ref = {"ref": f"refs/heads/{branch}", "sha": new.get("sha")}
    _object(api("POST", f"{repo}/git/refs", ref), CREATED, f"the branch {branch}")
    body = (result / BODY).read_text(encoding="utf-8")
    asked = {"title": title, "head": branch, "base": BASE_BRANCH, "body": body}
    pull = _object(api("POST", f"{repo}/pulls", asked), CREATED, "the pull request")
    labels = {"labels": [TEXT_LABEL]}
    _answer(api("POST", f"{repo}/issues/{pull.get('number')}/labels", labels), OK, "the label")
    verdict = f"Opened {pull.get('html_url')}."
    _append(environ.get("GITHUB_STEP_SUMMARY"), f"\n{verdict}\n")
    print(verdict)
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run a command and return the exit status."""
    parser = argparse.ArgumentParser(
        prog="python tools/importer/job.py", description=__doc__.splitlines()[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    first = commands.add_parser("prepare", help="import the norm a run was asked for")
    first.add_argument("--laws", type=Path, required=True, help="a checkout of open-world-laws")
    first.add_argument("--result", type=Path, required=True, help="the folder to leave it in")
    first.add_argument("--mirror", type=Path, default=importer.ROOT, help="the mirror's checkout")
    second = commands.add_parser("publish", help="open the pull request of a result")
    second.add_argument("--result", type=Path, required=True, help="the folder prepare left")
    second.add_argument("--mirror", type=Path, default=importer.ROOT, help="the mirror's checkout")
    arguments = parser.parse_args(argv)
    mirror = arguments.mirror.resolve()
    try:
        if arguments.command == "prepare":
            return prepare(mirror, arguments.laws, arguments.result, os.environ)
        token = os.environ.get("GH_TOKEN", "")
        api = github_api(os.environ.get("GITHUB_API_URL", "https://api.github.com"), token)
        return publish(arguments.result, mirror, os.environ, api)
    except (
        JobError,
        KeyError,
        gitrepo.GitError,
        importer.ImportRefusedError,
        registry.RegistryError,
        fetch.FetchError,
        capture.CaptureError,
        store.StoreError,
        OSError,
    ) as error:
        print(f"refused: {error}", file=sys.stderr)
        _append(os.environ.get("GITHUB_STEP_SUMMARY"), f"\nRefused: {error}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
