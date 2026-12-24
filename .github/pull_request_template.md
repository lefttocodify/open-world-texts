# Text

<!-- A text pull request adds law text and nothing else: new snapshot files, new norm entries, and the manifest written by `python tools/mirror manifest`. It changes, renames or removes no snapshot file and no norm entry, except that a wording may take the place of a marker. A change to the contract, the tools, CI or the documents is maintenance: replace this template with what it changes and how it was checked. -->

## Source

- Jurisdiction:
- Publisher and link: <!-- the publisher, by its name in the main repository's registry, and the page the text was taken from -->
- Licence: <!-- its id in tools/licences.toml -->
- Asked for in: <!-- the source request issue, or "the project's own import" -->

## Provisions added

<!-- Each provision id, version and language. For a manual import, say why the import workflow could not fetch or read the page. For a text from a secondary publisher, say where the official file was looked for, live and in web archives. -->

## Checks

- [ ] `python tools/mirror check --base main` passes
- [ ] `uvx --python 3.12 pre-commit run --all-files` passes
- [ ] Each text is the publisher's wording, in the stored form, with nothing added or left out
- [ ] Each consolidated or other informative text says `authentic: false`
- [ ] Each text from a secondary publisher is one whose official file could not be had, and says `tier: secondary`
- [ ] Every commit carries the account owner's sign-off line
