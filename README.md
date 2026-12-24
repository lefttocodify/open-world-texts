# Open World Texts

The text mirror of [Open World Laws](https://github.com/lefttocodify/open-world-laws): dated copies of the law texts that the project encodes, one file for each version of a provision in each language. Cells in the main repository quote these texts, and the main repository's checks compare every quote with the file it cites, at the mirror commit that its `texts-pin.toml` names.

Nothing here is legal advice or an official publication of any law: see [DISCLAIMER.md](DISCLAIMER.md).

## What is here

- **Snapshots.** One file per version of a provision in one language, in a folder per jurisdiction. Each holds the publisher's text as published, below a short front matter that says where it came from, when, under which licence, and the hash of the text.
- **The manifest.** `manifest.json` and `manifest/` list every snapshot and every norm with their hashes. They are generated, never written by hand, and a reader starts there.
- **Contract 1.** [`schemas/`](schemas/README.md) says exactly how these files are written and how to read them, with a JSON Schema and an example for each part.
- **Tools.** [`tools/mirror`](tools/mirror) checks the snapshots and the manifest, and writes the manifest. [`tools/text`](tools/text/README.md) is text extraction and normalisation, version 1: how a page becomes the text a snapshot stores, with an exact specification and test vectors. [`tools/store`](tools/store/README.md) keeps the raw copy of every fetched page in the evidence store, a local folder or Cloudflare R2, under its SHA-256. [`tools/importer`](tools/importer/README.md) is the import, with the adapter for Spain's official gazette. [`tools/licences.toml`](tools/licences.toml) lists the licences under which the mirror accepts text.
- **An invented example.** `ZZ/` and `ZZ--harbour/` hold Zedland and Harbour City, a country and a city that the project invents for examples and tests. Their texts say that they are invented.

## Layout

```text
<folder>/<provision>@<version>.<language>.md

ZZ/wage-act/3@2026-01-01.en.md              section 3 of Zedland's wage act, in English
ZZ/wage-act/3@2026-01-01.fr.md              the same version, in French
ZZ/wage-act/3@2027-01-01.en.md              the next version, an informative consolidated text
ZZ--harbour/wage-bylaw/2@2026-07-01.en.md   a provision of the city ZZ/harbour
```

The folder is the jurisdiction id, with `--` in place of its slash, so every jurisdiction, a city as much as a country, has its own folder at the top. The provision id is the publisher's own way of citing the provision, with a slash between levels, and the version is the day that wording came into force. [schemas/README.md](schemas/README.md) gives every rule.

## How text gets in

Text arrives in pull requests, and only from a publisher that the main repository's registry lists for the jurisdiction: from the official publisher wherever its own file can be had, live or in a web archive's capture, and from a secondary publisher only where it cannot, as [schemas/README.md](schemas/README.md#a-text-from-a-secondary-publisher) says.

- The import, [`tools/importer`](tools/importer/README.md), checks the link against the publishers that the main repository's registry approves for the jurisdiction, fetches the page, keeps the bytes it fetched in the evidence store under their SHA-256, cuts the text of each provision out of the page, and writes the new snapshot files, the norm's new entry, a cut entry that lists what the cut left out and why, a note entry for each wording that keeps the publisher's notes beside it, and the regenerated manifest. It refuses a second import of a version that would change its text. A publisher's format needs an adapter: Spain's official gazette has the first. The import workflow runs it on GitHub, when a maintainer starts it or accepts a source request, and opens a pull request with what it wrote.
- The collection workflow records the norms of a publisher's collection without cutting them, a batch of norm files in each pull request: the raw copy of each norm in the evidence store, and its norm entry. The corpus audit reads every norm's raw copy that way, while the mirror holds texts only for the norms someone asks for, which the import cuts later from the raw copy kept.
- When a page cannot be fetched or read by the workflow, a maintainer imports the text by hand, and its front matter says `verification: manual`. The raw copy can then come from a web archive's capture of the publisher's page, as [schemas/README.md](schemas/README.md#a-raw-copy-from-a-web-archive) says, and [the raw copy workflow](tools/importer/README.md#the-raw-copy-workflow) keeps it in the evidence store.
- The publisher's terms must let the mirror hold the text. [`NOTICE`](NOTICE) gives each publisher's terms and the credit it asks for.
- A maintainer reviews every text pull request, and CI checks it: the front matter against the schema, each file's name against its front matter, each text against its hash and its stored form, the manifest against a fresh build, and every commit against the rule below.

## Only added, never changed

Once a snapshot file is on `main`, it is never changed, renamed or removed, and neither is a norm entry, a capture entry, a cut entry or a note entry. A new wording is a new file, with a new version date. So a cell that quotes a provision, a version and a language will find the same bytes at every later commit of the mirror, and moving the pin forward never breaks a quote. A web-archive capture that succeeds after the import is a capture entry added beside the snapshot, never a change to it. The `mirror` check rejects a pull request in which any commit changes, renames or removes a snapshot file, a norm entry, a capture entry, a cut entry or a note entry.

There are two exceptions. The first is a takedown: in one commit, a maintainer cuts a file's text out, keeps its front matter with the link, the version and the hash, records the file, the day and the reason in `takedowns.json`, and removes the words of the publisher's notes on that provision from its note entries, as [SECURITY.md](SECURITY.md) says. Git history still holds a text taken down this way.

The second is a [marker](schemas/README.md#markers), a file that says that the mirror holds no wording of a provision from a day. It holds no text, so no quote can break: when the text is found later, the wording can take the marker's place.

## Consolidated texts are informative

Many publishers offer consolidated texts: a norm with its later amendments worked in, kept up to date for information. The authentic text is what the official gazette published. The mirror stores a consolidated text with `authentic: false` and a link to the gazette issue its wording comes from, and it stays informative: no later file or tool marks it authentic, and anything built on the mirror shows it as informative.

## Ask for a source

If the mirror lacks a provision you need, or a newer version of one, [ask for a source](https://github.com/lefttocodify/open-world-texts/issues/new?template=request-source.yml). Give the jurisdiction id, a link to the text, the provisions you need and why. The link is on a domain of a publisher that the registry lists for the jurisdiction: the official publisher's wherever the text can be had there, live or in a web archive's capture, and a secondary publisher's only where it cannot. Only text from a publisher the registry lists, under terms that allow it, can be imported.

## Run the checks

```sh
uvx --python 3.12 pre-commit run --all-files                                # lint
uv run --python 3.12 --no-project python tools/ci/checks.py tests            # unit tests
uv run --python 3.12 --no-project python tools/mirror check --base main      # the mirror check
uv run --python 3.12 --no-project python tools/mirror manifest               # write the manifest
```

The tools use the Python standard library only. [docs/style.md](docs/style.md) has the rules for commits and code, and [CONTRIBUTING.md](CONTRIBUTING.md) says what a pull request here may contain.

## Licences

The tools are under the Apache License 2.0, in [LICENSE](LICENSE). The front matter, the manifest, the schemas and the documentation are under Creative Commons Attribution 4.0, in [LICENSE-DATA](LICENSE-DATA). The law text itself is not the project's: it stays under its publisher's terms, which [NOTICE](NOTICE) gives for each jurisdiction.
