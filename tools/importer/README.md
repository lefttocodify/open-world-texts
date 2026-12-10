# The import

The import is the one way text comes into the mirror from a publisher. Given a jurisdiction and an official link, it checks the link against the jurisdiction's approved publishers, fetches the page within limits, and cuts it into provisions and versions with the adapter of the publisher's format. These are its parts so far:

- [`registry.py`](registry.py) reads a jurisdiction's approved publishers from the main repository.
- [`fetch.py`](fetch.py) fetches a page within the approved domains and the limits.
- [`capture.py`](capture.py) asks a public web archive for a capture of a page.
- [`adapter.py`](adapter.py) says what a publisher format gives the import, and [`boe.py`](boe.py) is the first one: Spain's official gazette.

They use the Python standard library only, with the mirror's tools in [`../mirror`](../mirror), and extraction and normalisation in [`../text`](../text/README.md).

## The registry

[`registry.py`](registry.py) reads a jurisdiction's entry in the registry of the main repository: the file `OWL/World/<folder>/jurisdiction.toml` of a checkout of [open-world-laws](https://github.com/lefttocodify/open-world-laws), in contract `jurisdiction/1`. The folder is the jurisdiction id written as the registry writes it: codes as they are, the hyphen of a subdivision code as a folder break, slugs in upper camel case, and a part that starts with a digit prefixed with `N`. So `ES` is `ES`, `JP-13` is `JP/N13`, `US-WA/seattle` is `US/WA/Seattle` and `INT-ohada` is `INT/Ohada`.

Each publisher in the entry has a name, a tier (`official` or `secondary`), the domains its pages are on, and a licence. An entry that is missing, is not TOML, is in another contract, names another jurisdiction, or lists a publisher without one of these is refused.

A link is on the approved list when it is `https`, on the default port, with no user name or password, and its host is exactly one of the domains of a publisher in the entry. A subdomain of an approved domain is not approved.

## Fetching

[`fetch.py`](fetch.py) fetches one page, with the limits in the `[fetch]` table of [`tools/import.toml`](../import.toml):

```toml
[fetch]
max_bytes = 33554432   # the largest page kept, 32 MiB
timeout = 120          # seconds for the whole fetch, redirects included
max_redirects = 5
```

- Every link it opens, each redirect included, must be `https` on one of the jurisdiction's approved domains. A redirect anywhere else is refused, and not followed.
- It follows at most `max_redirects` redirects (301, 302, 303, 307 and 308).
- A page larger than `max_bytes` is refused, whether or not the publisher gives its size first. Nothing is kept of it.
- A fetch that takes longer than `timeout` seconds in all is refused.
- A compressed body is refused, because it would not be the page as published.
- Any answer but 200, once redirects are followed, is refused.

## The capture

[`capture.py`](capture.py) asks the archive in the `[capture]` table of [`tools/import.toml`](../import.toml) for a capture: it opens `save_url` followed by the page's link, and takes the capture's link from the answer. It accepts only a link that starts with `capture_prefix` and has a 14-digit timestamp followed by the page's link, and gives up after `timeout` seconds. Anything else, the archive out of reach included, is a failed capture.

## A publisher format

An adapter, in [`adapter.py`](adapter.py), gives the import:

- the link of a norm's page, from the norm's identifier, and the norm a publisher's link names;
- the link of each page of the collection's list, and the identifiers on it;
- the cut of a page: the norm's facts for its norm entry, and every version of every provision with its title, its text in stored form, its status and, for a consolidated text, the link to the gazette issue behind it, together with remarks on what the adapter could not cut cleanly and a count of the parts of the page that are not provisions.

It writes nothing and reaches nothing: the import fetches, and the adapter reads what was fetched. It is written from the publisher's own documentation, and tested on real raw copies kept as fixtures with the credit the publisher asks for.

## Spain: the Boletín Oficial del Estado

[`boe.py`](boe.py) reads the consolidated legislation of the Agencia Estatal Boletín Oficial del Estado, following the agency's documentation of its open data interface, *API para el acceso a la colección de Legislación Consolidada* (version of 2 September 2025). Its conditions of reuse, and the credit they ask for, are in [`NOTICE`](../../NOTICE).

### Pages and links

- A norm's page is `https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/<norm>`, in XML. The norm is the agency's identifier, such as `BOE-A-2015-11430`, and the raw copy is that page, byte for byte.
- A link to the interface's page, to the consolidated text (`/buscar/act.php?id=<norm>`) or to the gazette item (`/buscar/doc.php?id=<norm>`) names the norm.
- The collection includes laws of the autonomous communities that the agency consolidates, under their own prefixes, such as `DOGC-f-2019-90507` from the gazette of Catalonia. They are filed under `ES`, the collection they come from, in the agency's Spanish text.
- The list of the collection is `/datosabiertos/api/legislacion-consolidada?offset=<n>&limit=<n>`.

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

- Each `<version>` of a block is a version of the provision, dated by `fecha_vigencia`, the day that wording came into force. A version with no such day is dated by the day of the fetch, with a remark.
- Its gazette link is `https://www.boe.es/buscar/doc.php?id=<id_norma>`, the item of the gazette that published the wording. A wording published in a regional gazette is listed by the agency as `BOE-A-<year>-<n>`, with *n* from 90000; for a regional norm, its item is under the norm's own prefix, such as `DOGC-f-<year>-<n>`.
- When two versions of a block have the same day, the later one in the page is kept, with a remark. When a version has the same text as the one before it, as when the agency republishes a block only to change its notes, it is not a new version.
- Every version is `authentic: false`: the agency's consolidated texts are for information only, and only the texts published in the electronic edition of the Boletín Oficial del Estado are official and authentic.

### Text

- The text is extracted from the version's paragraphs, lists, tables and quoted passages, then normalised.
- The agency's notes are not the law's text and are left out: a `<blockquote>` with no class or with the class `soloTexto`, `siempreSeVe`, `docrel` or one starting `noDesde`, and a paragraph with the class `nota_pie` or `siempreSeVe`. So are its links to other norms (`<a class="refPost">`). A `<blockquote class="sangrado">` is an indented passage of the law, and stays.
- A version that holds a passage of a class the adapter does not know, or anything text cannot show, such as an image, is left out, with a remark.
- The title is the version's own heading, its first paragraph of class `articulo` or `anexo`, without the block's title in front: `Artículo 48. Suspensión con reserva de puesto de trabajo.` gives `Suspensión con reserva de puesto de trabajo`. A heading that is only the block's title, or no heading, gives no title.

### Status of a version

A version that comes into force after the day of the fetch is `not-yet-in-force`. Every other version of a provision takes the provision's status, which its latest version in force gives: `repealed` when that text is a mark such as `(Derogado)`, `(Suprimido)`, `(Sin efecto)` or `(Sin contenido)`, alone or after its heading; `annulled` when the mark is `(Anulado)`; otherwise the norm's status.

## Tests

`python -m unittest discover -s tools/importer/tests`, or `tools/ci/checks.py tests` with the rest. They need no network and no secret: a fake site stands in for the web.

- The provision ids are tested against contract 1's vectors, [`schemas/vectors/es-provision-ids.json`](../../schemas/vectors/es-provision-ids.json), which the corpus audit checks too.
- [`tests/fixtures/boe/`](tests/fixtures/boe/README.md) holds five raw copies from the gazette, compressed: the Constitution, the workers' statute (a long code with many versions), a short law, a repealed law and a regional law, with the credit the agency asks for.
