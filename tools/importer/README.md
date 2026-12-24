# The import

The one way text comes into the mirror from a publisher. Given a jurisdiction and a link to a publisher's page, or a norm's identifier, the import checks the link against the jurisdiction's approved publishers, fetches the page, keeps its bytes in the evidence store, cuts the text into provisions and versions, and writes the snapshot files, the norm entry, the cut entry and the note entries, which the mirror's own checks then judge. The link is on a domain of a publisher that the main repository's registry lists for the jurisdiction: the official publisher's wherever the text can be had there, and a secondary publisher's only where it cannot, as [schemas/README.md](../../schemas/README.md#a-text-from-a-secondary-publisher) says.

- [`importer.py`](importer.py) is the command and the import itself.
- [`collection.py`](collection.py) chooses the norms of a collection that a run records without cutting them.
- [`job.py`](job.py) runs it in the import workflow and opens the pull request.
- [`registry.py`](registry.py) reads a jurisdiction's approved publishers from the main repository.
- [`fetch.py`](fetch.py) fetches a page within the approved domains and the limits.
- [`capture.py`](capture.py) asks a public web archive for a capture of a page.
- [`raw_copy.py`](raw_copy.py) keeps the raw copy of a manual import, taken from its capture, in the evidence store, and [`warc.py`](warc.py) reads a capture's bytes out of a WARC file.
- [`manual_copy.py`](manual_copy.py) takes [the raw copy of a manual import](#help-for-a-manual-import) from its capture before the text is cut, and [`manual_compare.py`](manual_compare.py) shows where the words of its snapshots differ from a PDF raw copy.
- [`adapter.py`](adapter.py) says what a publisher format gives the import, and [`boe.py`](boe.py) is the first one: Spain's official gazette.
- [`boe_item.py`](boe_item.py) reads a norm as Spain's gazette first published it, for a norm of which the agency holds no consolidated text.
- [`correction.py`](correction.py) puts the changes of a correction of errors of Spain's gazette into the articles it corrects, for a manual import.
- [`goc_ids.py`](goc_ids.py) names the provisions of a norm of Cuba's gazette, which a person imports by hand, since no adapter reads its PDF files.

They use the Python standard library only, except that `manual_compare.py` reads PDF files with a library of its own, with the mirror's tools in [`../mirror`](../mirror), extraction and normalisation in [`../text`](../text/README.md), and the evidence store in [`../store`](../store/README.md).

## Run it

```sh
# Import one norm, by its identifier or by a link to its page.
uv run --python 3.12 --no-project python tools/importer/importer.py import ES BOE-A-2015-11430 \
  --laws ../open-world-laws --store local:../evidence
uv run --python 3.12 --no-project python tools/importer/importer.py import ES \
  'https://www.boe.es/buscar/act.php?id=BOE-A-2015-11430' --laws ../open-world-laws --store r2 --capture

# Import a norm as the gazette first published it, by the link of its item.
uv run --python 3.12 --no-project python tools/importer/importer.py import ES \
  'https://www.boe.es/diario_boe/xml.php?id=BOE-A-1980-720' --laws ../open-world-laws --store r2 --capture

# List every norm of a jurisdiction's collection.
uv run --python 3.12 --no-project python tools/importer/importer.py norms ES --laws ../open-world-laws

# Cut the raw copy that a norm's current entry names, from the evidence store, without fetching.
uv run --python 3.12 --no-project python tools/importer/importer.py import ES BOE-A-2015-11430 \
  --laws ../open-world-laws --store r2 --stored

# Ask again for a capture of the page a raw copy came from, and record it.
uv run --python 3.12 --no-project python tools/importer/importer.py capture ES <raw_sha256>

# Add the note entries of the wordings held, each read from its raw copy, without fetching.
uv run --python 3.12 --no-project python tools/importer/importer.py notes ES --store r2

# Add the corrected wordings of a norm held as first published, from its stored raw copies, without fetching.
uv run --python 3.12 --no-project python tools/importer/importer.py corrected ES BOE-A-1977-7445 --store local:../evidence
```

| Option | What it does |
| --- | --- |
| `--laws <folder>` | A checkout of [open-world-laws](https://github.com/lefttocodify/open-world-laws), whose registry approves the publishers. Required. |
| `--store <spec>` | The evidence store: `local:<folder>`, or `r2` with its three variables in the environment, as [the store's README](../store/README.md) says. Required. |
| `--capture` | Ask a public web archive for a capture of the fetched page. |
| `--requested-by <account>` and `--requested-by-id <number>` | The GitHub account that asked for the import, by its login and its numeric id as its request gave them, recorded in each new file's `requested_by` and `requested_by_id`. The two go together. Without them, `requested_by` is empty and `requested_by_id` absent: the project's own import. |
| `--raw <file>` and `--fetched-at <time>` | Cut a raw copy saved earlier instead of fetching the page: for dry runs. `--fetched-at` is when the copy was fetched, `YYYY-MM-DDTHH:MM:SSZ`, and it cannot go with `--capture`. The records of other norms that the cut of a [first publication](#spain-a-norm-as-the-gazette-first-published-it) reads are fetched. |
| `--stored` | Cut the raw copy that the norm's current entry names, read back from the evidence store, instead of fetching the page. The page is taken to be fetched from the entry's `url` at its `fetched_at`, so the import writes the same snapshot files that a fetch of the same bytes at that time writes, and no new norm entry. This is how a norm that [the collection](#the-collection) recorded is cut later. For a first publication, the records of other norms its cut reads are the ones the entry lists in `related`, read back from the store too. It refuses a norm with no norm entry, and cannot go with `--raw`, `--fetched-at` or `--capture`. |
| `--mirror <folder>` | The checkout of this repository to write to; this one by default. |

The command prints a summary and exits with 0, or prints a line that starts `refused:` and exits with 1. A refused import leaves the mirror as it was. The raw copy may stay in the evidence store, which only ever adds copies.

## The import workflow

[`.github/workflows/import.yml`](../../.github/workflows/import.yml) runs the import on GitHub and opens a pull request with what it wrote, which CI then checks like any other. [`job.py`](job.py) holds its logic.

- **Starting it.** A maintainer starts it by hand, from the repository's Actions tab, with the jurisdiction, the link or the norm's identifier, the account that asked for the text, if any, by its login and its numeric id as its request gives them, and whether to ask for a capture. With `from_store`, the run cuts the raw copy of the norm's current entry from the evidence store, as `--stored` does, instead of fetching the page. Such a run asks for no capture, since the page was fetched before, and a dry run has no store to read it from. Or a maintainer accepts a source request by adding the label `source accepted` to it: the run then takes the jurisdiction and the link from the issue form, records the issue's author, by the login and the numeric id the event gives, in `requested_by` and `requested_by_id`, asks for a capture, and links the pull request to the issue. Only the workflow on `main` runs.
- **Two jobs.** `import` checks out this repository and the registry of the main repository, which is public, imports the norm into the checkout, and keeps what changed as an artifact of the run. `pull request` takes that artifact, checks again that it holds only new snapshot files and manifest files of UTF-8 text, commits them on a new branch from the commit the run started from, and opens the pull request with the label `kind: text`. The branch is `import/<folder>/<norm>-<raw>`, where `<raw>` is the first 12 characters of the raw copy's SHA-256. The job that reads fetched pages never holds the key that writes to the repository, and neither job holds a key to any other repository.
- **The environment `evidence`.** Both jobs run in it, so its protection rules apply to every run. It holds the settings below. The mirror's GitHub App opens the pull request, rather than the workflow's own token, because GitHub starts no workflow for a pull request opened with that token, and CI must run on it. The App is installed on this repository only, so its key can act on nothing else. The main repository has an App of its own, whose settings take the same names with other values.

| Name | Kind | What it is |
| --- | --- | --- |
| `CLOUDFLARE_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | secrets | The evidence store's account and token, as [the store's README](../store/README.md) says. |
| `APP_CLIENT_ID` | secret | The client id of the mirror's GitHub App: a GitHub App installed on this repository only, which may write contents and pull requests. |
| `APP_PRIVATE_KEY` | secret | A private key of the App. |

- **Until they exist.** Without the store's secrets or the App, a run is a dry run. It fetches and cuts the page, keeps the raw copy in a folder that ends with the run, asks for no capture, keeps what it would add as an artifact of the run, says in its summary what is missing, and opens nothing.
- **Once more.** A run for a norm and a raw copy whose branch exists already opens nothing; to import that raw copy again after its pull request was closed, delete the branch first. A run that finds everything in the mirror already opens nothing either. A refused import fails the run, and its summary says why.

## The raw copy workflow

A person who imports a text by hand can take its raw copy from [a web archive's capture](../../schemas/README.md#a-raw-copy-from-a-web-archive), and holds no key to the evidence store. [`.github/workflows/raw-copy.yml`](../../.github/workflows/raw-copy.yml) puts that raw copy there: it takes the original bytes from the same capture again and keeps them. [`job.py`](job.py) and [`raw_copy.py`](raw_copy.py) hold its logic. It opens no pull request and changes nothing in the repository.

- **When.** Once the text is on `main`, one run for each raw copy that its snapshots, or `related` in its norm entry, name and the store does not hold yet.
- **Starting it.** A maintainer starts it by hand, from the repository's Actions tab or as below, with the `raw_sha256` that they give. For a capture in Common Crawl, the run also takes the place of the capture's record, which the link in `capture_url` answers with: `warc_file` is its `filename`, `warc_offset` its `offset` and `warc_length` its `length`. Only the workflow on `main` runs.
- **What it keeps.** Only a file whose SHA-256 is the `raw_sha256` of a snapshot on `main` whose `verification` is `manual`, or one that the import's norm entry names in `related`, as said below. The file of a snapshot comes from the capture that the snapshot links, in an archive listed under `[[manual.archives]]` in [`tools/import.toml`](../import.toml), where `bytes_url` is the form of the link to a capture's original bytes. The file is those bytes with any content coding that the archive recorded undone, as [the raw copy](../../schemas/README.md#a-raw-copy-from-a-web-archive) is. Where the Wayback Machine gives them in the gzip coding, the run unpacks them, within the size limit of [fetching](#fetching), and it refuses any other coding. A record in Common Crawl holds the file already, since the crawler undoes the coding before it writes the record. It has to be the record of that page at that time, and to hold the whole of an answer 200. Anything else fails the run, and nothing is stored.
- **Where the snapshots link no capture.** The run takes the `address` of a copy, which the maintainer gives, and keeps the file on the same condition: its SHA-256 is the `raw_sha256` of those snapshots. The run checks that before it asks the store anything. The address and every redirect must be https, the limits of [fetching](#fetching) hold, on any domain, and the file is not opened or unpacked. The log says that the address was given by hand. The snapshots do not change: they go on naming the publisher that the text came from. Where a snapshot links a capture, the run refuses an address.
- **Where only `related` names the file.** A person who imports a text by hand may also have read the publication of another norm, such as a correction of errors, that no snapshot was cut from. The [norm entry](../../schemas/README.md#texts-norm-entry2-a-line-of-manifestfoldernormsxxjsonl) on `main` then names that file in `related`, with its `raw_sha256` and no link to a capture. The run takes it from an `address`, on the conditions above, and fails without one: it builds no link of its own. The norm entry has to be of a manual import: a snapshot of the same norm, with `verification: manual`, was cut from the entry's own raw copy. The log names that norm.
- **Only added.** If the store holds the raw copy already, the run stores nothing, and says so. It fetches nothing either, unless it was given an address.
- **Read back.** Either way, the run ends by reading the raw copy back from the store. Its log and its summary give the key, the size and the SHA-256 of what came back. Anyone can then fetch the raw copy at the store's [public address](../store/README.md#settings).
- **The environment `evidence`.** The job runs in it, with the store's three secrets that [the import](#the-import-workflow) uses. Without them the run fails: it has no dry run.

```sh
# A capture in the Wayback Machine.
gh workflow run raw-copy.yml -f raw_sha256=<raw_sha256>

# A capture in Common Crawl.
gh workflow run raw-copy.yml -f raw_sha256=<raw_sha256> \
  -f warc_file=<filename> -f warc_offset=<offset> -f warc_length=<length>

# A copy at an address, where the snapshots link no capture or only related names the file.
gh workflow run raw-copy.yml -f raw_sha256=<raw_sha256> -f address=<https address>
```

## Help for a manual import

Two commands help a person who imports a text by hand, whoever its publisher. Neither cuts a text, names a provision or writes in the mirror, and neither the import nor its workflow uses them. The snapshots stay `verification: manual`, and the person still compares them with the publisher's page.

### Take the raw copy

[`manual_copy.py`](manual_copy.py) takes the raw copy from [a web archive's capture](../../schemas/README.md#a-raw-copy-from-a-web-archive), keeps it in the evidence store, and prints what the front matter says of it, as JSON. [The raw copy workflow](#the-raw-copy-workflow) takes the same file again later, once the text is on `main`.

```sh
uv run --python 3.12 --no-project python tools/importer/manual_copy.py CU \
  https://www.gacetaoficial.gob.cu/sites/default/files/goc-2019-ex5_0.pdf \
  --capture https://web.archive.org/web/20261015001003/https://www.gacetaoficial.gob.cu/sites/default/files/goc-2019-ex5_0.pdf \
  --laws ../open-world-laws --store local:../evidence
```

- **The page** is the publisher's own link, on a domain that the registry lists for the jurisdiction, under a licence of class `open`. It is only checked: the command never asks the publisher's site for anything.
- **The capture** is of that very link, in an archive listed under [`[[manual.archives]]`](../import.toml), in the form that `capture_url` takes. For one in Common Crawl, `--warc-file`, `--warc-offset` and `--warc-length` give the place of its record, as for the raw copy workflow. The person finds the capture: the command searches no archive.
- **What it refuses**, with nothing kept: a link that is not as above, before any request; an archive that gives another capture than the one asked for, as the Wayback Machine does by a redirect; a record of another page or time, of an answer other than 200, or of a part of the page; an empty file; and whatever [fetching](#fetching) refuses.
- **What it prints.** The front matter's fields `publisher`, `url`, `retrieved`, `tier`, `licence`, `verification`, `raw_sha256`, `fetched_at`, `capture` and `capture_url`; then `taken_from`, `bytes` and `evidence_key`, which say where the file came from, its size, and its key in the store, read back from there. A page of a secondary publisher gives `tier: secondary`, and whether its copy may be used is still for the person to settle, by [the contract's rule](../../schemas/README.md#a-text-from-a-secondary-publisher).

### Compare the words with a PDF file

[`manual_compare.py`](manual_compare.py) compares snapshot files with the PDF file that their `raw_sha256` names in the evidence store.

```sh
uv run --script tools/importer/manual_compare.py --store local:../evidence \
  CU/goc-2019-406-ex5/articulo-1@2019-04-10.es.md
```

- **What it shows.** For each snapshot, the pages of the nearest passage, counted from the file's first page, each place where the words differ, and the PDF's words right before and after the passage. The exit status is 0 when no words differ but for running heads, 1 when some do, and 2 when it cannot compare.
- **What is no difference.** White space, as in [the matching form](../text/README.md#the-matching-form). A hyphen at the end of a line inside a word is taken as the snapshot writes the word, since the file does not always say whether it belongs there. A running head is printed, and not counted as a difference: words that stand at the same place near the start or the end of at least a quarter of the file's other pages, whatever their numbers.
- **What it cannot show.** Whether a snapshot starts and ends where the provision does, which the words before and after help to see; paragraphs; and anything that is not in the file's text layer, which can itself differ from what the page prints. A file of scanned pages has none, and is refused. So "same words" does not replace reading the page.
- **Its library.** It reads PDF files with [pypdfium2](https://pypi.org/project/pypdfium2/), pinned in the script and, with the hash of each file, in `manual_compare.py.lock`. `uv run --script` installs it for this script alone. After a change of the version, `uv lock --script tools/importer/manual_compare.py` writes the lock again. The test that reads a real PDF file is skipped where the library is not installed, as in CI. To run it:

  ```sh
  uv run --python 3.12 --no-project --with pypdfium2==5.15.2 \
    python -m unittest discover -s tools/importer/tests -p test_manual_compare.py
  ```

## What an import does

In this order, and it stops at the first refusal:

1. **Who asked.** `--requested-by`, when given, must be a GitHub account name: letters, digits and single hyphens, at most 39 characters, not starting or ending with a hyphen. `--requested-by-id` must come with it, a whole number from 1: the account's numeric id, which stays its own when it changes its login. Neither the import nor the workflow ever looks a login up, since a login that an account gives up can be taken by another one, so the id is the one the request came with.
2. **The registry.** It reads the jurisdiction's approved publishers from the main repository, as [the registry](#the-registry) says, and refuses a jurisdiction with no entry.
3. **The publisher format.** A jurisdiction's pages are cut by its adapter. Only `ES` has one so far. A link to a norm as its gazette first published it, or the identifier of a norm whose current entry is of such a page, is cut by the jurisdiction's format for [first publications](#spain-a-norm-as-the-gazette-first-published-it) instead; so a norm is imported that way the first time by its item's link. The texts of any other jurisdiction come in by hand, as [CONTRIBUTING.md](../../CONTRIBUTING.md) says.
4. **The link.** A link must be on the jurisdiction's approved list before anything is fetched. The adapter finds the norm the link names, and refuses a link that names none. A norm's identifier is checked against the publisher's own form. The page the import fetches is the adapter's link for that norm, which must also be on an approved domain.
5. **The licence.** The publisher's licence must be in [`tools/licences.toml`](../licences.toml) with the class `open`.
6. **The fetch.** See [Fetching](#fetching).
7. **The raw copy.** The bytes as fetched go into the evidence store under their SHA-256, which is the `raw_sha256` of every file cut from them.
8. **The capture.** With `--capture`, the import asks a public web archive for a capture of the fetched page and records `capture: captured` with the capture's link, or `capture: failed`. A capture made before the page was fetched, which the archive can give back instead of making one, is no capture of the fetched page, and is recorded as `capture: failed`, with no link. A failed capture never stops the import; a capture made later is a capture entry, as [schemas/README.md](../../schemas/README.md) says. Without `--capture`, it records `capture: none`.
9. **The cut.** For a first publication, the import first gets the records of other norms that the cut reads, keeps each in the evidence store under its SHA-256, and refuses the import when one cannot be fetched. The adapter reads the page as data and returns the norm entry's facts and each provision's versions, their text extracted and normalised (version 1 of each, in [`../text`](../text/README.md)). A page that is not one the adapter knows, or that is the page of another norm, is refused. The summary lists the adapter's remarks on what it could not cut cleanly, and counts by reason each block and version it left out.
10. **One text per version.** A version the mirror does not hold is a new file. A version the mirror holds with the same text is left as it is: its file is not rewritten, so its front matter keeps the fetch it came from. A version the mirror holds with another text refuses the whole import, and nothing is written: a second import of a version may never change its text. A version taken down, whose file keeps only its front matter, refuses it the same way, and so does a [marker](../../schemas/README.md#markers) where the mirror holds a wording, or a wording where it holds a marker.
11. **A text taken down.** A new version is not written when the version right before or right after it, in the order of their days, is a file [taken down](../../schemas/README.md#takedowns) that held the same text: a file taken down keeps the hash of the text it held, and the mirror's checks refuse two versions in a row with one text. The version is left out with a remark, as `repeats-taken-down`. The twenty-seventh additional provision of `BOE-A-2015-11724` is one: its file of 1 June 2024 dated its repeal from a day that never applied, and was taken down, so its repeal of 1 November 2024, which has the same words, is left out, and the provision ends at the file taken down.
12. **The norm entry.** A new norm entry records this fetch, unless the norm's current entry, the one with the latest `fetched_at`, names the same raw copy and, for a first publication, lists the same raw copies of the records its cut read. The entry of a first publication gives `first_published` and lists those records in `related`, each with its link, its raw copy and when it was fetched. A page that changes and then changes back gains an entry each time, so the current entry is always the page as last fetched.
13. **The cut entry.** A new [cut entry](../../schemas/README.md#texts-cut-entry2-a-line-of-manifestfoldercutsxxjsonl) records what this cut left out: each block of a provision and each version of one that the adapter or the import left out, with its block's id and title, its provision id, the version's day, a reason and the remark, and the time of the cut as `cut_at`. It is added unless the latest cut entry of this raw copy lists the same, so a cut that leaves out nothing has an entry with an empty list. The record for a norm is the latest cut entry of its current entry's raw copy: what a cell's author reads to see that a provision, or a version of one, is missing, and why.
14. **The note entries.** A new [note entry](../../schemas/README.md#texts-note-entry1-a-line-of-manifestfoldernotesxxjsonl) records the agency's notes beside each wording that the cut gives from a consolidated text, as [Notes](#notes) says: for each version it writes, and for each version the mirror holds with the same text, unless that wording's latest note entry gives the same notes. Its `read_at` is the time of the cut. A marker gets none, and a first publication none at all. Once a file of a provision has been [taken down](../../schemas/README.md#takedowns), the notes of the provision's later entries give no text.
15. **The checks.** The new files and the entries are written, then the mirror's own tool writes the manifest and checks the mirror: `tools/mirror manifest`, then `tools/mirror check`. If the checks find a problem, everything the import wrote is undone, the manifest is written again, and the import is refused.

Each new snapshot file says `verification: fetched`, and takes its publisher, tier and licence from the registry, its `url` from the page as fetched, and `retrieved` from the day of `fetched_at`. A snapshot cut from a first publication also says `first_published: true`.

## The registry

[`registry.py`](registry.py) reads a jurisdiction's entry in the registry of the main repository: the file `OWL/World/<folder>/jurisdiction.toml` of a checkout of [open-world-laws](https://github.com/lefttocodify/open-world-laws), in contract `jurisdiction/1`. The folder is the jurisdiction id written as the registry writes it: codes as they are, the hyphen of a subdivision code as a folder break, slugs in upper camel case, and a part that starts with a digit prefixed with `N`. So `ES` is `ES`, `JP-13` is `JP/N13`, `US-WA/seattle` is `US/WA/Seattle` and `INT-ohada` is `INT/Ohada`.

Each publisher in the entry has a name, a tier (`official` or `secondary`), the domains its pages are on, and a licence. An entry that is missing, is not TOML, is in another contract, names another jurisdiction, or lists a publisher without one of these is refused.

A link is on the approved list when it is `https`, on the default port, with no user name or password, and its host is exactly one of the domains of a publisher in the entry. A subdomain of an approved domain is not approved.

## Fetching

[`fetch.py`](fetch.py) fetches one page, with the limits in the `[fetch]` table of [`tools/import.toml`](../import.toml):

```toml
[fetch]
max_bytes = 134217728  # the largest page kept, 128 MiB
timeout = 120          # seconds for the whole fetch, redirects included
max_redirects = 5
```

- Every link it opens, each redirect included, must be `https` on one of the jurisdiction's approved domains. A redirect anywhere else is refused, and not followed.
- It follows at most `max_redirects` redirects (301, 302, 303, 307 and 308).
- A page larger than `max_bytes` is refused, whether or not the publisher gives its size first. Nothing is kept of it.
- A body shorter than the length the publisher gives for it is refused: the connection closed before all of it came.
- A fetch that takes longer than `timeout` seconds in all is refused.
- A compressed body is refused, because it would not be the page as published. Only [the raw copy workflow](#the-raw-copy-workflow) takes a body in the gzip coding, from a web archive, and it unpacks the body.
- Any answer but 200, once redirects are followed, is refused.
- A part of a file, which only [the raw copy workflow](#the-raw-copy-workflow) asks for, is fetched by the same rules, except that its answer is 206 and holds exactly that part.

## The capture

[`capture.py`](capture.py) asks the archive in the `[capture]` table of [`tools/import.toml`](../import.toml) for a capture: it opens `save_url` followed by the page's link, and takes the capture's link from the answer. It accepts only a link that starts with `capture_prefix` and has a 14-digit timestamp followed by the page's link, and gives up after `timeout` seconds. Anything else, the archive out of reach included, is a failed capture. So is a capture whose timestamp, read as a time in UTC, is before the page's `fetched_at`: the archive can answer with a capture it already holds, which does not show the page as fetched. The mirror's checks refuse a `capture_url` whose time is before `fetched_at`, as they refuse such a capture entry.

When a capture failed, `importer.py capture <jurisdiction> <raw_sha256>` asks again, for the page that the raw copy's norm entry names. A capture the archive makes is added as a capture entry in `manifest/<folder>/captures/`, with the time in its link as `captured_at`, and the mirror's checks judge it as they judge the import; no snapshot file changes. It refuses a raw copy that no norm entry of the jurisdiction names, and writes nothing when the archive makes no capture, or gives one made before the raw copy was fetched.

## The notes command

`notes <jurisdiction>` adds the [note entries](../../schemas/README.md#texts-note-entry1-a-line-of-manifestfoldernotesxxjsonl) of the wordings the mirror holds, such as those it held before note entries began. It reads each wording from the raw copy its snapshot names, from the evidence store, without fetching, and cuts that raw copy with the jurisdiction's adapter, which reads the notes beside each wording, as an import does.

```sh
uv run --python 3.12 --no-project python tools/importer/importer.py notes ES --store local:../evidence
```

| Option | What it does |
| --- | --- |
| `--store <spec>` | The evidence store, as for an import. Required. |
| `--mirror <folder>` | The checkout to write to; this one by default. |

- **Which wordings.** Every snapshot entry of the jurisdiction in the manifest, except a marker and a first-published wording, whose page gives no notes. A wording gets an entry when the cut of its raw copy gives its version with the same text, by its hash, unless its current note entry gives the same notes, so a second run adds none. A wording taken down is matched by the hash of the text it held, and its notes give no text.
- **A wording it cannot read.** One whose version the cut no longer gives with the same text, as after a change to the adapter, gets no entry and is listed.
- **The checks.** The entries are written together, then the mirror's tool writes the manifest and checks the mirror, as after an import. If the checks find a problem, everything it wrote is undone, and it is refused. A raw copy that the store does not hold refuses it before it writes anything.

The summary gives how many wordings it read, from how many raw copies, how many entries it added and how many of them keep a note, and the wordings it could not read.

## What the import never does

- It runs no code from a contributor. A request names a jurisdiction and a link, and nothing else. Each publisher format is a module of this folder, reviewed like any other tool.
- It never evaluates fetched content as code or fills a template from it. A page is read as data: [extraction](../text/README.md) builds a tree of elements and refuses a document that declares a document type, so no entity is ever declared or expanded. The text goes into a file as bytes, below front matter the import writes itself.
- It never changes, renames or removes a file or an entry already in the mirror.
- It needs no secret to cut, write or check. Only the R2 store needs its variables, and a local folder stands in for it everywhere else.

## The list of a collection

`norms <jurisdiction>` asks the adapter's list of every norm of the collection for one page of identifiers after another, 10,000 at a time, until a page is empty. It refuses a list that repeats an identifier. It prints one norm a line: its identifier and, where the list gives it, a tab and the time the publisher last changed the norm, `YYYY-MM-DDTHH:MM:SSZ`. Then it prints their count to standard error. [The collection](#the-collection) starts from this list.

## The collection

`collection <jurisdiction>` records a batch of the norms of a jurisdiction's collection without cutting them. For each norm it fetches the page, keeps the raw copy in the evidence store and adds the norm entry, as an import does, and it writes no snapshot file. The corpus audit reads the raw copy of every norm through the norm entries, while the mirror holds texts only for the norms someone asks for: those are cut later, from the raw copy the collection kept, by an import with `--stored`. [`collection.py`](collection.py) chooses the batch.

```sh
uv run --python 3.12 --no-project python tools/importer/importer.py collection ES \
  --laws ../open-world-laws --store local:../evidence --limit 1000
```

| Option | What it does |
| --- | --- |
| `--laws <folder>`, `--store <spec>` | As for an import. Required. |
| `--limit <n>` | The most norms to fetch: 1,000 unless told otherwise. A batch holds whole norm files, so it can hold fewer, and it holds at least one file. |
| `--minutes <n>` | Take no further norm after this many minutes, and write what was recorded. |
| `--remote <name>` | The remote whose open branches the batch leaves alone, and whose `main` it fetches: `origin` unless told otherwise. |
| `--mirror <folder>` | The checkout to write to; this one by default. |

- **Which norms.** It reads the adapter's list, as `norms` does. A norm is due when the mirror has no norm entry for it, or when its current entry may not be the page the publisher serves now. A norm is not due only when the list gives it the same day of last update as its current entry's `updated`, at a time before that entry's `fetched_at`; a norm the list gives no time for is always due. A norm fetched gains an entry only when its raw copy is not the one its current entry names, as with an import. So a run after the publisher updates some norms fetches those, and records those whose page changed.
- **Which batch.** Norm entries are in 256 norm files, by the first two hexadecimal characters of the SHA-256 of the norm, as [contract 1](../../schemas/README.md#the-manifest) says. A batch takes whole norm files, in that order, while the norms due in them stay within `--limit`. It skips the files that an open branch may change: the files from `<first>` to `<last>` of a branch `collection/<folder>/<first>-<last>-<time>`, and the file of the norm of a branch `import/<folder>/<norm>-<raw>`. It also skips the files that `main` has changed since the checkout: before it plans, the run lists the open branches, then fetches `main` and compares its norm files with the checkout's. A workflow run checks out `main` as it was when the run was started, so without this a batch merged after that would look neither recorded nor held, and its norms would be fetched and recorded again. Because the branches are listed first, a batch merged in between is held by its branch or by the files it changed on `main`. A run that cannot list the branches or fetch `main` is refused before it fetches any norm. So no two batches, and no batch and import, write to the same norm file, and a run can start while another batch waits to be merged. They all change `manifest.json` and the jurisdiction's part, which the manifest generator writes from the entries: when one of them is merged, each other open one is rebased, with these two files written again by `python tools/mirror manifest`.
- **Where it left off.** A run keeps no state of its own: the norm entries on `main` and the open branches say what is done. A run that stops before it writes leaves the mirror as it was, and the next run takes the same batch again. The raw copies it kept stay in the store, which only ever adds copies.
- **A norm it cannot record.** A page that cannot be fetched, that the adapter does not take, or that is the page of another norm is listed with the reason, and the run goes on with the next norm, which a later run fetches again. After five refusals in a row, it takes no further norm and writes what it has: such a series usually means that the publisher's site is down, or that its pages changed.
- **The checks.** The new entries are written together, then the mirror's tool writes the manifest and checks the mirror, as after an import. If the checks find a problem, everything the run wrote is undone, and the run is refused.

The adapter reads the norm's facts alone, which give the same norm entry that an import of the same page writes, and none of its text. The summary lists the norms refused, the adapter's remarks, and how many norms are due in later batches or wait for open branches or for `main`. It also names each norm recorded with a new raw copy whose texts the mirror holds from an earlier one: the batch does not cut the new versions, and an import with `--stored` does.

A recorded norm is cut later by `import --stored`, which cuts the raw copy of its current entry. It writes the same snapshot files, byte for byte, that a fresh import of that raw copy fetched at the same time writes, and no new norm entry.

### The collection workflow

[`.github/workflows/collection.yml`](../../.github/workflows/collection.yml) records one batch on GitHub and opens a pull request with the new norm entries and the manifest, with the label `kind: text`, which CI then checks like any other. [`job.py`](job.py) holds its logic, as for the import.

- **Starting it.** A maintainer starts it by hand, from the repository's Actions tab, with the jurisdiction and the limit, 1,000 norms unless told otherwise. Only the workflow on `main` runs. A run of a jurisdiction waits until the run before it has ended, both jobs included, so that it finds that run's branch and takes the next norm files. A run may start while a batch's pull request waits to be merged: the run leaves that batch's norm files alone, whether it is merged before the run plans or not. GitHub keeps one run waiting: a run started while another waits replaces it.
- **Two jobs.** As for the import, `record` checks out this repository and the registry, records the batch in the checkout, and keeps what changed as an artifact of the run. `pull request` checks that artifact again, commits it on a new branch from the commit the run started from, and opens the pull request with the token of the mirror's GitHub App. The branch is `collection/<folder>/<first>-<last>-<time>`: the first and the last norm file the batch wrote, and when the run started, such as `20261210T090000Z`.
- **The environment `evidence`.** Both jobs run in it, with [the import's settings](#the-import-workflow). Until they exist, a run is a dry run: it fetches the pages of its batch, keeps their raw copies in a folder that ends with the run, keeps what it would add as an artifact of the run, and opens nothing.
- **Its time.** The job `record` may take 60 minutes. A run takes no further norm after 40 minutes and writes what it has, so a batch that takes longer is cut short, and the next run takes the rest.
- **No schedule.** Each run opens a pull request that a maintainer reviews, so a maintainer starts a run when one can be reviewed. Until the settings exist, a run on a schedule would fetch its batch only to throw it away.

## A publisher format

An adapter, in [`adapter.py`](adapter.py), gives the import:

- the link of a norm's page, from the norm's identifier, and the norm a publisher's link names;
- the link of each page of the collection's list, and the norms on it, each with the time the publisher last changed it where the list gives one;
- the norm's facts alone, read from a page without cutting its text: the same norm the cut of that page gives, with the remarks on it;
- the cut of a page: the norm's facts for its norm entry, and every version of every provision with its title, its text in stored form, its status and, for a consolidated text, the link to the gazette issue behind it and the publisher's notes for its note entry, together with remarks on what the adapter could not cut cleanly, each block and version it left out with a reason, and a count of the parts of the page that are not provisions.

A format for first publications, `FirstPublished` in the same file, gives the links and the norm's facts the same way, and the cut of a norm as its gazette first published it: each provision's first wording, held from the norm's first day, and its marker. It also names the records of other norms that its cut reads, which the import fetches and gives it.

An adapter writes nothing and reaches nothing: the import fetches, and the adapter reads what was fetched. It is written from the publisher's own documentation, and tested on real raw copies kept as fixtures with the credit the publisher asks for.

[SKILL.md](SKILL.md) gives the steps of writing one, for a person or an agent, from what has to be there first to what a maintainer does after it merges.

## Spain: the Boletín Oficial del Estado

[`boe.py`](boe.py) reads the consolidated legislation of the Agencia Estatal Boletín Oficial del Estado, following the agency's documentation of its open data interface, *API para el acceso a la colección de Legislación Consolidada* (version of 2 September 2025). Its conditions of reuse, and the credit they ask for, are in [`NOTICE`](../../NOTICE).

### Pages and links

- A norm's page is `https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/<norm>`, in XML. The norm is the agency's identifier, such as `BOE-A-2015-11430`, and the raw copy is that page, byte for byte.
- A link to the interface's page, to the consolidated text (`/buscar/act.php?id=<norm>`) or to the gazette item (`/buscar/doc.php?id=<norm>`) names the norm.
- The collection includes laws of the autonomous communities that the agency consolidates, under their own prefixes, such as `DOGC-f-2019-90507` from the gazette of Catalonia. They are filed under `ES`, the collection they come from, in the agency's Spanish text.
- The list of the collection is `/datosabiertos/api/legislacion-consolidada?offset=<n>&limit=<n>`, most recently updated first. Each item gives the norm's identifier, `identificador`, and the agency's last update of it, `fecha_actualizacion`, a time in UTC such as `20251216T110635Z`.

### The norm entry

| Field | From the page's `<metadatos>` |
| --- | --- |
| `norm` | `identificador` |
| `title` | `titulo` |
| `rank` | the code of `rango`, by the table below |
| `dated` | `fecha_disposicion` |
| `published` | `fecha_publicacion` |
| `in_force_from` | `fecha_vigencia` |
| `status` | `annulled` when `estatus_anulacion` is `S`; else `repealed` when `estatus_derogacion` is `S`; else `spent` when `vigencia_agotada` is `S`; else `not-yet-in-force` when `fecha_vigencia` is after the day of the fetch; else `in-force` |
| `ended` | `fecha_anulacion` for an annulled norm, `fecha_derogacion` for a repealed one, otherwise empty |
| `updated` | the day of `fecha_actualizacion`, the agency's last update |

| Rank | The agency's codes |
| --- | --- |
| `constitution` | 1070 Constitución |
| `treaty` | 1180 Acuerdo Internacional |
| `statute` | 1290 Ley Orgánica, 1300 Ley, 1450 Ley Foral, 1310 Real Decreto Legislativo, 1470 Decreto Legislativo, 1480 Decreto Foral Legislativo |
| `decree` | 1320 Real Decreto-ley, 1500 Decreto-ley, 1325 Decreto-ley Foral |
| `regulation` | 1220 Reglamento, 1340 Real Decreto, 1510 Decreto, 1350 Orden, 1370 Resolución, 1390 Circular, 1410 Instrucción |
| `agreement` | 1020 Acuerdo |
| `other` | any other code, with a remark |

### Provisions

- The text is a list of blocks (`<bloque>`), each with an id, a kind (`tipo`) and a title (`titulo`). Each block of kind `precepto` is a provision: an article, an additional, transitional, repealing or final provision, or a numbered paragraph such as `Primero` in an order or a resolution.
- An annex is a provision too. The agency files it as a block of kind `encabezado` whose first paragraph, of class `anexo`, is the annex's heading, followed by the annex itself.
- The provision id follows the rule of contract 1, in [Provision ids from Spain's gazette](../../schemas/README.md#provision-ids-from-spains-gazette), which `boe_ids.py` applies: the norm's identifier in lower case, a slash, and a level from the numbers in the block's title, written in digits. `Artículo 48` of `BOE-A-2015-11430` is `boe-a-2015-11430/articulo-48`, `Disposición adicional vigesimoprimera` is `boe-a-2015-11430/disposicion-adicional-vigesimoprimera`, `Artículo cuarto` of `BOE-A-1981-12774` is `boe-a-1981-12774/articulo-4`, and `ANEXO I` of `BOE-A-2002-10229` is `boe-a-2002-10229/anexo-i`. A number that repeats in an annex or in a regulation the norm approves takes the part's name, as in `anexo.articulo-1`, and a title with no number gives the block's anchor.
- The other blocks of kind `encabezado`, the headings of titles, chapters and sections, are not provisions, and neither are blocks of kind `nota_inicial`, `preambulo`, `firma` and `instrumento`: the agency's initial note, the preamble, the signatures and an instrument of ratification. They are left out and counted. So is a `precepto` whose title starts with `[`, such as `[Información relacionada]`, which the agency adds.
- A block of any other kind is not cut, and a remark says so. The agency's documentation names two more kinds, `parte_dispositiva` and `parte_final`, which no page read so far holds. When two blocks would get the same provision id, each takes its anchor instead, and a remark names them. Blocks that still share an id are not cut, and a remark says so.

### Versions

- Each `<version>` of a block is a version of the provision, dated by `fecha_vigencia`, the day that wording came into force. A version with no such day is left out, with a remark: the agency gives no day for a wording that is not in force, such as one that comes into force on a later event (`Esta modificación entra en vigor en la XVI legislatura`), one that never came into force, or an older wording that it lists again under a court's ruling. Dated by the day of the fetch, it would read as the wording in force from that day.
- Its gazette link is `https://www.boe.es/buscar/doc.php?id=<id_norma>`, the item of the gazette that published the wording. A wording published in a regional gazette is listed by the agency as `BOE-A-<year>-<n>`, with *n* from 90000; for a regional norm, its item is under the norm's own prefix, such as `DOGC-f-<year>-<n>`.
- When two versions of a block have the same day, the later one in the page is kept, with a remark. When a version has the same text as the one before it, in the order of their days, as when the agency republishes a block only to change its notes, it is not a new version, wherever the page lists it.
- No version may come into force before the day the norm was made (`fecha_disposicion`). The agency can mistype a day, as `20061203` for an amendment of 2016 in article 22 of `BOE-A-2014-12328`, and read as written, such a day would show the amendment's wording as the law in force ten years early. A block with such a version is not cut, with a remark.
- A version is not cut, with a remark, when the version the page lists right after it was published after it, comes into force before it, and gives back the wording the page lists right before it: from that earlier day on, the later norm's wording is in force, so the version undone never is. The twenty-seventh additional provision of `BOE-A-2015-11724` lists its wording of 2 March 2023, its repeal by a decree-law from 1 June 2024, its wording of 2023 again from 12 January 2024, when that decree-law was repealed before its day came, and its repeal by another decree-law from 1 November 2024. The repeal of 1 June is undone, and the repeal is kept from 1 November 2024; folded with the repeal of 1 November, which has its words, it would date the repeal from 1 June. The thirty-fifth transitional provision lists the wording of a decree-law from 29 December 2025, the wording before it again from 28 January 2026, when that decree-law was repealed, and the same wording as of 29 December by a decree-law published on 4 February 2026, with effect from 29 December 2025: the wording of 28 January is undone, and the wording of the two decree-laws is kept from 29 December 2025. The wording given back must be the very one listed before the version undone.
- The versions kept should come in the page in the order of their days. The agency lists them in the order in which it worked the amendments in, each on the one before it, so when it works in an amendment after one that comes into force later, the page gives the wording with both, but not the wording in force between their days. The block is cut as far as the page says: the versions up to the first one out of order are kept, as long as their days all come before every day of the rest. For the rest, a marker dated by the earliest of their days says that the mirror holds no wording of the provision from that day, as [schemas/README.md](../../schemas/README.md#markers) describes, and the page's last wording, which holds every amendment the page lists, is kept from the latest of their days. The other wordings of the rest are not cut, and a remark says so; the cut entry lists each of them as `out-of-order`, by the day the page gives it. When the page's last wording is itself left out, as one that holds an image, the wording listed before it lacks its amendment, and no wording follows the marker.
- Article 599 of `BOE-A-1985-12666` lists its wordings of 30 June 2013, 18 January 2019, 29 July 2022, then 22 August 2024 and 6 August 2024, the last written on the one before it. The first three are kept, a marker says that the mirror holds no wording from 6 August 2024, and the last wording, with both amendments of 2024, is kept from 22 August 2024. The wording of 22 August without the amendment of 6 August, which never applied, is not cut, and the cut entry lists it as `out-of-order` on 2024-08-22.
- Article 274 of `BOE-A-2015-11724` lists its wordings of 2016 and 2019, then the wording of a decree-law for 1 June 2024, the wording of 2019 again from 12 January 2024, when the decree-law was repealed before its day came, and the wording of another decree-law from 23 May 2024. The decree-law's wording is undone, and the rest come in order: the wordings of 2016, 2019 and 23 May 2024 are kept, each from its day. Article 275 lists the same, but the wording it gives from 12 January 2024 has a plain space where the wording of 2019 has a no-break space, so its decree-law's wording is not undone, and the page lists its wordings out of the order of their days: the wordings of 2016 and 2019 are kept, a marker says that the mirror holds no wording from 12 January 2024, and the wording of 23 May is kept from 1 June 2024. Articles 276 to 278 are cut the same way from 12 January 2024.
- Every version is `authentic: false`: the agency's consolidated texts are for information only, and only the texts published in the electronic edition of the Boletín Oficial del Estado are official and authentic.

The reasons a cut entry gives, and the rules of this adapter behind them:

| `reason` | Rule |
| --- | --- |
| `no-day` | A version with no day it came into force, under [Versions](#versions). |
| `before-made` | A block with a version from before the day the norm was made, under [Versions](#versions): the whole block. |
| `cannot-cut` | A version that holds a passage of a class the adapter does not know, or what text cannot show, under [Text](#text), or whose text cannot be normalised. |
| `replaced-by-left-out` | A wording up to the day of a version left out as `cannot-cut`, under [Text](#text). |
| `same-day` | A version of the same day as one the page lists after it, under [Versions](#versions). |
| `undone` | A version that a later norm undid, under [Versions](#versions). |
| `out-of-order` | A wording of a block whose page lists its wordings out of the order of their days, other than the last, under [Versions](#versions). |
| `unknown-kind` | A block of a kind the adapter does not know, under [Provisions](#provisions): the whole block. |
| `no-provision-id` | A block whose id would not be a provision id, as one longer than 200 characters: the whole block. |
| `shared-id` | A block that still shares its provision id with another, under [Provisions](#provisions): the whole block. |
| `repeats-taken-down` | A version next to a file taken down that held its text, under [What an import does](#what-an-import-does). |

The parts of a page that are not provisions are counted, not listed: headings, the initial note, the preamble, the signatures, an instrument of ratification, and the agency's notes filed as provisions.

### Text

- The text is extracted from the version's paragraphs, lists, tables and quoted passages, then normalised.
- The agency's notes are not the law's text and are left out: a `<blockquote>` with no class or with the class `soloTexto`, `siempreSeVe`, `docrel`, `codigos` or `nota_pie_2`, or one starting `noDesde`, and a paragraph with the class `nota_pie`, `siempreSeVe` or `cita_con_pleca`. A `codigos` passage holds the agency's references, such as `Véase el artículo 161.1 de la Constitución Española.`, and a `cita_con_pleca` paragraph its note that starts `(*)`, such as `(*) Entiéndase que se refiere al art. 83.` So are its links to other norms (`<a class="refPost">`). A `<blockquote class="sangrado">` is an indented passage of the law, and stays.
- A version that holds a passage of a class the adapter does not know, or anything text cannot show, such as an image, is left out, with a remark, and so is every wording of its block up to its day, with another: the last of them would read as in force after the day it was replaced. Article 210 of `BOE-A-2015-11724` would show its wording of 2016 as the one in force, since its wordings of 2022 and 2025 hold images.
- The title is the version's own heading, its first paragraph of class `articulo` or `anexo`, without its label: `Artículo 48. Suspensión con reserva de puesto de trabajo.` gives `Suspensión con reserva de puesto de trabajo`. The label is read in the heading itself, not taken from the block's title, which can write it otherwise: `Art 240` for `Artículo 240.` in `BOE-A-1889-4763`, `Artículo doscientos ocho` for `Artículo 208.` in `BOE-A-1985-12666`. A heading that starts with `Artículo` or `Art.`, singular or plural, or with the numbers the id rule reads from a title (a disposition with its kind or its number, such as `DISPOSICION ADICIONAL`, an ordinal alone, such as `Primera.`, or a section), has a label, which runs to its first full stop that is not inside a number, as in `9.2`, or to its end; the title is what follows, without the signs between them, as in `Artículo 1.º Objeto`. So a number the id rule does not read is still part of the label, as `cien` and `163 sexvicies` are. A heading with no label, such as an annex's `ANEXO I. Cuadro de valores`, loses the block's title from its front instead. A heading that is only its label, or its label and a mark such as `(Derogado)`, or no heading, gives no title.

### Notes

The cut keeps beside each wording the agency's notes that its [note entry](../../schemas/README.md#texts-note-entry1-a-line-of-manifestfoldernotesxxjsonl) records, from among those [Text](#text) leaves out, in the page's order:

- every `<blockquote>` whose class starts `noDesde`, which speaks of the version itself, as `Atención: esta última actualización del apartado 1 surte efectos desde el 1 de septiembre de 2012.` beside the wording of article 90 of `BOE-A-1992-28740` from 15 July 2012. Its class gives `class_day`, as `noDesde20120901` gives 2012-09-01. `noDesde99999999`, which the agency gives notes on court rulings and partial repeals, gives none;
- each paragraph of a `<blockquote>` without a class that names the version's own norm, its `id_norma`, in a link of class `refPost`, such as `Ref. BOE-A-2012-9364`, with the paragraph's class, such as `nota_pie`. The agency lists every earlier change note again beside each later version, so a version keeps only the paragraphs that name its own norm. An anchor after the identifier, as in `Ref. BOE-A-2023-6967#df-10`, is not read;
- a `<blockquote>` of the class `soloTexto`, `siempreSeVe`, `docrel`, `codigos` or `nota_pie_2`, whole, and a paragraph of the class `nota_pie`, `siempreSeVe` or `cita_con_pleca`, that names the version's own norm the same way.

A note's text is its words as one line, cut where `Redacción anterior:` starts a quote of the earlier wording, which the mirror holds in a snapshot file of its own; `quotes_earlier` says that it was cut, and a note with no words before the quote is not kept. Its `word_days` are the days its words give after the phrases that [schemas/README.md](../../schemas/README.md#texts-note-entry1-a-line-of-manifestfoldernotesxxjsonl) lists, in their order. The entry's `block` is the block's `id`, `written_by` the version's `id_norma`, or the norm itself where the version names none, and `page_day` the version's `fecha_vigencia`, which differs from the snapshot's version where the page lists a provision's wordings out of the order of their days, under [Versions](#versions). A marker keeps no notes.

### Status of a version

A marker is `not-held`. A version that comes into force after the day of the fetch is `not-yet-in-force`. Every other version of a provision takes the provision's status, which its latest version in force gives: `repealed` when that text is a mark such as `(Derogado)`, `(Suprimido)`, `(Sin efecto)` or `(Sin contenido)`; `annulled` when the mark is `(Anulado)`; otherwise, as when it is a marker, the norm's status. The mark stands alone, after headings only, however many, or after its label in a heading, as in `Artículo 1231. (Derogado)`. A heading is a paragraph of class `articulo` or `anexo`, or of a class that heads a book, a title, a chapter, a section or a subsection: `libro_num`, `libro_tit`, `titulo`, `titulo_num`, `titulo_tit`, `capitulo`, `capitulo_num`, `capitulo_tit`, `seccion` or `subseccion`. So the Criminal Code's `TÍTULO XIX bis`, which the agency files as a provision, is repealed by its last version: its two headings, then `(Suprimido)`. Paragraphs of white space alone, which the agency leaves after some marks, do not count.

## Spain: a norm as the gazette first published it

Some norms have no consolidated text: the agency holds them only as the gazette first published them. [`boe_item.py`](boe_item.py) reads such a norm from the XML that the agency serves for each item of the gazette, and cuts each provision's first wording, which [schemas/README.md](../../schemas/README.md#first-published-wordings) calls a first-published wording, with what it says and what it does not.

### The item

- A norm's item is `https://www.boe.es/diario_boe/xml.php?id=<norm>`, and the raw copy is that page, byte for byte. A link to it names the norm. The agency answers an identifier it does not know with `<error>`, which is refused.
- The item is `<documento>`, whose `fecha_actualizacion` is the agency's last update of it, with `<metadatos>`, as for a consolidated text; `<analisis>`, which holds the norm's record of references to earlier norms (`anteriores`) and to later ones (`posteriores`), each with the other norm's identifier, a kind (`palabra`) and words (`texto`); and `<texto>`, the text as the gazette first published it.
- The norm entry takes its fields as [for a consolidated text](#the-norm-entry), except that the item says `judicialmente_anulada` where the consolidated text says `estatus_anulacion`, and `updated` is the day of the item's `fecha_actualizacion`, which is written `AAAAMMDDHHMMSS`. It also gives `first_published`, and lists in `related` the records of other norms that the cut read.
- Every wording is `authentic: false`, with the item's page, `https://www.boe.es/buscar/doc.php?id=<norm>`, as its gazette link; each marker links the item of the change that its day comes from.

### Provisions

- The text is a list of paragraphs, each with a class. Before the first heading is the preamble. A paragraph of class `articulo` opens an article, and the paragraphs of class `parrafo`, `parrafo_2`, `parrafo_3`, `centro_redonda`, `centro_cursiva` or `centro_negrita` and the tables after it are its text. A heading of a book, a title, a chapter or a section closes it and gives the part that the next articles are in.
- A norm that amends another prints the wording it gives as quoted text, which is the text of the provision that gives it: the indented paragraphs of class `sangrado`, `sangrado_2` or `sangrado_articulo`; a `<blockquote class="sangrado">`; a note of the norm's own under a table, in `cita` or `cita_con_pleca`; and a paragraph that opens a quotation with «, whatever its class, such as `«Sección 4.ª Incompatibilidad de las prestaciones` in class `seccion`. So is the name of a part that follows quoted text, such as the `capitulo_tit` under `«CAPÍTULO II`, and, while a quotation that the provision opened is still open by the gazette's « and », a paragraph of a class that is none of the norm's headings, such as the name of an annex. A paragraph of a heading's class that does neither is a heading of the norm, even where the marks leave a quotation open before it, since the gazette does not always balance them.
- Some items begin a paragraph with a tag of the agency's, which is left out of the text: `[precepto]` marks a provision's heading, `[encabezado]` the heading of a part or of dispositions, and `[ignorar]` a paragraph that looks like a heading and is not one, which is text whatever its class. A provision that holds a tag the adapter does not know, or `[precepto]` or `[encabezado]` on a paragraph it does not read as a heading, is not cut.
- A paragraph of class `capitulo` that heads dispositions, such as `DISPOSICIONES TRANSITORIAS`, gives the kind of the provisions under it, so that `Primera.` under it is the `Disposición transitoria primera`. A single disposition, such as `DISPOSICIÓN FINAL`, with no paragraph of class `articulo` under it, is a provision of its own.
- The closing formula, from a paragraph such as `Dado en Madrid a…` or `Por tanto,`, and the signatures (`firma_rey`, `firma_ministro`) are not provisions. Text that goes on after them is not cut, and one remark says so: the Penal Code of 1973, `BOE-A-1973-1715`, is a decree whose code follows its signatures.
- The provision id follows [the rule of contract 1](../../schemas/README.md#provision-ids-from-spains-gazette) from the provision's title, as for a consolidated text. An item gives no anchors, so two provisions whose titles give one id are both left out as `shared-id`, with a remark.

### The marker

The first wording is held from the norm's first day, `fecha_vigencia`, until the provision's first later change that the norm's record lists, where a marker begins. The marker's day is the earliest of these:

- A **correction of errors** marks the provisions it corrects from the first day, so that the provision has a marker and no wording. They are the provisions that the correction's own item names: in its text outside the passages it quotes, as in `En el artículo cuatro.‒Uno. e) donde dice…`, and in its reference back to the norm. When that item cannot be read, names none, or names a provision the norm does not have, the correction's words in the norm's record are read instead; when they name none, or name what the norm does not have, it marks every provision.
- A **repeal of the whole norm**, a reference `SE DEROGA` whose words name no provision, marks every provision from the day the record gives for the norm's end, `fecha_derogacion`, or from the day its words give with «con efectos de», when that is earlier.
- Any other **change** marks what its words name from the day its words give with «con efectos de»; otherwise from the day the changing norm was made, the last day its words give, with the year of its number where the day gives none, as `Real Decreto 33/1979, de 5 de enero` gives 1979-01-05; otherwise from the first day. The day a change was made comes no later than the day it took effect, so it can only shorten what the mirror holds. A change given effect before its own making is not seen unless the record says «con efectos de».
- The **norm's own end**, when the record gives one and lists no repeal of the whole norm, marks every provision from that day.

A day on or before the first day gives a marker from the first day, and the wording is left out. What a change names is read from its words: articles by number, in digits or in words, as in `el art. 65.2` or `los arts. 4 a 7`; dispositions by kind and ordinal, in words or in digits, as in `la disposición transitoria 6`, `las disposiciones adicional 18, transitoria 15` or `las disposiciones finales 2 y 5, y con los efectos indicados, la 9`; and parts, such as `el capítulo III del título VI`, by the headings they come under. The grounds of a judgment, as in `en el sentido del F.J.9`, name no provision. Words such as «en cuanto se oponga», «determinados preceptos», «salvo», or the norm named as a whole, give a change the whole norm's reach, and so do words that name nothing. Where the words name a provision or a part that the norm does not have, the changing norm's own item is read, and its reference back to this norm gives the reach; when that item cannot be read, or its reference also names what the norm does not have, the change marks every provision. The cut entry's remark says which record gave the reach.

| Kind of reference | Read as |
| --- | --- |
| `CORRECCIÓN de errores` | A correction, as above. |
| `SE DEROGA`, `SE MODIFICA`, `SE SUPRIME`, `SE DEJA SIN EFECTO`, `SE SUSTITUYE`, `SE DA NUEVA REDACCIÓN` and any kind the adapter does not know | A change. A repeal, a suppression, or a provision left without effect, also makes the status of what it names `repealed`. |
| `SE AÑADE` | An addition: it marks each provision it names that the norm has, such as an article it adds a paragraph or a letter to. One it names that the norm does not have is new, marks none, and gets no wording. Words that name nothing mark every provision. |
| `SE DECLARA` | A change when its words say `inconstitucional`, `nulidad`, `nulo`, `nula` or `anula`, which also makes the status of what it names `annulled`; nothing when they say `de aplicación`, `desestim…` or `constitucional`; otherwise a change. |
| `SE DICTA DE CONFORMIDAD`, `SE DESARROLLA`, `CITA` | Nothing: a norm made under this one, or one that cites it, changes no wording. |

A reference's words can hold several kinds in capitals, as `… y SE AÑADE los arts. …` under `SE DEROGA`, and each part is read by its own kind. Every reference read is a remark of the cut, with how it was read, so the pull request lists them.

### Status of a version

A marker is `not-held`. A wording takes the norm's status, except that a wording of a norm in force is `repealed` or `annulled` when a change that names its provision repealed or annulled it, and every wording of a norm that comes into force after the day of the fetch is `not-yet-in-force`.

The reasons a cut entry gives:

| `reason` | Rule |
| --- | --- |
| `corrected` | A provision that a correction of errors corrects: it has a marker from the first day, and no wording until a person adds the [corrected one](#corrected-wordings). |
| `changed-from-start` | A provision whose first change comes on or before the first day: a marker from the first day and no wording. |
| `changed` | A wording from the day of its marker, which the item names by the provision's first change, with the remark. |
| `no-day` | Every provision of a norm whose record gives no first day: none is cut. |
| `cannot-cut` | A provision that holds a paragraph of a class or a tag the adapter does not know, or what text cannot show. |
| `shared-id` | Two provisions whose titles give one id: neither is cut. |
| `no-provision-id` | A provision whose title gives no id, as a disposition numbered past `quincuagésima novena`, the last ordinal the ids read: it is not cut. |
| `unknown-kind` | Text after the closing formula and the signatures, which is not cut. |

### Corrected wordings

The import writes a marker for each provision that a correction of errors corrects, and no wording. The `corrected` command adds, for a manual import, the [corrected wordings](../../schemas/README.md#first-published-wordings) that the correction's words settle. It fetches nothing: it reads the norm's first publication and the correction from the evidence store, by the hashes that the norm's current entry gives, and takes a norm with one correction.

- **What it reads.** Each paragraph of the correction names a place, such as `En el artículo siete.‒Dos. Penúltima línea`: an article; its section, such as `Uno`; an item of it, such as `Primero`, or a letter, such as `e)`; and a paragraph, such as `Segundo párrafo`. A paragraph that names no article goes on with the one before it, and one that names only a line, with the same place. The lines are of the printed column and are not read.
- **What it changes.** After `donde dice` is the passage to replace, and after `debe decir` the one that takes its place, both without the dots of omission at their ends. The passage has to be found exactly once in the place named, code point by code point, in the text as first published. Nothing else changes.
- **What it leaves.** An article keeps its marker, and the cut entry's remark says why, where any of its changes is not of that form, as `se suprime desde …` or `añadir …`; names a place the article does not have; is not found, or is found more than once; reaches the words of another change; or where only one of the two passages ends with a full stop.
- **What it writes.** For each other article, the wording from the day the correction was published, with the marker's front matter save `version`, `status`, `title`, `sha256` and `verification`, which is `manual`; the marker of the article's next change in the norm's record, if there is one; and a cut entry, whose remarks say what each replacement was. `--remark <article>=<words>` adds words to an article's remark, such as where the agency's transcription differs from the printed page. A second run with the same remarks adds nothing.
- **A later import.** An import that cuts the same raw copy again adds a cut entry without these remarks, and changes no file. The command, run again, adds one with them.

### Known and not held

The agency holds these norms, which texts cells have gaps for, only in ways the mirror does not hold:

| Norm | Why it is not held |
| --- | --- |
| `BOE-A-1977-25701` | The Provisional Standing Orders of the Congress of Deputies of 1977: the record gives no first day, so no wording can be dated. |
| `BOE-A-1982-16379` | The Standing Orders of the Senate of 1982: the record gives no first day, so no wording can be dated. |
| `BOE-A-1973-1715` | The Penal Code of 1973: what would be held ends in 1974, before the first day any cell covers, and its text, which follows the decree's signatures, needs a reading of its own. |
| `BOE-A-1976-11502` | The Law 21/1976 on political associations: what would be held ends in February 1977, before the first day any cell covers. |
| `BOE-A-1959-10346` | Scans only: the agency serves no XML of its item, only an error. |
| `BOE-A-1926-6265` | Scans only: the agency serves no XML of its item, only an error. |
| `BOE-A-1953-15532` | Scans only: the agency serves no XML of its item, only an error. |
| `BOE-A-1870-7295` | Scans only: the agency serves no XML of its item, only an error. |
| `BOE-A-1882-6664` | Scans only: the agency serves no XML of its item, only an error. |

## Tests

`python -m unittest discover -s tools/importer/tests`, or `tools/ci/checks.py tests` with the rest. They need no network and no secret: a fake site stands in for the web, and a local folder for the evidence store.

- The provision ids are tested against contract 1's vectors, [`schemas/vectors/es-provision-ids.json`](../../schemas/vectors/es-provision-ids.json), which the corpus audit checks too, and [`schemas/vectors/cu-provision-ids.json`](../../schemas/vectors/cu-provision-ids.json).
- [`tests/fixtures/boe_item/`](tests/fixtures/boe_item/README.md) holds six items of the gazette, compressed: three norms with the cases of the rule for first publications, the two records that one of them reads, and a norm whose record gives no first day.
- [`tests/fixtures/boe/`](tests/fixtures/boe/README.md) holds five raw copies from the gazette, compressed: the Constitution, the workers' statute (a long code with many versions), a short law, a repealed law and a regional law, with the credit the agency asks for.
- The correction's tests put the correction of `BOE-A-1977-7445` into its articles, from the two raw copies: seven of the ten are settled, with nothing but the corrected words changed, and three keep their markers, each with the reason. The import's tests show the `corrected` command writing them, and nothing on a second run.
- The adapter's tests show the notes kept beside article 90 of `BOE-A-1992-28740`, as its page gives them: none beside its first wording, the change note that alone dates its wording of 1995, and the `Atención` and the change note beside its wording of 2012, each keeping only the notes that name its own norm. They show the days a note's class and its words give, a quote of an earlier wording cut, and a marker keeping no notes.
- The tests show the import refusing a link off the approved list, a redirect off the list, an oversized response, a page in the gzip coding and a second import of a version with another text, and undoing what it wrote when the mirror's checks refuse it. They show the cut entry it adds, and none when the latest one of the raw copy lists the same, and a version next to a file taken down that held its text left out, with its reason. They show a note entry for each wording read, another when a later page gives a held wording other notes, none for a marker or a first publication, notes without text once a file of the provision is taken down, and the notes command reading the wordings held from the store, once.
- The collection's tests show a run recording each norm without a snapshot file, with the norm entry an import writes; a second run fetching only what the list says changed, and recording only the pages that did; a recorded norm cut later from the store into the same files, byte for byte, as a fresh import; and a run going on past a norm it cannot record, stopping after five refusals in a row or when its time is up, and undoing what the checks refuse.
- The workflow's two steps are tested with a git checkout and a fake GitHub API: a dry run without the settings, a pull request with them, and a result holding anything but new snapshot files and manifest files refused before any call.
- The tests of the help for a manual import show the raw copy taken from each archive, with no request to the publisher, and each refusal, with nothing kept. They compare made-up pages with snapshots that have the same words, other words, words missing at an end, running heads and hyphens at line ends.
- The raw copy workflow's tests show it keeping the bytes of a capture from each listed archive, one of them out of a made-up WARC record, and the file of a capture made in the gzip coding: unpacked from the Wayback Machine's bytes, and as Common Crawl's record holds it. They show it refusing a digest that `main` does not name, one that only a fetched snapshot names, an archive off the list, a file that only `related` names when no address is given, bytes with another digest, bytes in the gzip coding that are not one whole file or hold another file, and a file that unpacks past the size limit, with nothing stored, and leaving a copy that the store holds as it is.
