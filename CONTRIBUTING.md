# Contributing

The text mirror takes two kinds of pull request: text, and maintenance.

## Text

A text pull request adds law text and nothing else:

- new snapshot files in the jurisdiction's folder, each holding the publisher's wording in the stored form that [schemas/README.md](schemas/README.md) describes;
- new norm entries, for the norms those snapshots belong to, or for norms the collection records without their texts;
- new capture entries, for web-archive captures made after the import of a page;
- new cut entries, which say what each cut of a norm's raw copy left out, and why;
- new note entries, which keep the publisher's notes beside each wording;
- the manifest, written by `python tools/mirror manifest` in the same commit.

It never changes, renames or removes a snapshot file, a norm entry, a capture entry, a cut entry or a note entry. A new wording is a new file with a new version date, unless it takes the place of a [marker](schemas/README.md#markers). Use the [pull request template](.github/pull_request_template.md).

Most text comes from the import workflow, so to get a text into the mirror, [ask for a source](https://github.com/lefttocodify/open-world-texts/issues/new?template=request-source.yml) rather than writing the files yourself. A maintainer who accepts the request adds the label `source accepted`, and the workflow opens the pull request. A maintainer imports by hand when the workflow cannot fetch or read a page.

## Maintenance

Changes to contract 1, the tools, CI or the documents. A change to the contract updates its schema, its example, `schemas/README.md` and the tools that read it, in one pull request. Open an issue first for anything larger than a fix. To bring in the texts of a publisher whose pages the import cannot read yet, follow [tools/importer/SKILL.md](tools/importer/SKILL.md).

Security problems and takedown requests go privately to the maintainers, as [SECURITY.md](SECURITY.md) says, not in an issue here.

## Every pull request

- Sign off every commit with `git commit -s`. The sign-off is the Developer Certificate of Origin: the person named has the right to contribute the change.
- Run the checks before you push:

  ```sh
  uvx --python 3.12 pre-commit run --all-files
  uv run --python 3.12 --no-project python tools/ci/checks.py tests
  uv run --python 3.12 --no-project python tools/mirror check --base main
  ```

- Follow [docs/style.md](docs/style.md): one change per commit, each commit passing every check on its own, and messages in its format.
