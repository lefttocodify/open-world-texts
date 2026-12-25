# Schemas

Contract 1 of the text mirror: which files this repository holds, where they live, and how to read them. The main repository and the corpus audit read the mirror at the commit their pin names, in `texts-pin.toml`, and rely on nothing else here.

Each part of the contract is a JSON Schema (draft 2020-12) in `<name>.schema.json`, with a made-up example in `examples/`. The lint checks every schema against its metaschema, and validates each example, `manifest.json`, every `manifest/<folder>.json` and `takedowns.json` against its schema. A part changes only in a pull request that updates its schema, its example, this file and the tools that read it, together.

| Contract | Schema | Example | Written by | Read by |
| --- | --- | --- | --- | --- |
| `texts-snapshot/5` | `texts-snapshot.schema.json` | `examples/texts-snapshot.json` | The import workflow, or a person for a manual import | The mirror's checks, which copy it into the manifest |
| `texts-snapshot-entry/5` | `texts-snapshot-entry.schema.json` | `examples/texts-snapshot-entry.json` | The manifest generator | Every reader of the mirror: the main repository's checks, the export, the corpus audit |
| `texts-norm-entry/2` | `texts-norm-entry.schema.json` | `examples/texts-norm-entry.json` | The import workflow; the collection workflow, which records a norm without its texts; or a person, for a manual import that keeps a raw copy | Every reader of the mirror |
| `texts-capture-entry/1` | `texts-capture-entry.schema.json` | `examples/texts-capture-entry.json` | The import tools, when a capture succeeds after the import | Every reader that links a text's web-archive capture |
| `texts-cut-entry/2` | `texts-cut-entry.schema.json` | `examples/texts-cut-entry.json` | The import workflow, each time it cuts a raw copy, or a person, for a manual import that keeps one | Every reader that shows what the mirror lacks of a norm, and why |
| `texts-note-entry/1` | `texts-note-entry.schema.json` | `examples/texts-note-entry.json` | The import workflow, each time it cuts a consolidated text, and the importer's `notes` command | Every reader that shows the publisher's notes beside a wording |
| `texts-takedowns/1` | `texts-takedowns.schema.json` | `examples/texts-takedowns.json` | A maintainer, by hand, in the commit that takes a text down | The mirror's checks; other readers see each takedown in the snapshot entry's `taken_down` |
| `texts-manifest/1` | `texts-manifest.schema.json` | `examples/texts-manifest.json` | The manifest generator | Every reader of the mirror, before anything else |
| `texts-manifest-jurisdiction/6` | `texts-manifest-jurisdiction.schema.json` | `examples/texts-manifest-jurisdiction.json` | The manifest generator | Every reader of the mirror |

## Conventions

The conventions of every Open World Laws contract hold here too.

