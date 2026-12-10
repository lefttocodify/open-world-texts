# Text

<!-- A text pull request adds law text and nothing else: new snapshot files, new norm entries, and the manifest written by `python tools/mirror manifest`. It changes, renames or removes no snapshot file and no norm entry. A change to the contract, the tools, CI or the documents is maintenance: replace this template with what it changes and how it was checked. -->

## Source

- Jurisdiction:
- Publisher and official link:
- Licence: <!-- its id in tools/licences.toml -->
- Asked for in: <!-- the source request issue, or "the project's own import" -->

## Provisions added

<!-- Each provision id, version and language. For a manual import, say why the import workflow could not fetch or read the page. -->

## Checks

- [ ] `python tools/mirror check --base main` passes
- [ ] `uvx --python 3.12 pre-commit run --all-files` passes
- [ ] Each text is the publisher's wording, in the stored form, with nothing added or left out
- [ ] Each consolidated or other informative text says `authentic: false`
- [ ] Every commit carries the account owner's sign-off line