- Keys are `snake_case`. Schemas are strict: an object accepts no key that its schema does not describe, and lists the keys it requires. In this contract every key is required, and a value that can be missing is `null`, except the two keys of a [first-published wording](#first-published-wordings), `first_published` and `related`, which only a snapshot or a norm entry of one gives, and `requested_by_id`, which only a snapshot that names the account that asked for it gives.
- A JSON document carries a top-level `schema` field that names its contract and version, such as `"texts-manifest/1"`. Lines of a `.jsonl` file do not: the version of the manifest part that lists the file says which version its lines follow. Front matter does not either: a snapshot file's place in the repository says what it is.
- A date is `YYYY-MM-DD`. A time is RFC 3339 in UTC with `Z`, to the second: `2026-12-09T09:00:00Z`.
- A SHA-256 is 64 lowercase hexadecimal characters, in a field whose name ends in `_sha256`.
- `jurisdiction`, `norm`, `provision`, `version`, `language`, `raw_sha256` and `text_sha256` mean the same in every contract. Front matter keeps three names of its own: `act` is the norm, `norm` is the normalisation version, and `sha256` is the hash of the text. The manifest uses the shared names, `norm`, `normalisation` and `text_sha256`, for the same values.
- Each schema's `$id` is `https://lefttocodify.com/schemas/<name>/<version>.schema.json`. It names the schema; nothing fetches it.
- Each part has its own version, which goes up whenever a reader has to change to read it, such as when a field or a value is added. [Changes](#changes) lists every change.

## Where files live

One snapshot file holds one version of one provision in one language, at this path:

```text
<folder>/<provision>@<version>.<language>.md
```

For example:

```text
ZZ/wage-act/3@2026-01-01.en.md              section 3 of an invented wage act, in English
ZZ/wage-act/3@2026-01-01.fr.md              the same version, in French
ZZ/wage-act/3@2027-01-01.en.md              the next version of section 3
ZZ--harbour/wage-bylaw/2@2026-07-01.en.md   a provision of ZZ/harbour, a city in ZZ
```

- `<folder>` is the jurisdiction id, with two hyphens in place of its slash. Every jurisdiction has its own folder at the top of the repository, children included: `ZZ/harbour` lives in `ZZ--harbour/`, never inside `ZZ/`. The path does not say which jurisdiction is part of which; the jurisdiction registry in the main repository does.
- A jurisdiction id is an ISO 3166-1 code such as `ES`, or `ZZ`, which the project reserves for invented law; or an ISO 3166-2 code such as `ES-CT`; or either of those, a slash and a lowercase slug for a place within it, such as `US-WA/seattle`; or `INT-` and a lowercase slug, for an international body. A slug is lowercase ASCII letters and digits, with single hyphens between them.
- Every top-level folder whose name starts with a capital letter is a jurisdiction folder, and holds snapshot files and nothing else. The mirror's own folders, such as `manifest/`, `schemas/` and `tools/`, are lower case.
- `<provision>` is the provision id: the publisher's own way of citing the provision, written as a lowercase slug, with a slash between levels. `wage-act/3` is section 3 of the wage act. Each slash is a folder. A level is lowercase ASCII letters and digits, with single dots or hyphens between them. The id starts with a letter and has at most 200 characters. [Provision ids from Spain's gazette](#provision-ids-from-spains-gazette) gives the rule for Spain's consolidated texts, and [Provision ids from Cuba's gazette](#provision-ids-from-cubas-gazette) the one for the norms of Cuba's gazette.
- Within one jurisdiction, no provision id is the first levels of another: `wage-act/3` and `wage-act/3/a` are never both snapshots. Each provision is stored at one level, so a citation of paragraph (a) of section 3 resolves to the one snapshot of section 3, and the quote says which part.
- `<version>` is the day this wording came into force, where the publisher states it, and otherwise the day it was first retrieved.
- `<language>` is a BCP 47 tag: a language such as `es` or `ca`, then optionally a script, as in `sr-Latn`, and a region, as in `en-GB` or `es-419`.

### Provision ids from Spain's gazette

Spain's official gazette, the BOE, publishes each consolidated text as a page of blocks, and gives each block an anchor: its `id` in the page. The import cuts the text into provisions by those blocks, and the corpus audit reads the same raw copies. Both name each provision by this rule, so that what the audit finds names a snapshot the mirror holds. [`vectors/es-provision-ids.json`](vectors/es-provision-ids.json) holds its test vectors: norms and their blocks, each with the part it is in and the id it is given. The import's tests read them, and the audit checks its parser against them.

The id is the norm's identifier in lower case, a slash and one level: `boe-a-1981-12774/articulo-4`. The rule reads two kinds of block, in the order of the page: headings, of kind `encabezado`, and provisions, of kind `precepto` with at least one version. Blocks of other kinds, such as the preamble, play no part in it.

It reads each title folded: case-folded, without the signs `º`, `ª` and `°`, without accents (the text is decomposed by Unicode NFKD, and the combining marks dropped), and with each run of white space made one space and none at either end. The slug of folded text replaces each run of characters other than `a` to `z` and `0` to `9` by one hyphen, and drops any hyphen at either end.

1. **A title's numbers.** A provision's level comes from the numbers in its title, with numbers in words written in digits. A title carries numbers when its folded form starts with one of these shapes, tried in this order. Whatever follows the shape is not read: `Artículo 10. Objeto.` carries `articulo-10`.
   - An article: `articulo`, `articulos`, `art` or `arts`, the last two with or without a full stop; a space and a number; and optionally a space, `a`, `al` or `y`, a space and a second number. A number is digits, with groups joined by full stops or hyphens, as in `9.2`; a cardinal in words, from `uno` to `noventa y nueve`; an ordinal in words, as below; or a Roman numeral, a whole word such as `iv`, `ix`, `xiv` or `xl` written in the usual way. Any of them can be followed, with or without a space, by a suffix: `bis`, `ter`, `quater`, `quinquies`, `sexies`, `septies`, `octies`, `nonies` or `decies`. Each number gives `articulo-` and the number: digits as written, each full stop a hyphen; a number in words in digits; `unico` and a Roman numeral as written; then a hyphen and the suffix, if there is one. `Artículo cuarto` carries `articulo-4`, `Artículo 5 bis` `articulo-5-bis`, `Artículo 9.2` `articulo-9-2` and `Artículo IX` `articulo-ix`.
   - A disposition: `disposicion`, then optionally a space and its kind, `adicional`, `transitoria`, `final` or `derogatoria`, then optionally a space and an ordinal in words, with a suffix as above. It has at least one of the kind and the ordinal, and carries the slug of those words, its ordinal still in words: `disposicion-adicional-decimoctava`, `disposicion-derogatoria`, `disposicion-primera`.
   - An ordinal in words, alone, with a suffix as above. It carries its slug: `primero`, `segunda`, `vigesimo-primero`.
   - A section: `seccion`, a space and digits. It carries `seccion-` and the digits.

   An ordinal in words ends in `o` or `a`: `primero` to `noveno`; `decimo`, `undecimo` and `duodecimo`; the tens `vigesimo`, `trigesimo`, `cuadragesimo` and `quincuagesimo`; a ten and a unit, as one word or two, such as `decimotercero`, `decimo tercero` or `vigesimoprimera`, with `decimoctavo` and `vigesimoctava` for a ten and `octavo`; and `unico`. Its value is the ten's and the unit's added up: `vigesima primera` is 21.

2. **Ranges.** A title with two numbers joined by `a` or `al`, which differ only in a last group of digits, the second greater than the first by 50 or less, carries every number from the first to the last; any other title with two numbers carries the two. The level of a title that carries one number is that number. The level of one that carries more is the first, `-a-`, and what follows the last hyphen of the last: `Artículos 123 a 134` is `articulo-123-a-134`, and `Artículos 10 bis y 10 ter` is `articulo-10-bis-a-ter`.

3. **Parts.** A heading opens a part when its folded title starts with the whole word `anexo`, `nuevo anexo`, `texto refundido`, `reglamento` or `estatuto`, with or without a plural `s`, followed or not by a space and a numeral: a whole word made only of the letters `i`, `v`, `x`, `l`, `c` and `d`, digits, or `unico`. The part's name is the slug of those words: `ANEXO II BIS` opens `anexo-ii`, `ANEXOS` opens `anexo`, and `REGLAMENTO GENERAL DE COSTAS` opens `reglamento`. A part lasts until the next heading that opens one, whatever headings come between, and blocks before the first are in none. Headings that give one name open the same part.

   A provision carries the numbers of its title and of each version's heading: the first paragraph directly inside the version whose class is exactly `articulo`. A version without a heading, or whose heading carries no number, carries the title's numbers. Where a provision in a part carries a number that a provision outside it, in another part or in none, carries too, the provision's level puts the part's name and a full stop before that number: `anexo.articulo-1`. A provision in no part never takes a part's name. The level comes from the title's numbers only; the headings count only for where a number repeats.

4. **No number.** A provision whose title carries no number takes its anchor as its level: the slug of the folded anchor, or `precepto` for a block without one. `Norma primera` and `[Información relacionada]` take their anchors.

5. **Shared ids.** Where two or more provisions would have one id by rules 1 to 4, each of them takes its anchor as its level instead, as in rule 4. Where two or more provisions still share an id, none of them is read: the import cuts none of them, and says so in a remark. So no id depends on which of the blocks comes first.

The mirror also holds annexes, which the audit does not read. An annex is a heading with a version that starts with a paragraph of class `anexo` and holds more than that paragraph, the publisher's notes aside. Its level is the slug of its folded title: `ANEXO II BIS` is `anexo-ii-bis`. Where a provision has that id already, or another annex would have it too, the annex takes its anchor as its level; an annex whose id is still taken is left out, with a remark. No annex changes a provision's id. An annex opens a part as any heading does, so a reader that holds no annexes reads each as a heading.

A provision whose title starts with `[`, such as `[Información relacionada]`, is a note of the publisher's: it takes an id like any other provision, and the import cuts none of them.

The mirror never moves a file. Where a later page gives a provision another id, as when the publisher adds a block that shares its numbers, the provision's later versions are filed under the new id and its earlier ones stay where they were.

### Provision ids from Cuba's gazette

Cuba's official gazette, the Gaceta Oficial de la República, publishes its issues as PDF files, which the import does not read, so a person names the provisions of its norms, by this rule. [`vectors/cu-provision-ids.json`](vectors/cu-provision-ids.json) holds its test vectors: norms and their blocks, each with the id it is given. [`goc_ids.py`](../tools/importer/goc_ids.py) applies the rule, and its tests read them.

Since the first issue of 2016, the Gazette prints above each norm a registration number, such as `GOC-2019-406-EX5`: the year, the norm's number in that year's register, and the issue, by its edition and number. The edition is `O`, ordinary; `EX`, extraordinary; `EXE`, special extraordinary; `ES`, special; or `OS`, special ordinary. That number, as printed, is the norm's identifier. Where the number above a norm names another issue by a slip of the press, the norm's identifier is the number that the issue's own table of contents gives it: Ley 181/2025 is `GOC-2025-594-O99`, in issue 99 of 29 December 2025, which prints `GOC-2025-594-O98` above it. A norm first published before then has no such number, and [Norms without a registration number](#norms-without-a-registration-number) gives its identifier.

A provision's id is the norm's identifier in lower case, a slash and one level: `goc-2019-406-ex5/articulo-127`. The identifier is the one of the norm's first publication. For a law that a referendum has to ratify, that is the issue that publishes it as ratified, and an earlier issue that printed the text for the vote gives no identifier: the Family Code, Ley 156/2022, is `GOC-2022-919-O99`, its number in the issue of 27 September 2022, which publishes it as ratified, and not `GOC-2022-819-O87`, its number in the issue of 17 August 2022, before the vote. A norm that amends it, a correction and a later edition have numbers of their own, which its provisions never take, so a wording that a later norm gives article 127 is a version of the same provision. An id is for good: a provision keeps it where a later norm or a correction gives the provision another number.

The rule reads the norm's headings, and the label of each provision: the words that open it and name it. It reads them in the order the Gazette prints them, each folded as in [Spain's rule](#provision-ids-from-spains-gazette). In a norm that gives another norm a new wording, the headings and labels of that wording are the other norm's: they are not read, whether or not they are inside its quotation marks.

1. **Numbers.** The Gazette writes one number in several ways, such as `UNDÉCIMO`, `DECIMOPRIMERO` and `DÉCIMO PRIMERO`, or `ANEXO I` and `ANEXO 2` in one norm, so the rule reads a number by its value. A number is digits, an ordinal in words, as in Spain's rule, or a Roman numeral, which has two letters or more or is `i`, `v` or `x`. A suffix of Spain's rule, such as `bis`, can follow it, with or without a space. A number is not read where it, or its suffix, runs on into a letter or a digit, directly or after a hyphen, as in `5B`, `5-A` and `1ro`.

   The number of an article or of an annex is written in digits, and any other as an ordinal, with its own ending, `o` or `a`, in one spelling: `primero` to `noveno`; the tens, such as `decimo` and `vigesimo`; and a ten and a unit in one word, with one `o` between them, such as `decimoprimero`, `vigesimosegunda` and `decimoctavo`. `unico` and `unica` stay as they are, in every label.

2. **Articles.** The label is `articulo`, a space, which can be missing before digits, and a number. A full stop between the word and the space or the number, a slip of the press, is not read: `Artículo. 137.` is `articulo-137`. Nor is the plural of the word, another slip, before one number in digits, a full stop, a space and a word other than «y»: `Artículos 205. Corresponde` is `articulo-205`. The level is `articulo-`, the number, and a hyphen and the suffix, if there is one. What follows is not read, such as the number of the article's first paragraph after a full stop: `Artículo 3.1.` is `articulo-3`, `ARTÍCULO 230 bis.1.` is `articulo-230-bis`, and `Artículo Único:` is `articulo-unico`.

3. **Dispositions.** A heading whose first word is `disposicion` or `disposiciones` gives the kind of the dispositions after it, up to the next such heading or the next annex. The kind is `general`, `especial`, `transitoria`, `final`, `adicional`, `complementaria` or `derogatoria`, or its plural, with no other word after it. A heading can also join two different kinds in the plural with «y»: the kind is then both, in the singular and in the order printed, so `PRIMERA.` after `Disposiciones Transitorias y Finales` is `disposicion-transitoria-y-final-primera`. A heading with a third kind or any other word is of another kind. The label of a disposition is an ordinal in `a`, and its level is `disposicion-`, the kind in the singular, a hyphen, the ordinal, and a hyphen and the suffix, if there is one: `PRIMERA:` after `DISPOSICIONES TRANSITORIAS` is `disposicion-transitoria-primera`. After a heading of any other kind, an ordinal in `a` is not read. A label can also give the kind itself, in the singular: `DISPOSICIÓN TRANSITORIA ÚNICA:` is `disposicion-transitoria-unica`. Where the Gazette prints no ordinal under such a heading, the heading is the disposition's label: `DISPOSICIÓN FINAL` is `disposicion-final`.

4. **Items.** Any other ordinal is the label of an item, and its level: `SEGUNDO:` is `segundo`. An ordinal in `o` is an item's wherever it stands, since a norm's items can go on after the dispositions of a text that one of them approves.

5. **Annexes.** A heading whose first word is `anexo` or `anexos` opens an annex, which lasts until the next such heading. The annex's name is `anexo-`, its number, which `n`, `no`, `nro`, `num` or `numero` can precede, and a hyphen and the suffix, if there is one; or `anexo-` and its letter, a single one with no other word after it; or, for every other heading, `anexo`. A provision in an annex has the annex's name and a full stop before its own level: `anexo-1.articulo-3`. The words of an annex that are in none of its provisions are one provision, whose level is the annex's name. A text that a norm approves and prints outside an annex has no name of its own here: its articles are read as the norm's.

6. **No label.** What a norm disposes with no label, as an agreement of one sentence does, is one provision, `precepto`.

7. **No id.** Where two or more provisions of the norm as first published would have one id, none of them gets it. A provision that gets no id, or whose label the rule does not read, is left out, as `shared-id` or `no-provision-id`, until this rule is extended, with its test vectors, to name it. So no later page changes an id.

8. **Provisions added later.** A provision that a later norm adds takes the level of its own label, where that level is free. Where the level is taken, it adds `-de-` and a year: an article 8 that a reform of 1992 adds, in a norm whose first article 8 is now numbered 9, is `articulo-8-de-1992`. This holds for every kind of provision, dispositions included. A level is taken where another provision of the norm was ever given it, even if that provision has another number now or has been repealed. The year is the one in the identifier of the norm that adds the provision, or, where that norm has no identifier, the year of the issue that first published it. Where one norm adds two or more provisions that would have one id, none of them gets it, and where the id with the year is taken too, by an addition of the same year, the later provision gets none: each is left out, as `shared-id`.

#### Norms without a registration number

A norm first published before the Gazette printed registration numbers is identified by the issue that first published it and by its own heading: `GO`, the year of the issue, the issue's edition and number, the kind of norm and its number, joined by hyphens. Ley No. 105, first published in extraordinary issue 4 of 2009, is `GO-2009-EX4-LEY-105`, and its article 27 is `go-2009-ex4-ley-105/articulo-27`. The field `act` holds that identifier, and the rules above name the norm's provisions.

1. **Issue.** The year, edition and number are those of the issue's masthead, not of a cover sheet added later or of the Gazette's website. The year is that of the issue, never that of the norm. The edition takes the codes of the registration numbers: `O`, `EX`, `EXE`, `ES` or `OS`. Where the masthead names no ordinary, extraordinary or special edition, and gives an annual number («Número Anual») that counts every edition of the year, the edition is `NA` and the number is that one, as in the mastheads of 1944: «PRIMERA EDICION DEL DIA», «Número Anual 441». A masthead that names such an edition keeps its code, even if it gives an annual number too, as in 1959. Leading zeros are dropped.

2. **Kind and number.** They are those of the norm's heading in the body of the issue, folded as in [Spain's rule](#provision-ids-from-spains-gazette) and written in capitals, with a hyphen for each run of other characters: `LEY`, `DECRETO-LEY`, `RESOLUCION-CONJUNTA`. The number drops leading zeros, and drops the norm's year where the heading adds it: `No. 35/2010` is `35`. A Roman numeral stays: `VII-49`.

3. **No number.** The norm takes `P` and the printed page on which its first words stand, in place of the number: `GO-2013-O11-PROCLAMA-P449`. The second such norm of one kind on one page adds `-2`, the third `-3`, in printed order.

4. **Shared number.** Where two or more norms of one issue have the same kind and number, each of them adds its page in the same way: `GO-2014-O7-RESOLUCION-14-P92`.

5. **First publication only.** A correction, a reprint, an updated or annotated edition, and a number that the Gazette or its website gives the norm later never change the identifier.

6. **First publication not found.** The norm has no identifier, and is not imported, until its issue is known. For a numbered ley, decreto-ley or decreto, an official text or a Gazette record that names the issue is enough for the identifier, and the import's description says so. For a numbered decreto alone, where no such text is found, two independent printed sources that agree on the issue are enough too. A norm under rule 3 or 4 needs the issue itself.

7. **For good.** If an earlier publication is found after the import, the identifier stays, and the norm's entry records the finding.

8. **Two issues with one number.** Where one year has two issues with the same edition and number, their norms get no identifier, and are not imported, until this rule is extended to tell them apart.

Many of these issues are published as scans, some with a text layer full of misread letters. Such a layer is not the text. The text is then read from the page images twice, by two readings that do not see each other, and each difference between them is settled on the image. Its `tier` is `official-transcribed`, and the import's description says how it was read. Where an issue can be had only inside an archive, such as a RAR file that holds the PDF file, the raw copy is the archive, the file that the publisher served, and the import's description gives the name and the SHA-256 of the PDF file inside it.

## A snapshot file

```text
---
provision: wage-act/3
version: 2026-01-01
...
sha256: 6e27b8c976f1c629fcb1db945291cb552e51390a0235492d2fc431ca651e3f7a
---
3. Minimum wage

The minimum wage is 12.50 per hour.

This text is invented for Open World Laws. It is not the law of any real place.
```

A snapshot file is these bytes, in this order:

1. `---` and a line feed.
2. The front matter: one line per field, each ending in a line feed.
3. `---` and a line feed. This is the first line after the opening one that is exactly `---`; in bytes, the first `\n---\n` that starts at or after the file's fourth byte.
4. The text: every byte after that line feed, to the end of the file. A file whose text was [taken down](#takedowns) has none, and ends with part 3, and so does a [marker](#markers), which never held one.

`sha256` is the SHA-256 of the text, the bytes of part 4 exactly as stored, and of nothing else; for a marker, it is the SHA-256 of no bytes. A reader that checks a quote reads those bytes, confirms their hash, and searches them. Git stores snapshot files byte for byte, with no line-ending conversion, and no linter or fixer in this repository changes them, so the bytes a reader gets are the bytes that were hashed. The manifest also gives the hash of the whole file, `file_sha256`.

The file name ends in `.md`, so GitHub shows the front matter as a table with the text below it. The text's words are the publisher's; how a page's structure becomes lines of text is the business of the extraction. The text may hold a line of `---` of its own: only the first such line, the one that closes the front matter, is special.

### Front matter

The front matter is a strict, flat subset of YAML, so that a parser of a few lines reads it exactly:

- Each field is on its own line, as `key: value`, or `key:` with nothing after the colon when the field is empty, which is `null`. The first 23 fields of the table below are always present, in its order. The last two come after them, in that order, only in a snapshot that gives them: `first_published`, in a snapshot of a [first-published wording](#first-published-wordings), and `requested_by_id`, in a snapshot that names the account that asked for it. There are no other lines: no comments, blank lines, indentation, lists or nesting.
- `authentic` is `true` or `false`, and `first_published` is `true`. `norm`, `extract` and `requested_by_id` are whole numbers, in digits.
- `act`, `requested_by`, `title` and `publisher` are JSON strings in double quotes, written the one way that `json.dumps(value, ensure_ascii=False)` in Python writes them: characters outside ASCII as themselves, and `"` and `\` escaped. An empty string is not allowed; the field is left empty instead.
- Every other value is written bare, without quotes, with no space at either end.
- Values are one line of text: no control characters and no line separators.

A general YAML parser reads most of this the same way, but turns some values into other types: dates into date objects, for example, and the language tag `no` into false. Read front matter by the rules above instead.

| Field | Written | Meaning |
| --- | --- | --- |
| `provision` | bare | The provision id. It matches the file's path. |
| `version` | bare, date | The day this wording came into force, or the day it was first retrieved; for a marker, the day from which the mirror holds no wording; for a [corrected wording](#first-published-wordings), the day the correction was published. It matches the file's name. |
| `language` | bare | The language of the text, as a BCP 47 tag. It matches the file's name. |
| `authentic` | `true` or `false` | `true` when this text is legally authoritative. `false` for a version that is not, such as a consolidated text that its publisher offers for information only. |
| `gazette` | bare, link, or empty | For a text that is not authentic: the gazette issue where the authentic text appeared, for a marker, the issue of the change in force from its day, and for a [corrected wording](#first-published-wordings), the correction. Required when `authentic` is `false` and `tier` is `official`; otherwise usually empty. |
| `act` | quoted, or empty | The norm the provision belongs to, under the identifier its publisher gives it, such as `BOE-A-2015-11430`, or, for a norm of Cuba's gazette [without a registration number](#norms-without-a-registration-number), the one that the rule for those norms gives it. Empty when it has neither. |
| `status` | bare | `in-force`, `repealed`, `annulled` (struck down by a court), `spent` (its effect is exhausted) or `not-yet-in-force`, as the publisher states it on the day the text was retrieved: the scale of a norm entry's `status`. Or `not-held`, for a [marker](#markers). |
| `requested_by` | quoted, or empty | The GitHub account that asked for the import, by its login when it asked. Empty for the project's own imports. |
| `title` | quoted, or empty | The provision's heading, as the publisher gives it, without the label of the provision's kind and number that opens it, such as `Artículo 48.`. Empty when it has none, as when the heading is that label alone, and for a marker. |
| `publisher` | quoted | The publisher the text was taken from, by name. |
| `url` | bare, link | The page the text was taken from, on a domain of a publisher that the main repository's registry lists for the jurisdiction: the official publisher's, or a [secondary publisher's](#a-text-from-a-secondary-publisher) where the official file cannot be had. |
| `retrieved` | bare, date | The day the text was taken from the publisher. When `fetched_at` is given, its date. |
| `tier` | bare | `official`: official text, readable by machine. `official-transcribed`: official text published as scans, typed out and read a second time. `secondary`: text from a recognised database other than the official publisher. |
| `licence` | bare | The publisher's licence for the text, as an id from `tools/licences.toml`, such as `cc-by-4.0`. |
| `verification` | bare | `fetched`: the import workflow fetched the page and cut the text out of it. `manual`: a person imported the text by hand, because the workflow could not fetch or read the page, or does not put its text together. |
| `norm` | number | The normalisation version the text is stored under. Only `1` exists. |
| `extract` | number | The extraction version: how the page became text, as [`tools/text/README.md`](../tools/text/README.md) specifies it. Only `1` exists. |
| `rank` | bare | The kind of norm: `constitution`, `treaty`, `statute`, `regulation`, `decree`, `notice`, `agreement` or `other`. |
| `raw_sha256` | bare, or empty | The SHA-256 of the page's bytes as fetched, which is also their key in the evidence store. Required when `verification` is `fetched`. Empty when no raw copy was kept. |
| `fetched_at` | bare, time, or empty | When the raw copy was fetched: for one [taken from a web archive](#a-raw-copy-from-a-web-archive), when the archive made the capture. Given exactly when `raw_sha256` is. |
| `capture` | bare | The public web-archive capture asked for at import, as a second copy of the page, or the one that the raw copy was [taken from](#a-raw-copy-from-a-web-archive). `captured`: it was made, when the page was fetched or later. `failed`: the request failed, or the archive gave only a capture it had made before the fetch. `none`: none was asked for. A capture made later is a capture entry, and this field stays as it was. |
| `capture_url` | bare, link, or empty | The link to the capture. Given exactly when `capture` is `captured`. It gives the time the capture was made, in UTC, as 14 digits before the page's own link: `https://web.archive.org/web/20261209090000/<page>` was made at `2026-12-09T09:00:00Z`. A manual import can link a capture in [another archive](#a-raw-copy-from-a-web-archive), whose link has another form. |
| `sha256` | bare | The SHA-256 of the text. |
| `first_published` | `true`, or absent | Given only in a snapshot cut from a norm as its official gazette first published it, not from a consolidated text. Its wording is the one the gazette first published, which the mirror holds from the norm's first day until the provision's next version, a marker, or in a manual import the wording that a later norm gives the provision; or, where `gazette` links a correction of errors and `url` the norm's own first publication, one put together from the two. [First-published wordings](#first-published-wordings) says what such a wording says, and what it does not. |
| `requested_by_id` | number, or absent | The numeric id of the account in `requested_by`, which stays that account's when it changes its login, and which GitHub never gives to another account. Given exactly when `requested_by` is. The import takes it from the event that carried the request, when it records the request, and never from a lookup of the login afterwards: a login that an account gives up can be taken by another one. So a reader that names the account, as to credit it, names it by this number. |

### Rules across fields and files

- `provision`, `version` and `language` are the ones the file's path gives.
- `raw_sha256` and `fetched_at` are both given or both empty, and a fetched text has them. `retrieved` is the date of `fetched_at`.
- `capture_url` is given exactly when `capture` is `captured`.
- The time in `capture_url` is not before `fetched_at`: a capture is made after the fetch, as a capture entry is, or is the fetch itself, where the raw copy was [taken from it](#a-raw-copy-from-a-web-archive).
- `status` is the provision's on the day in `retrieved`, not the version's own in its own period, except that a version that comes into force after that day is `not-yet-in-force`, and a marker is `not-held`. So a version whose text is only a mark, such as `(Derogado)`, was repealed or annulled while it was the wording in force, even where its `status` says `in-force` because a later wording is in force on that day; a reader learns when from that version's text and its date. Article 202 of Spain's Civil Code, `boe-a-1889-4763/articulo-202`, reads `Artículo 202. (Derogado)` in its version of 2001-01-08 and has a new wording from 2021-09-03, so that version says `in-force`.
- An official text that is not authentic, such as a consolidated text, names in `gazette` the gazette issue where the authentic text appeared.
- `licence` is in `tools/licences.toml`, with the class `open`.
- A snapshot gives `first_published` exactly when the norm entries that name its raw copy give it.
- A norm with a snapshot that gives `first_published` has a norm entry, and its cut entries list each of its [markers](#markers), by provision and version.
- A snapshot gives `requested_by_id` exactly when it gives `requested_by`, and it is a whole number from 1.
- Dates and times are real ones.
- Two versions of a provision in one language that follow each other, in the order of their dates, never hold the same text: a new version needs new wording. A wording may come back after another one, as when an amendment is undone. The version that brings it back is a file of its own, whose text and `sha256` are those of the earlier version.
- A marker, whose `status` is `not-held`, has no `title` and no text, and its `sha256` is the SHA-256 of no bytes. Two markers of a provision in one language never follow each other, and the takedown list never names one.
- Within a jurisdiction, no provision id is the first levels of another.

A consolidated text, which a publisher offers to inform, with later amendments worked in, is stored with `authentic: false` and stays so: a later file never makes it authentic, and readers show it as informative.

### The text's stored form

Normalisation version 1, `norm: 1`, stores the text:

- in UTF-8, in Unicode normal form NFC;
- with line feeds only, and no carriage return;
- with no byte-order mark;
- with no space or tab at the end of a line;
- not empty, and ending in exactly one line feed.

A marker has no text, so nothing of this form applies to it. The checks test this form and never change a text. The normaliser that produces it is [`tools/text/normalise.py`](../tools/text/normalise.py), which [`tools/text/README.md`](../tools/text/README.md) specifies exactly, with test vectors: a text passes the check exactly when normalising it changes nothing. The import runs it after it cuts the text out of the page (extraction version 1) and before it hashes the text and writes the file. The same specification defines the matching form, in which a reader looks for a quote in a text: both are put in NFC, every run of white space, no-break and other Unicode spaces included, counts as one space, and nothing else is folded. A change to the stored form is a new normalisation version: new snapshots name it in `norm`, files already in the mirror keep their version and their bytes, and the checks learn the new version's form in the same pull request.

## The manifest

The manifest lists every snapshot file, every norm entry, every capture entry, every cut entry and every note entry with their hashes, so that a reader finds a text without listing the repository, and can confirm that it read the commit its pin names. It is generated from the snapshot files, the norm entries, the capture entries, the cut entries and the note entries, and the same inputs always give the same bytes, so the committed manifest is checked against a fresh build byte for byte.

```text
manifest.json                              the licences, and each jurisdiction's part
manifest/<folder>.json                     a jurisdiction's part: its files of entries
manifest/<folder>/snapshots/<xx>.jsonl     snapshot entries, one per snapshot file
manifest/<folder>/norms/<xx>.jsonl         norm entries, one per fetch of a norm
manifest/<folder>/captures/<xx>.jsonl      capture entries, one per capture made after an import
manifest/<folder>/cuts/<xx>.jsonl          cut entries, one per cut of a raw copy, saying what it left out
manifest/<folder>/notes/<xx>.jsonl         note entries, one per read of a wording's notes
```

- `<xx>` is the first two hexadecimal characters of the SHA-256 of the entry's provision id, for a snapshot entry or a note entry, of its norm id, for a norm entry or a cut entry, or of its `raw_sha256`, for a capture entry, as UTF-8. All the entries of one provision, of one norm, or of one raw copy, are in one file, a norm's cut entries have the same `<xx>` as its norm entries, a wording's note entries have the same `<xx>` as its snapshot entry, and a jurisdiction has at most 256 files of each kind. Spain's 12,500 or so norms come to about 50 norm entries a file, and adding a text changes a few small files that are easy to read in a diff.
- `manifest.json` gives the SHA-256 of each jurisdiction's part, and each part gives the SHA-256 of each of its files of entries, so the SHA-256 of `manifest.json`, which the pin records as `manifest_sha256`, covers every byte of the manifest. Each snapshot entry gives its file's `file_sha256` and `text_sha256`, so it also covers every snapshot file.
- `manifest.json` and the parts are JSON documents: UTF-8, two-space indentation, keys in the order of their schema, characters outside ASCII as themselves, and a line feed at the end.
- Each line of a `.jsonl` file is one entry: a JSON object with its keys sorted, no spaces, characters outside ASCII as themselves, ending in a line feed. That is `json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` in Python.
- Jurisdictions and licences are sorted by id, files of entries by path, snapshot entries by path, norm entries by norm, then by `fetched_at`, capture entries by `raw_sha256`, then by `captured_at`, then by `capture_url`, cut entries by norm, then by `cut_at`, then by `raw_sha256`, and note entries by path, then by `read_at`.

### `texts-manifest/1`: `manifest.json`

| Field | Meaning |
| --- | --- |
| `schema` | `"texts-manifest/1"`. |
| `licences` | The licences accepted for law text, from `tools/licences.toml`, sorted by id. Each has `licence`, the id front matter uses; `name`; `url`, where its terms are published; and `licence_class`, `open` or `restricted`. |
| `jurisdictions` | Every jurisdiction with a snapshot or a norm entry, sorted by id. Each has `jurisdiction`; `folder`; `path`, its part, `manifest/<folder>.json`; `file_sha256`, the SHA-256 of that part; `snapshots`, its number of snapshot files; and `norms`, its number of norm entries. |

### `texts-manifest-jurisdiction/6`: `manifest/<folder>.json`

| Field | Meaning |
| --- | --- |
| `schema` | `"texts-manifest-jurisdiction/6"`. |
| `jurisdiction` | The jurisdiction, such as `ZZ`. |
| `folder` | Its folder, which also names this file, such as `ZZ--harbour` for `ZZ/harbour`. |
| `snapshot_files` | The files of its snapshot entries, whose lines follow `texts-snapshot-entry/5`, sorted by path. Each has `path`, `file_sha256`, and `entries`, its number of lines. Empty when the jurisdiction has no snapshot. |
| `norm_files` | The files of its norm entries, whose lines follow `texts-norm-entry/2`, the same way. Empty when it has no norm entry. |
| `capture_files` | The files of its capture entries, whose lines follow `texts-capture-entry/1`, the same way. Empty when it has no capture entry. |
| `cut_files` | The files of its cut entries, whose lines follow `texts-cut-entry/2`, the same way. Empty when it has no cut entry. |
| `note_files` | The files of its note entries, whose lines follow `texts-note-entry/1`, the same way. Empty when it has no note entry. |

### `texts-snapshot-entry/5`: a line of `manifest/<folder>/snapshots/<xx>.jsonl`

One snapshot file: every field of its front matter, with the same value, three of them under their shared names, and five facts about the file.

| Field | Meaning |
| --- | --- |
| `path` | The snapshot file's path. |
| `jurisdiction` | The jurisdiction whose folder holds it. |
| `norm` | The front matter's `act`. |
| `normalisation` | The front matter's `norm`. |
| `text_sha256` | The front matter's `sha256`: the SHA-256 of the text, or of no bytes for a marker. |
| `licence_class` | The class of its licence, from `tools/licences.toml`. |
| `file_sha256` | The SHA-256 of the whole file, front matter and text. |
| `taken_down` | The day the file's text was taken down, as `takedowns.json` gives it, or `null`. When given, the file holds its front matter only, and `text_sha256` is the hash of the text it held. |
| Every other field | The front matter field of the same name: `provision`, `version`, `language`, `authentic`, `gazette`, `status`, `requested_by`, `title`, `publisher`, `url`, `retrieved`, `tier`, `licence`, `verification`, `extract`, `rank`, `raw_sha256`, `fetched_at`, `capture` and `capture_url`; and `first_published` and `requested_by_id`, each given only where the front matter gives it. |

### `texts-norm-entry/2`: a line of `manifest/<folder>/norms/<xx>.jsonl`

What the publisher said about one whole norm when one raw copy of it was fetched. Norm entries are the one part of the manifest that no other file produces: the import workflow adds them, or a person, for a manual import that keeps a raw copy, and the generator only sorts them into their files. Like snapshot files, they are only ever added. A norm gains an entry when its raw copy changes, and the entry with the latest `fetched_at` is the current one. No two entries share a jurisdiction, a norm and a `fetched_at`.

A norm entry can stand without snapshot files. The collection records a norm without cutting its text: it fetches the page, keeps the raw copy in the evidence store and adds the norm entry. So a reader such as the corpus audit finds the raw copy of every norm of a collection through its norm entries, while the mirror holds texts only for the norms someone asked for. The snapshot entries alone say which texts the mirror holds: a norm has texts when snapshot entries of its jurisdiction give it as `norm`, each cut from the raw copy its `raw_sha256` names. A norm cut later from the raw copy of its current entry gains snapshot files and no norm entry, so a norm entry never says whether its raw copy was cut. When no snapshot entry names the raw copy of a norm's current entry, the mirror may lack versions that raw copy holds: either it was not cut, or its cut found no version that the mirror did not hold. A [cut entry](#texts-cut-entry2-a-line-of-manifestfoldercutsxxjsonl) of that raw copy says that it was cut, and what the cut left out.

| Field | Meaning |
| --- | --- |
| `jurisdiction` | The jurisdiction whose collection the norm belongs to. It owns the folder the entry is in. |
| `norm` | The norm, under the identifier its publisher gives it, or the one that this contract gives a norm of Cuba's gazette [without a registration number](#norms-without-a-registration-number). Snapshots of its provisions give the same value in `act`. |
| `title` | The norm's title, as the publisher gives it. |
| `rank` | The kind of norm, on the scale of the front matter's `rank`. |
| `dated` | The date the norm bears, such as the day it was signed. `null` when the publisher gives none. |
| `published` | The day it was published in the official gazette, or `null`. |
| `in_force_from` | The day it came into force, as the publisher states it, or `null`. |
| `ended` | The day it stopped being in force, by repeal, annulment or otherwise, or `null`. |
| `updated` | The day of the publisher's last update of the text, where it gives one, or `null`. Some publishers' terms ask that reuse shows it. |
| `status` | `in-force`, `repealed`, `annulled` (struck down by a court), `spent` (its effect is exhausted) or `not-yet-in-force`. |
| `publisher` | The publisher, by name. |
| `url` | The norm's page, on a domain of a publisher that the registry lists, as for a snapshot's `url`. |
| `raw_sha256` | The SHA-256 of the raw copy as fetched, which is also its key in the evidence store. |
| `fetched_at` | When the raw copy was fetched. |
| `licence` | The publisher's licence, as an id from `tools/licences.toml`. |
| `licence_class` | The licence's class, from the same file. |
| `first_published` | `true`, given only when the raw copy is the norm as its official gazette first published it, such as an item of Spain's gazette, and not a consolidated text. The snapshots cut from it give it too. |
| `related` | Given exactly when `first_published` is: the records of other norms that the cut of this raw copy read, each fetched with it and kept in the evidence store, or, in a manual import, the publications of other norms that the person read, kept there too, sorted by norm. Each has `norm`; `url`, the page its record was fetched from; `raw_sha256`, the SHA-256 of that page as fetched; and `fetched_at`. [First-published wordings](#first-published-wordings) says which records a cut reads. Empty when it read none. |

### `texts-capture-entry/1`: a line of `manifest/<folder>/captures/<xx>.jsonl`

A capture of a page in a public web archive, made after the import that fetched the page. The import asks for a capture when it fetches a page, and the front matter's `capture` says how that went. When the request failed, a later run asks again, and a capture it gets is recorded here, because a snapshot file never changes. Like norm entries, capture entries are only ever added, and the generator only sorts them into their files. Each names a raw copy that a snapshot or a norm entry of the same jurisdiction names, and is not made before that raw copy was fetched. No two entries share a jurisdiction, a `raw_sha256` and a `capture_url`.

A reader that shows a snapshot finds its later captures by the snapshot's `raw_sha256`, in the capture file that hash gives, beside any `capture_url` in its front matter. A capture shows the page as it was when the archive made it, which can differ from the raw copy if the publisher changed the page in between. The raw copy in the evidence store is the copy the text was cut from.

| Field | Meaning |
| --- | --- |
| `jurisdiction` | The jurisdiction. It owns the folder the entry is in. |
| `raw_sha256` | The raw copy whose page was captured, as its snapshots and its norm entry name it. |
| `url` | The page that was captured. It can differ from the snapshots' `url`, where a publisher serves the text the import reads at one address and the page people read at another. |
| `capture_url` | The link to the capture. |
| `captured_at` | When the capture was made. |

### `texts-cut-entry/2`: a line of `manifest/<folder>/cuts/<xx>.jsonl`

What one cut of a norm's raw copy left out: each block of a provision, and each version of one, that the import did not write, and why. A publisher's page does not always say what the mirror needs, as when it gives a version no day, or lists a provision's wordings out of the order of their days. The import leaves those out, and its cut entry says so, so that a reader can tell that the mirror lacks a provision, or a version of one, and why. Like norm entries, cut entries are only ever added, and the generator only sorts them into their files. The import adds one each time it cuts a raw copy, unless the latest entry for that raw copy lists the same, and so does a person who cuts one for a manual import. Each names a raw copy that a norm entry of the same jurisdiction and norm names, and is not made before that raw copy was fetched. No two entries share a jurisdiction, a norm, a `raw_sha256` and a `cut_at`.

The record for a norm is the latest cut entry of its current entry's raw copy: of the cut entries whose `raw_sha256` is that of the norm entry with the latest `fetched_at`, the one with the latest `cut_at`. A norm with no such entry has no record: its current raw copy was not cut, or was cut before cut entries began, and the mirror does not say what that cut left out. An empty `left_out` says that the cut left out no provision and no version.

`left_out` lists provisions only. Parts of the page that are not provisions, which the mirror never holds, are not in it: headings, a preamble, signatures, and the publisher's notes filed as provisions, such as `[Información relacionada]`. An item names a version by the day the page gives it, and a snapshot of the same provision and day can still hold another wording: where the page lists a provision's wordings out of the order of their days, the import keeps the page's last wording from the latest of their days, and the wording the page gives for that day is an item.

| Field | Meaning |
| --- | --- |
| `jurisdiction` | The jurisdiction. It owns the folder the entry is in. |
| `norm` | The norm, as its norm entries give it. |
| `raw_sha256` | The raw copy that was cut, as a norm entry of the same norm names it. |
| `cut_at` | When it was cut. |
| `left_out` | Each block of a provision, and each version of one, that the cut left out. Each item has `block`, the block's id in the page, or `null` when it has none; `title`, the block's title in the page, or `null` when it has none; `provision`, the provision id the block's snapshots have or would have, or `null` when the block gets none; `version`, the day the page gives the version left out, or `null` for the whole block, and for a version that gives no day; `reason`, one of the codes below; and `remark`, the import's remark on it, in words, which can name more than the one item. |

A reader counts what the mirror lacks by `reason`:

| `reason` | What was left out |
| --- | --- |
| `no-day` | A version that gives no day it came into force. |
| `before-made` | The whole block, since one of its versions comes into force before the day the norm was made, which only a mistyped day does. |
| `cannot-cut` | A version whose text cannot be cut cleanly, as one that holds an image. |
| `replaced-by-left-out` | A wording that a version left out for another reason replaced, which would read as in force after the day it was replaced. |
| `same-day` | A version from the same day as another that the page lists after it, which is kept. |
| `undone` | A version that a later norm undid before it came into force. |
| `out-of-order` | A wording that the page lists out of the order of the days, which a [marker](#markers) stands for. |
| `unknown-kind` | The whole block, which is of a kind the import does not know. |
| `no-provision-id` | The whole block, whose title and anchor give no valid provision id. |
| `shared-id` | The whole block, which would share its provision id with another, so that neither is cut. |
| `repeats-taken-down` | A version that would hold the text of a version next to it that was [taken down](#takedowns): the two would hold the same text one after the other, which the checks refuse. |
| `corrected` | A [first-published wording](#first-published-wordings) that a correction of errors corrected, which a marker from the norm's first day stands for, until the [corrected wording](#first-published-wordings) where the mirror holds one: the remark says so. |
| `changed-from-start` | A first-published wording that a later change reaches from the norm's first day, or from before it, which a marker from the first day stands for. In a manual import, also the first wording of a provision that was changed later, where the norm's raw copy is a [text brought up to date](#first-published-wordings) that does not give it. |
| `changed` | A first-published wording from the day of the first later change that the norm's record lists for it: the item's `version` is the day of the marker, and its remark names the change and the record that gave the change's reach. A [wording put together](#first-published-wordings) can stand in the marker's place from that day: the remark then says so, and names the publications that it comes from. |

[The importer's README](../tools/importer/README.md#versions) gives the rule behind each code for Spain's gazette.

### `texts-note-entry/1`: a line of `manifest/<folder>/notes/<xx>.jsonl`

The publisher's notes beside one wording the mirror holds, as one read of a raw copy found them. A consolidated page gives notes beside a provision's wordings, such as which norm changed the provision and from when, and the import sets them aside from the text. A note entry keeps those that speak of the wording, with the days that their class and their words give, so that a reader can show them beside the wording as a hint for a person to check against the norm that wrote it. Nothing in a note entry can be cited, any more than in a cut entry. Like cut entries, note entries are only ever added, and the generator only sorts them into their files.

The import adds an entry for each wording of a consolidated text that it writes, and for each wording of the cut that the mirror already holds with the same text, unless that wording's current entry gives the same notes. So a note that the publisher adds later reaches the record, and an entry whose `notes` is empty says that the wording was read and its page gave no note to keep. A [marker](#markers) gets no entry, and neither does a [first-published wording](#first-published-wordings), whose page gives no notes. The importer's `notes` command adds the entries of the wordings that the mirror held before note entries began, each read from the raw copy it was cut from, as the evidence store keeps it.

A wording's current entry is its latest: of the note entries whose `path` is its snapshot file, the one with the latest `read_at`. Each entry names a snapshot file that holds a wording, with that file's jurisdiction, norm, provision and version, and a raw copy that a norm entry of the same jurisdiction and norm names, and is not read before that raw copy was fetched. The raw copy can be a later one than the wording was cut from, which gives the wording with the same text. No two entries share a jurisdiction, a `path` and a `read_at`.

| Field | Meaning |
| --- | --- |
| `jurisdiction` | The jurisdiction. It owns the folder the entry is in. |
| `path` | The wording's snapshot file. |
| `norm` | The norm, as the snapshot gives it in `act`. |
| `provision` | The provision, as the snapshot gives it. |
| `version` | The version, as the snapshot gives it: the day the mirror holds the wording from. |
| `raw_sha256` | The raw copy the notes were read from, as a norm entry of the same norm names it. |
| `read_at` | When the import read them. |
| `block` | The id in the page of the block the wording comes from, or `null` when it has none. |
| `written_by` | The norm that the page names as the wording's own: the norm whose change gave the wording, or the norm itself for its first wording. |
| `page_day` | The day the page gives the version the wording comes from. It differs from `version` only where the page lists a provision's wordings out of the order of their days, and the mirror holds the page's last wording from the latest of their days. |
| `notes` | The notes kept, in the page's order. Empty when the page gives none to keep. Each has `class`, the note's class in the page, or `null` when it has none; `text`, its words, as one line, up to where it starts to quote an earlier wording, or `null` when its provision was [taken down](#takedowns); `quotes_earlier`, whether it went on to quote an earlier wording, which `text` leaves out; `class_day`, the day its class gives, or `null`; and `word_days`, each day its words give after one of the phrases below, in the order they come, each once, or empty. |

An entry keeps two kinds of note:

- A note that names the wording's own norm, the one `written_by` gives, in the publisher's reference to a norm, as Spain's gazette writes «Ref. BOE-A-2012-9364»; an anchor after the reference, such as `#df-10`, is not read. Spain's gazette repeats every earlier change note beside each later wording, so its change notes are read one paragraph at a time, and a wording keeps those that name its own norm, never another norm's.
- A note whose class dates the version, as Spain's gazette gives the class `noDesde20120901` to a note that says «esta última actualización … surte efectos desde el 1 de septiembre de 2012». It speaks of the wording itself and names no norm. The class `noDesde99999999` gives no day; the gazette uses it on notes about court rulings and partial repeals.

The mirror holds a provision's words in snapshot files only. A note that goes on to quote an earlier wording, as Spain's gazette does after «Redacción anterior:», is cut there: `text` keeps the words before it, and `quotes_earlier` says that it went on. A note with no words of its own before the quote is not kept.

`class_day` is the day a class such as `noDesde20120901` gives. `word_days` are the days the note's words write as `<day> de <month> de <year>`, such as «1 de septiembre de 2012» or «1º de enero de 1995», after one of these phrases, in capitals or not, with no full stop or semicolon between the phrase and the day:

- «con efecto» and «con efectos»;
- «surte efecto», «surte efectos», «surten efecto» and «surten efectos»;
- «entra en vigor», «entran en vigor», «entrará en vigor» and «entrarán en vigor»;
- «produce efecto», «produce efectos», «producen efecto» and «producen efectos»;
- «producirá efecto», «producirá efectos», «producirán efecto» and «producirán efectos».

A note that gives two days gives both, in the order of its words: «La derogación del apartado 4 produce efectos el 1 de enero de 2025, la modificación del apartado 2 entra en vigor el 1 de enero de 2024, y el nuevo apartado 5 entra en vigor el 18 de marzo de 2023» gives 2025-01-01, 2024-01-01 and 2023-03-18. A day that is not a real date is not given.

The two fields keep apart what the class says and what the words say, since they can differ: beside the wording of 5 March 2015 of article 115 of Spain's Law 39/2007 on the military career, the gazette's class `noDesde20140305` gives 5 March 2014, before the Organic Law 8/2014, whose change the note dates, was made on 4 December 2014, and the note's words say 5 March 2015. They claim only that the note, read so, gives those days. They do not claim:

- that the wording was in force, or applied, from any of them. The wording's `version` stays the day the mirror holds it from, as the publisher dates it;
- that a day concerns the whole provision rather than the part the note names, as in «Se modifica el apartado 1, con efectos desde el 1 de septiembre de 2012»;
- that it is a calendar day from which the text applies: notes on Spain's Law 27/2014 on corporate tax say «con efectos para los períodos impositivos que se inicien a partir de» a day;
- that the list is complete. A change can take effect on a day that no note of the page mentions, and few changes get a note whose class dates them. Article 90 of Spain's Law 37/1992 on VAT has a note of class `noDesde20120901` beside its wording of 15 July 2012, and none beside its wording of 20 January 1995, whose day of effect, 1 January 1995, comes only from the words of its change note: «Se modifica el apartado 1, con efectos desde el 1 de enero de 1995, por el art. 78.1 de la Ley 41/1994, de 30 de diciembre». A change note without such words gives no day.

So a reader shows a day only beside the note's words, and how it was read, for a person to check against the norm that wrote the wording.

## Markers

A publisher's page does not always say which wording of a provision was in force when. Spain's gazette lists a provision's wordings in the order in which it worked the amendments in, each on the one before it, so when it works in an amendment after one that comes into force later, the page gives the wording with both from the later day, and no wording for the days between. The import keeps what the page does say, as [the importer's README](../tools/importer/README.md#versions) describes, and writes a marker for the rest: a snapshot file whose `status` is `not-held`, with no `title` and no text. It says that the mirror holds no wording of the provision from its version's day until the provision's next version, and its `gazette` names the issue of the change in force from that day. The import cuts article 599 of Spain's Judiciary Act, `boe-a-1985-12666/aquinientosnoventaynueve`, into its wordings up to that of 2022-07-29, a marker from 2024-08-06, and the wording of 2024-08-22, and the norm's cut entry lists the wording that the page gives for 2024-08-22, which the marker stands for, as `out-of-order`.

A marker is a version like any other: its file sits where its provision and its day say, the manifest lists it, and it ends the wording before it. It is never a wording: no citation can quote it, and a reader that shows a provision on a day from a marker to the next version shows that the mirror holds no wording for that day. A marker is not a takedown either: a file taken down held a text, which the mirror no longer holds, while a marker never held one. An import that would write a wording where the mirror holds a marker, or a marker where it holds a wording, is refused.

One change to a marker is allowed, in a manual import. When the text of a wording that a marker stands for is found later, the wording can take the marker's place: the same file, of the same provision, version and language, then holds the wording's front matter and its text. The pull request that does this says where the text was found. No text is lost and no citation breaks, since a marker never held a text and none can quote it. The file then holds a wording, and never changes again but for a takedown. The norm's cut entry that lists the marker stays as it is, like every entry, and the import adds a later one for the same raw copy, whose `left_out` no longer lists that version. Where the norm's own page is not fetched again for the import, its norm entry stays as it is too, and does not list in `related` the publication that prints the wording: the wording's own `gazette`, `url` and `raw_sha256` name it. A marker never takes the place of a wording, nor of another marker, and is never removed.

## First-published wordings

Some norms have no consolidated text: their publisher holds them only as the official gazette first published them. The import cuts such a norm from its first publication, and each of its snapshots gives `first_published: true`, as does the norm entry of its raw copy. A reader tells such a wording from a consolidated one by that field alone, whoever the publisher.

Such a wording is the one the gazette first published, and the mirror holds it from the norm's first day, the day the norm came into force, until the provision's next version, a [marker](#markers). It says this and no more: from the norm's first day until the marker, the publisher's record of the norm lists no later change that names the provision. A change by a norm that does not name it is not shown. The record of Spain's Law 54/1978 on political parties, `BOE-A-1978-29843`, lists one later change, its repeal in 2002, so the mirror holds its articles until 2002-06-29. But the Organic Law 3/1987 on the financing of political parties, `BOE-A-1987-15276`, in force from 4 July 1987, says «Quedan derogadas cuantas disposiciones se opongan a lo previsto en esta Ley», and it rules what article 6 of the Law 54/1978 ruled; the record of the Law 54/1978 does not list it, and the mirror holds article 6 as first published until 2002 all the same. The same holds for what the Constitution of 1978 displaced in the laws made before it. So a reader shows such a wording as the one the gazette first published, and never as the wording in force on a day.

The marker comes on the day of the first later change that the norm's record lists for the provision, or for the whole norm where the record does not say which provision; from then on the mirror holds no wording of it. The record gives each change as a reference to the changing norm: a kind, such as a repeal, and words, which name what it changes.

- A correction of errors marks what it corrects from the norm's first day, so that the mirror holds no wording as it was before the correction. The import reads the correction's own record to learn which provisions it corrects. When that record cannot be read, names none, or names a provision the norm does not have, the correction marks what the norm's record names for it, and the whole norm when that names none or names what the norm does not have. The correction of Spain's Royal Decree-law 20/1977 on elections, `BOE-A-1977-7445`, names ten of its articles, which have a marker from the first day, 1977-03-24.
- A reference whose words name a part that the norm does not have takes its reach from the changing norm's own record: from that record's reference back to this norm. The record of the same decree-law lists the Royal Decree 33/1979, `BOE-A-1979-364`, as changing «el art. 65.2 y se hace público el Escrutinio del capítulo III del título VII», and the decree-law has no title VII with a chapter III; the decree's own record says «capítulo III del título VI», the chapter of articles 64, 65 and 66. So the change marks those three articles from 1979-01-05, and the decree-law's other articles stay held until its repeal, on 1985-06-21. When the changing norm's record cannot be read, or its reference too names a part the norm does not have, the change marks the whole norm. The cut entry's remark says which record gave the reach.
- A repeal or an annulment of the whole norm marks every provision from the day its record gives for the norm's end. Any other change marks from the day its record dates it: the day it takes effect, where its words say so, as Spain's gazette does with «con efectos de»; otherwise the day the changing norm was made, which comes no later than the day it took effect, so that it can only shorten what the mirror holds. A change given effect before its own making is not seen unless the record says «con efectos de».
- A reference that adds to a provision the norm has, such as a paragraph, a letter or a section, marks that provision. One that adds a whole new provision marks none, and the new provision gets no wording. When the words do not tell which, it marks the provision they name.
- A reference that only develops, applies or cites the norm marks nothing. A reference of a kind the import does not know counts as a change.

A person who imports a norm by hand can read a changing norm itself, and not only a record of it. Its own words then say which provisions it changes, and from which day. Where it prints the whole new wording of a provision, that wording can be the provision's next version from that day, in the place of the marker. It is a first-published wording too: its text, `gazette`, `url`, raw copy and `fetched_at` are those of the changing norm's publication, `act` stays the norm the provision belongs to, and that norm's entry lists the publication in `related`, with two exceptions: where the wording [takes the place of a marker](#markers) and the norm's own page is not fetched again; and where the norm's own raw copy is not a first publication, such as a [secondary publisher's](#a-text-from-a-secondary-publisher) page, so that its entry gives neither `first_published` nor `related`. In both, the wording's own `gazette`, `url` and `raw_sha256` name the publication. The mirror holds it until the next change that the norm's record lists for the provision.

A correction of errors often prints no whole provision, and only says which words to replace, as Spain's gazette does with «donde dice …; debe decir …». In a manual import, the provision's next version, after the marker from the first day, can then be a corrected wording: the text as the gazette first published it, with the replacements that the correction prints and no other change, from the day the correction was published. Each passage to replace has to be found exactly once in the place the correction names. Where the correction's words do not settle the text without a judgment, the provision keeps its marker.

A corrected wording gives `first_published: true` too, because its text comes from the first publication and not from a consolidated text. **It does not mean that the gazette printed the wording so: the gazette printed no such text in one piece.** A reader names it as put together from the first publication and its correction, and never as the wording first published. It tells one by its front matter: `act`, `url`, `raw_sha256` and `fetched_at` are those of the norm's first publication, while `gazette` links the correction, another norm's publication. Every other first-published wording links in `gazette` the publication that its `url` and its raw copy are of. The norm's entry lists the correction in `related`, with its raw copy, so both publications are on record. The mirror holds a corrected wording until the next change that the norm's record lists for the provision.

The correction of the decree-law above says of article 7: «donde dice: "designe la del Gobierno..."; debe decir: "designe la de Gobierno..."». So `boe-a-1977-7445/articulo-7` has a marker from 1977-03-24, a corrected wording from 1977-04-20, the day the correction was published, and a marker from the repeal, 1985-06-21.

A later norm can print only the part of a provision that it adds or replaces, such as a letter or a paragraph. In a manual import, the provision's next version can then be a **wording put together**, from the day of that change, in the place of the marker: the wording before it, with that part added or replaced and no other change, not even of a number or of a sign. This holds only when all of these do:

- The later norm prints the added or replaced part whole.
- It names the place, and the place is found exactly once in the wording before it.
- The mirror holds the wording before it up to the day of the change, with no marker between. That wording can itself be one put together.

Where joining the two needs a judgment, the provision has a marker.

A wording put together gives the `act`, `url`, `raw_sha256` and `fetched_at` of the wording that it starts from, whose `publisher` and `tier` it keeps, and gives `first_published` only where that wording does. Its `gazette` links the publication of the change, and is empty where a secondary publisher's text can have none. **No publication prints such a wording in one piece**, and its front matter does not always show it. The norm's cut entry does: an item `changed`, of its provision and its version, whose remark says so and names each publication that the wording comes from, with the address and the SHA-256 of the file that was read. So the norm's entry does not have to list the change in `related`. A reader names such a wording as put together from those publications.

In Zedland, an act of 1979 adds a sentence to section 2 of the Lighthouses Act, and prints that sentence only. So `lighthouses-act/2` has, after the corrected wording above, a wording put together from 1979-06-01.

The norm's cut entry lists what each marker stands for: `corrected` or `changed-from-start` for a provision marked from its first day, which has no wording from that day, and `changed` for a marker that ends a wording, with the reference that gave its day and the record that gave its reach. Where a correction was read for its wording, the remark of the `corrected` item says until when the marker stands and which words replaced which, or why the correction's words do not settle the text. A norm whose record gives no first day has no wording held. [The importer's README](../tools/importer/README.md#spain-a-norm-as-the-gazette-first-published-it) gives the rule for each kind of reference in Spain's gazette.

Some publishers hold a norm only as a text brought up to date to a day, which gives one wording of each provision and notes on what changed it. A manual import can cut a norm from such a text where the first publication cannot be had. It reads the changing norms too: a wording has the first day of the provision's last change as its version, or the provision's own first day where nothing changed it. For the days before that, a provision that was changed has a marker from its own first day, until the first wording the mirror holds, and the cut entry lists the wording that the marker stands for as `changed-from-start`. Where the text shows that a provision was changed, but no norm or day of the change is found, the wording is held from the day of the first official print that gives it as in force, and the remark in the cut entry says that the day of the change is not known. The `gazette` of such a marker links the publication of the norm that made the provision, or that publisher's record of that norm where no address of its publication is known. No such wording gives `first_published`.

## A text from a secondary publisher

The main repository's registry gives each publisher of a jurisdiction a tier: `official`, for the publisher of its law, or `secondary`, for one that holds copies of official texts. A text comes from the official publisher wherever its own file can be had, live or in a web archive's capture. A secondary publisher's copy is only for a text that cannot be had that way, and the pull request that adds it says where the official file was looked for. Where that copy has the same SHA-256 as a capture of the official file, the text is taken from the official address instead, as an official text.

From a secondary publisher, the mirror takes the official wording, as that publisher holds it, and nothing that it adds: not its summaries, labels or notes, nor the status it gives a norm, which never sets a snapshot's `status`. The jurisdiction's source guide in the main repository, its `SOURCES.md`, says what may be taken from each of its secondary publishers: [Cuba's](https://github.com/lefttocodify/open-world-laws/blob/main/OWL/World/CU/SOURCES.md) allows Legalis's copy of the PDF file of a Gazette issue, and the text of seven laws, each on one archived page of the National Assembly's site: the Código Civil, Ley 59 of 1987; the Ley de Asociaciones, Ley 54 of 1985; the Código Penal of 1979, Ley 21; the Ley del Registro del Estado Civil, Ley 51 of 1985; the Ley Electoral of 1982, Ley 37; Ley 55 of 1986, which changes it; and the Ley de Organización del Sistema Judicial, Ley 4 of 1977. It also allows the page files of Decreto 358 of 1944, and of two decretos that change it, in the library of the University of Florida. And it allows one scan in FAOLEX, the legal database of the Food and Agriculture Organization of the United Nations, for Decreto-Ley 67 of 1983 only.

The front matter of every such text says:

- `tier: secondary` and `authentic: false`;
- in `publisher`, the secondary publisher's name in the registry, and in `url`, the address of its copy, on one of its domains;
- in `gazette`, the official publisher's own address for the publication, so that a reader can go from the copy to the original. Where no address of the publication is known, it is the address of the official publisher's record of the norm or, where it has no such record, of its own index that names the norm, the issue and the page. Where it has none of these, the field is empty, and the import's description says where the issue is named and where the address was looked for. The source guide says what that record or index leaves out.

`verification` is `manual` while such a text is imported by hand, as every one is today, because no adapter reads a secondary publisher's pages.

A snapshot never changes, so a version taken from a secondary publisher stays `secondary`.

## Raw copies

`raw_sha256` names the bytes of a page as fetched. They are kept in the evidence store, not in this repository, under their hash, such as `https://evidence.lefttocodify.com/sha256/<raw_sha256>`. The store's address is part of each reader's configuration, and no check in this repository depends on it.

Where a publisher serves a text only as separate page files, as a library does with a scan, a person can import it by hand from them. The raw copy of a provision is then the file of the page where the provision begins, and `url` is that file's address. The norm entry gives the file of the page where the norm's first held provision begins. A provision can run on to the next page, whose file its front matter does not name, so the jurisdiction's source guide in the main repository lists every page file that was read, in order, with its address and SHA-256, and says which provisions run on.

### A raw copy from a web archive

A person who imports a text by hand can take the raw copy from a capture that a public web archive made of the publisher's page. The archive is then what fetched the page from the publisher, and `fetched_at` is when it did. This holds only when all of these do:

- `verification` is `manual`. The import fetches a page from its publisher only.
- The capture is of the publisher's own address, on a domain that the main repository's registry approves for the jurisdiction, and that address is the snapshot's `url`.
- The archive is one that [`tools/import.toml`](../tools/import.toml) lists for manual imports: the Wayback Machine, which the import asks for its captures too, or Common Crawl.
- The raw copy is the file that the publisher served: the capture's original bytes, not the page in which the archive shows them, with any content coding that the archive recorded, such as gzip, undone. `raw_sha256` is the SHA-256 of that file, in both archives. The Wayback Machine's `id_` link to a capture answers with its original bytes and gives their coding in its `Content-Encoding` header, so a capture made in gzip comes in gzip. In Common Crawl, the file is the payload of the capture's record: the crawler undoes the coding before it writes the record, and the HTTP headers that the record holds give the coding as `X-Crawler-Content-Encoding`.
- `capture_url` links that capture in the form that the same file gives for the archive, with the capture's time as 14 digits before the page's own link. A capture in Common Crawl is linked by the query of its crawl's index, `https://index.commoncrawl.org/<crawl>-index?output=json&from=<time>&to=<time>&url=<page>`, which answers with that one record: the file that holds it, where in that file, and the SHA-1 of its payload. In the query the page's link is percent-encoded, except for ASCII letters and digits and the characters `-`, `.`, `_`, `~`, `:` and `/`.
- `fetched_at` is the time of the very capture whose bytes were taken, the one in `capture_url`, not of an earlier or a later capture, even where that one holds the same bytes.

The norm entry of the raw copy gives the same `fetched_at`. No file says on which day the person took the bytes from the archive: the pull request that adds the text does, with the SHA-256 of the file.

## Takedowns

When the project stops holding a text, after a request from its publisher or another rights holder, as [SECURITY.md](../SECURITY.md) describes, a maintainer takes it down in a pull request, with one commit that does three things:

- it cuts the text out of the snapshot file and keeps the front matter byte for byte, so that the file ends with the line that closes the front matter. The file stays where it is, with its link, its version and the hash of the text it held;
- it adds the file to the end of `takedowns.json`, at the top of the repository, with the day and the reason;
- it sets to `null` the `text` of each note in the [note entries](#texts-note-entry1-a-line-of-manifestfoldernotesxxjsonl) of the file's provision, in every version and language, and keeps every other field, since a note is still the publisher's words.

The append-only check allows exactly that, and nothing else: a text cut out without the record, a record without the text cut out in the same commit, front matter changed along the way, a note entry changed in another way or for another provision, a file removed, and a takedown changed or removed from the list all fail. The snapshot check accepts a file without text only when the list names it, and the manifest gives the day in the snapshot entry's `taken_down`. The manifest's checks refuse a note with text in an entry of a provision taken down, and a note without text in any other, and the import writes a later entry of such a provision with no text in its notes. A reader that finds `taken_down` set treats the snapshot as link-only: the official link, the version and the hash stay, and the mirror no longer holds the text. A reader treats a note with no text as link-only too: its class and its days stay, and the mirror no longer holds its words.

### `texts-takedowns/1`: `takedowns.json`

| Field | Meaning |
| --- | --- |
| `schema` | `"texts-takedowns/1"`. |
| `takedowns` | Every takedown, oldest first. Empty when there has been none. Each has `path`, the snapshot file; `date`, the day its text was taken down; and `reason`, why, in words that can be public. |

### Git history still holds the text

A takedown removes the text from the mirror's current files, not from its history. Every earlier commit still holds the file with its text, and anyone can read it there: on GitHub, by the commit's hash, and in every clone and fork. The raw copy in the evidence store, and any web-archive capture of the page, hold it too.

When that matters, as when a text must not stay public at all, the maintainers go further, with the repository's owner:

1. They rewrite the history of `main` without the text, for example with `git filter-repo`, and force-push it. Every commit from the first that held the text gets a new hash. This is the one change the append-only check cannot judge, and the owner makes it outside the usual pull request.
2. They move the main repository's pin, in `texts-pin.toml`, to the rewritten history, because the commit it names is no longer on `main`. An old pin stops resolving.
3. They ask GitHub Support to remove the old commits from its cached views and from the references of pull requests, which a force-push leaves in place.
4. They delete the raw copy from the evidence store, and ask the web archive to remove its capture, if those must go too.

Clones and forks made before the rewrite keep what they hold. The project can ask their owners to delete the text, and cannot make them.

## Licences

`tools/licences.toml` lists the licences accepted for law text, each with an id, a name, the address of its terms and a class. `open`: the mirror holds the full text. `restricted`: the mirror would hold only the link and the hashes; no restricted source is imported yet, and a snapshot under a restricted licence fails the checks. Every snapshot and every norm entry names one of these ids, and the manifest copies the list. `NOTICE` gives each publisher's terms in words.

## Examples

The examples are made up. They describe Zedland, `ZZ`, a jurisdiction the project reserves for invented law: one section of its wage act in English, as front matter and as a manifest entry; the norm entry of its Lighthouses Act, which the mirror holds as its gazette first published it; a capture of the French page of the act, made after its import; a cut entry of its Archives Act; a note entry of the later version of the wage act's section 3; the manifest files that list them; and the takedown list. No file of the example gives `requested_by` or `requested_by_id`: an invented request would name a real account, which a reader could credit with a request it never made.

The `ZZ` and `ZZ--harbour` folders of this repository hold the whole invented example, and the checks run on it like on any other text. Between them, their files show each case this contract describes: a version in two languages, a later version, an informative consolidated text, a repealed provision, a manual import, a child jurisdiction, in Zedland's Archives Act a wording that comes back after an amendment is undone (`archives-act/2`) and a section a court annulled (`archives-act/3`), a section whose effect is exhausted (`archives-act/5`), a capture that failed at import and was made the next day (the French text of `wage-act/3`), a text taken down (`archives-act/4`), a [marker](#markers) where the mirror holds no wording (`archives-act/6`), and in the Lighthouses Act a norm held as its gazette [first published](#first-published-wordings) it: a section held until the first change its record lists (`lighthouses-act/1`), a section a correction of errors corrected, which has a marker from the first day and, from the day the correction was published, a wording put together from the two publications, and, from the day a later act added a sentence to it, another (`lighthouses-act/2`), and a section held until the act that repealed it by name (`lighthouses-act/3`). The example's cut entry, which `manifest/ZZ/cuts/34.jsonl` holds too, records what the Archives Act's cut left out: the wording that the marker of `archives-act/6` stands for, and section 7, which the cut left out whole. The example's note entry, which `manifest/ZZ/notes/9e.jsonl` holds too, keeps two notes beside the wording of `wage-act/3` from 2027-01-01: one whose class dates the version, and one that names the act that amended the section and went on to quote its earlier wording, which the note entry leaves out.

## Changes

Contract 1 is the mirror's contract as a whole; each part has its own version.

- `texts-snapshot/2` and `texts-snapshot-entry/2`: `status` may be `annulled`, for a provision a court has struck down. Front matter written under version 1 is valid under version 2.
- `texts-snapshot-entry/2` also gives `taken_down`: the day a file's text was taken down, or `null`.
- `texts-snapshot/2` and `texts-snapshot-entry/2` also accept `spent` in `status`, for a provision whose effect is exhausted, so that a provision's status has the same scale as its norm's.
- `texts-manifest-jurisdiction/2`: the snapshot files it lists hold `texts-snapshot-entry/2` lines, and `capture_files` lists the files of capture entries.
- `texts-capture-entry/1`: new. A capture made after an import is an entry added beside the snapshot files, not a change to them.
- `texts-snapshot/2` now says, and the checks apply, that the time in `capture_url` is not before `fetched_at`, as a capture entry's `captured_at` is not. It changes no part: every file the mirror held complied.
- `texts-snapshot/2` now says that `status` is the provision's on the day the text was retrieved, not the version's own, so that a version whose text is only a mark can say `in-force`. It changes no part: the import has always written `status` so.
- `texts-takedowns/1`: new. The list of takedowns, which the append-only check reads.
- [Provision ids from Spain's gazette](#provision-ids-from-spains-gazette): new, with its test vectors. It changes no part: it says how the import forms ids that the parts already hold.
- `texts-norm-entry/1` now says that a norm entry can stand without snapshot files, for a norm recorded without its texts, and how a reader tells which texts the mirror holds. It changes no part: no norm entry promised texts, and the snapshot entries already say which texts the mirror holds and from which raw copy.
- `texts-snapshot/3` and `texts-snapshot-entry/3`: `status` may be `not-held`, for a [marker](#markers): a snapshot with no title and no text, which says that the mirror holds no wording of the provision from its day. Front matter written under version 2 is valid under version 3, and no file changes.
- `texts-manifest-jurisdiction/3`: the snapshot files it lists hold `texts-snapshot-entry/3` lines.
- `texts-cut-entry/1`: new. What a cut of a norm's raw copy left out, and why, is an entry added beside the norm entries.
- `texts-manifest-jurisdiction/4`: `cut_files` lists the files of cut entries.
- `texts-snapshot/4` and `texts-snapshot-entry/4`: a snapshot of a [first-published wording](#first-published-wordings) gives `first_published: true`, after every other field, and the checks hold it to the norm entries of its raw copy. Front matter written under version 3 is valid under version 4, and no file changes.
- `texts-norm-entry/2`: the norm entry of a first publication gives `first_published`, and `related`, the records of other norms that its cut read. An entry written under version 1 is valid under version 2.
- `texts-cut-entry/2`: `reason` may also be `corrected`, `changed-from-start` or `changed`, for a first-published wording. An entry written under version 1 is valid under version 2.
- `texts-manifest-jurisdiction/5`: the files it lists hold `texts-snapshot-entry/4`, `texts-norm-entry/2` and `texts-cut-entry/2` lines.
- `texts-note-entry/1`: new. The publisher's notes beside each wording, with the days their class and their words give, are an entry added beside the snapshot files. A takedown sets to `null` the text of the notes of the provision it takes down.
- `texts-snapshot/5` and `texts-snapshot-entry/5`: a snapshot that names the account that asked for it gives `requested_by_id`, the account's numeric id, after every other field, so that a reader names the account by a number that no other account can take. The import takes it from the event that carried the request. Front matter written under version 4 without a requester is valid under version 5, and no file changes: no snapshot named one.
- `texts-manifest-jurisdiction/6`: `note_files` lists the files of note entries, and the snapshot files it lists hold `texts-snapshot-entry/5` lines.
- [Provision ids from Cuba's gazette](#provision-ids-from-cubas-gazette): new, with its test vectors. It changes no part: the mirror held no text of Cuba's.
- `texts-snapshot/5` and `texts-norm-entry/2` now say when a manual import can take its raw copy [from a web archive](#a-raw-copy-from-a-web-archive), and that `fetched_at` is then the time of the capture. It changes no part: every field holds what it held, under the same checks.
- `texts-norm-entry/2` and `texts-cut-entry/2` now say that a person adds them for a manual import that keeps a raw copy. It changes no part: no manual import the mirror held had kept one.
- `texts-snapshot/5` and `texts-norm-entry/2` now say that, in a manual import, the next version of a [first-published wording](#first-published-wordings) can be the whole new wording that a later norm prints, in the place of a marker. It changes no part: a reader takes each such wording until the provision's next version, as before.
- `texts-snapshot/5` now says that a manual import can take its raw copy from a capture in Common Crawl too, on the same conditions as [from the Wayback Machine](#a-raw-copy-from-a-web-archive), and which form its `capture_url` then has. The checks take the new form in a manual import only. It changes no part: `capture_url` is the link to the capture, with its time before the page's own link, as before.
- `texts-snapshot/5` and `texts-norm-entry/2` now say that a text comes from a [secondary publisher](#a-text-from-a-secondary-publisher) only where the official publisher's file cannot be had, and how its front matter marks it. It changes no part: `tier` took `secondary` before, and every text the mirror holds is `official`.
- `texts-snapshot/5` and `texts-norm-entry/2` now say that a raw copy [taken from a web archive](#a-raw-copy-from-a-web-archive) is the file that the publisher served, with any content coding that the archive recorded undone, and that `raw_sha256` is that file's SHA-256, in both archives. It changes no part: no raw copy that the mirror records came in a content coding.
- `texts-snapshot/5`, `texts-norm-entry/2` and `texts-cut-entry/2` now say that, in a manual import, the version after a corrected provision's marker can be a [corrected wording](#first-published-wordings), put together from the first publication and its correction of errors, and how a reader tells it from a wording that the gazette printed. It changes no part: every field holds what it held, under the same checks. A reader that shows `first_published` in words of its own has to read `gazette` beside `url` to name such a wording rightly.
- [Provision ids from Cuba's gazette](#provision-ids-from-cubas-gazette) now reads an article's label where a full stop stands between the word and its number. It changes no part and no id: the rule read no such label before, so the mirror held no provision with one.
- [Provision ids from Cuba's gazette](#provision-ids-from-cubas-gazette) now says which issue is the first publication of a law that a referendum has to ratify: the one that publishes it as ratified. It changes no part and no id: the mirror held no norm whose text the Gazette had printed for the vote under a number of its own.
- [Provision ids from Cuba's gazette](#provision-ids-from-cubas-gazette) now says which number is a norm's identifier where the one above it names another issue by a slip of the press: the one in the issue's own table of contents. It changes no part and no id: the number above each norm the mirror held names the issue it is in.
- [Provision ids from Cuba's gazette](#provision-ids-from-cubas-gazette) now gives an identifier to the norms first published [without a registration number](#norms-without-a-registration-number), with its test vectors, and `texts-snapshot/5`, `texts-norm-entry/2` and `texts-cut-entry/2` say that `act` and `norm` hold it. It changes no part and no id: the mirror held no such norm.
- [Markers](#markers) now says that, in a manual import, a wording can take the place of a marker of the same provision, version and language. It changes no part: a snapshot entry that gave `not-held` can give a wording at a later commit, and no entry that gave a wording changes for it. The norm's entry then need not list the publication in `related`. A reader that compares two commits of the mirror has to allow that change.
- `texts-snapshot/5` and `texts-norm-entry/2` now say that, in a manual import, a wording that a later norm prints whole can give `first_published` where the norm's own raw copy is not a first publication and its entry gives neither that field nor `related`, and that `gazette` can link the official publisher's record of a norm where no address of its publication is known. It changes no part: the mirror held no text from a secondary publisher.
- `texts-snapshot/5` now says that, where the official publisher has no record of a norm either, `gazette` can link its own index that names the norm, the issue and the page. It changes no part: every address the field held is still one it can hold.
- `texts-snapshot/5` and `texts-cut-entry/2` now say how a manual import holds a norm from a [text brought up to date](#first-published-wordings): a provision that was changed has a marker from its own first day, which its cut entry lists as `changed-from-start`. It changes no part: a marker from a provision's first day, that code and every address were allowed before.
- `texts-snapshot/5` now says that `gazette` is empty in a text from a [secondary publisher](#a-text-from-a-secondary-publisher) where the official publisher has no address of the publication, no record of the norm and no index that names it. It changes no part: the field was required only where `tier` is `official`.
- [Provision ids from Cuba's gazette](#provision-ids-from-cubas-gazette) now names a provision that a later norm adds where another provision was given the level of its label first: it adds the year, as in `articulo-8-de-1992`. It has test vectors for that. It changes no part and no id: such a provision got no id before, and the mirror's cut entries for Cuba leave out none for that reason.
- [Norms without a registration number](#norms-without-a-registration-number) now says which evidence of the issue is enough for a numbered decreto whose first publication was not found: an official text or a Gazette record, as for a ley or a decreto-ley, or two independent printed sources that agree. It changes no part and no id: such a decreto had none.
- `texts-snapshot/5` and `texts-cut-entry/2` now say from which day a manual import holds a wording of a [text brought up to date](#first-published-wordings) that was changed on a day that is not known: from the first official print that gives it as in force. It changes no part: the mirror held no such wording, and a reader finds the reason in the remark of the marker before it.
- [Norms without a registration number](#norms-without-a-registration-number) now says how an issue is named whose masthead gives no ordinary, extraordinary or special edition and an annual number that counts every edition: `NA` and that number. It has a test vector for that. It changes no part and no id: a norm of such an issue had none.
- [Provision ids from Cuba's gazette](#provision-ids-from-cubas-gazette) now names the dispositions after a heading that joins two kinds, such as `Disposiciones Transitorias y Finales`: their level gives both kinds. It has a test vector for that, and the vector that refused such a heading now has one that joins three kinds, which is still refused. It changes no part and no id: such a disposition got no id before.
- [Raw copies](#raw-copies) now says what the raw copy of a provision is where the publisher serves a text only as separate page files: the file of the page where the provision begins. It changes no part: `raw_sha256` still names one file as fetched, and every raw copy that the mirror held was a whole file.
- `texts-snapshot/5` and `texts-cut-entry/2` now say how a manual import holds a [wording put together](#first-published-wordings) from the wording before it and the part that a later norm prints, and that an item `changed` of the cut entry says so. It changes no part: the mirror held a marker in such a place, and holds it still, and a corrected wording was already put together from two publications.
- `texts-snapshot/5` now says that a norm with a [first-published wording](#first-published-wordings) has a norm entry, and that its cut entries list each of its markers. The checks hold a pull request to it. It changes no part: every such norm that the mirror held had both.
- [Provision ids from Cuba's gazette](#provision-ids-from-cubas-gazette) now reads an article's label where the word is in the plural before one number, as in `Artículos 205.`. It changes no part and no id: the rule read no such label before, so the mirror held no provision with one.
