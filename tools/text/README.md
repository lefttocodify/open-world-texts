# Text normalisation and extraction

Two small libraries that every text in the mirror passes through, and the specification they follow. Extraction turns the markup of a fetched page into text. Normalisation turns that text into the bytes a snapshot file stores, whose SHA-256 is the text's hash, and into the form a quote is matched in.

- [`normalise.py`](normalise.py) is normalisation version 1, which a snapshot names in its front matter as `norm: 1`.
- [`extract.py`](extract.py) is extraction version 1, which a snapshot names as `extract: 1`.
- [`tests/vectors/`](tests/vectors/) holds the test vectors: inputs and the exact outputs each version must give for them.

Both use the Python standard library only, read nothing but their arguments, and write nothing. The same input always gives the same output. Nothing in a page is run or evaluated: the readers build a tree of elements and the rules below walk it.

This file is the specification. It is meant to be exact enough for a second implementation, in any language, to give the same output for every input. A difference between the code and this file is a bug, and the test vectors show which of the two is meant.

## Versions

A change that gives a different output for any input is a new version. New snapshots name the new version in `norm` or `extract`; files already in the mirror keep the version they were written under, and their bytes. The checks learn a new version's stored form in the same pull request that adds it.

## Normalisation, version 1

The input is a string of Unicode code points. Unicode means version 15.0.0 throughout: the tables of Python 3.12. The library refuses to run with other tables, because the composition tables of normal form C grow between Unicode versions.

### The stored form

These steps, in this order, give a text's stored form:

1. Remove every U+FEFF at the start of the text. A U+FEFF anywhere else stays.
2. Replace each pair U+000D U+000A by U+000A, then each remaining U+000D by U+000A.
3. Apply Unicode normalisation form C (NFC, Unicode Standard Annex 15).
4. Split the text at U+000A into lines, remove every U+0020 and U+0009 at the end of each line, and join the lines again with U+000A.
5. Remove every U+000A at the end of the text, then add one.

The text has no stored form, and normalisation fails, when:

- the result holds nothing but code points with the Unicode property White_Space (listed below) and U+001C to U+001F: the text is empty; or
- the input holds a surrogate code point, U+D800 to U+DFFF, which UTF-8 cannot encode.

The stored bytes are the stored form in UTF-8. The text's hash, `text_sha256` in the manifest and `sha256` in a snapshot's front matter, is the SHA-256 of the stored bytes, written as 64 lowercase hexadecimal digits.

Nothing else changes. Case, punctuation, digits, diacritics and every other character stay as they are: compatibility characters such as U+FB01 (ﬁ) or U+00B2 (²) are not folded, U+00A0 NO-BREAK SPACE and U+3000 IDEOGRAPHIC SPACE stay, even at the end of a line, and so do tabs inside a line, U+000B, U+000C, U+0085, U+2028, U+2029 and U+200B.

The stored form is exactly what the mirror's check in [`tools/mirror/front_matter.py`](../mirror/front_matter.py) accepts: the check passes a text if and only if normalising it changes nothing. A text with empty lines at its start keeps them; extraction never gives one.

### The matching form

A quote is found in a text, a snapshot in a fetched page, by comparing both in the matching form:

1. Remove every U+FEFF at the start, and apply steps 2 and 3 above.
2. Replace every run of one or more code points with the Unicode property White_Space by one U+0020, then remove a U+0020 at the start and at the end.

The 25 White_Space code points are U+0009 to U+000D, U+0020, U+0085, U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F and U+3000. A text with a surrogate code point has no matching form. A quote occurs in a text when the quote's matching form is not empty and is a substring of the text's matching form, compared code point by code point; it may start or end inside a word. Nothing else is folded here either: the comparison is exact.

The matching form of a text and of its stored form are the same, so a quote may be checked against the stored text without the page it came from.

## Extraction, version 1

Extraction reads a page into a tree of elements and turns a tree, or one element of it such as the part that holds one provision, into text. A publisher's adapter chooses the element and may leave parts of it out, such as notes the publisher adds; the adapter's own documentation says what it removes. Everything in this section is what happens after that choice.

### The tree

An element has a tag, attributes (a map from name to value) and content: a list, in document order, of text and elements. Adjacent pieces of text are always joined into one. An element's *name*, by which the rules below know it, is its tag after the last colon, with the ASCII letters A to Z made lowercase; other letters are left as they are.

### Reading XML

An XML document is read as XML 1.0 by a non-validating processor:

- The content of each element is its character data and its child elements, in document order. CDATA sections are character data. Comments and processing instructions are left out.
- A document type declaration is refused, and so the document is: no entity is ever declared, read from outside or expanded. The five predefined entities and character references are replaced as XML defines.
- The document's encoding is read from its byte-order mark or its XML declaration, as XML defines. A document that is not well-formed is refused.

The tree is the document element.

### Reading HTML

An HTML page is read from text that has already been decoded: how a page's bytes become text is the adapter's business. The page is split into tokens, and the tokens build a tree. This is a small reader of its own, not the HTML Standard's parser: it gives the same tree as a browser for well-formed pages, and a defined one for the rest.

White space here means the five ASCII code points U+0009, U+000A, U+000C, U+000D and U+0020. Lowercase means the ASCII letters A to Z made lowercase.

**Tokens.** Reading starts at the beginning of the text and repeats until the end:

1. Text up to the next `<`, or to the end, is a text token, with character references replaced (see below).
2. At `<!--`, a comment runs to the first `-->` that starts two or more code points after the `<`, or to the end of the text. It is left out.
3. At `</` with nothing after it, the two code points are a text token, and reading ends.
4. At `<!`, at `<?`, or at `</` followed by anything but an ASCII letter, the declaration runs to the next `>` after those two code points, or to the end of the text. It is left out.
5. At `<` followed by an ASCII letter, or at `</` followed by one, a tag starts: a start tag, or an end tag with `</`. Its name is the letter and every code point after it up to white space, `/` or `>`, made lowercase. Then, repeatedly:
   - Skip white space and `/`. At the end of the text, the tag is dropped and reading ends. At `>`, the tag ends after it.
   - Otherwise an attribute starts. Its name is the code point there and every code point after it up to white space, `/`, `>` or `=`, made lowercase. Skip white space. If `=` follows, skip it and white space after it; then the value is either quoted, from a `"` or `'` to the next same quote (if there is none, the tag is dropped and reading ends), or unquoted, up to white space or `>`. Without `=`, the value is empty. Character references in the value are replaced. When a tag repeats an attribute's name, the first value counts.
6. At any other `<`, the `<` is a text token.

End tags keep no attributes. After a start tag:

- named `plaintext`, the rest of the text is one text token, read as it is, and reading ends;
- named `iframe`, `noembed`, `noframes`, `noscript`, `script`, `style` or `xmp`, the text up to the next `</` that is followed by the tag's name in any case of ASCII letters and then white space, `/` or `>`, or up to the end of the text, is one text token read as it is;
- named `textarea` or `title`, the same, but with character references replaced.

**Character references** are replaced as Python 3.12's `html.unescape` replaces them, which follows the HTML Standard's rules for references in text, with one difference:

- A reference is `&` followed by `#` and decimal digits, `#x` or `#X` and hexadecimal digits, or a name of 1 to 32 code points other than white space and `<`, `&`, `#`, `;`; each may end in `;`.
- A named reference is replaced by the characters the HTML Standard's table of named character references gives it. A name that is not in the table is replaced by its longest beginning that is a name in the table without a final `;` (the legacy names, such as `amp` or `copy`), followed by the rest; if none is, the reference stays as it is.
- A numeric reference to U+0000 is replaced by U+FFFD; to U+000D, by U+000D; to U+0080 to U+009F, by the character the HTML Standard gives for each (for example U+20AC for U+0080); to a surrogate or beyond U+10FFFF, by U+FFFD.
- The difference: a numeric reference to U+0001 to U+0008, U+000B, U+000E to U+001F, U+007F, U+FDD0 to U+FDEF, or a code point ending in FFFE or FFFF, is removed, where the HTML Standard keeps the code point.

**The tree.** The tree starts as one nameless root element, which is the only open element. The open elements form a stack, the most recently opened on top. Tokens, in order:

- A text token is added to the content of the element on top.
- A start tag first closes elements, then adds a new element to the content of the element on top, and opens it unless its name is one of `area`, `base`, `br`, `col`, `embed`, `hr`, `img`, `input`, `link`, `meta`, `source`, `track`, `wbr`. A `/` at the end of a start tag changes nothing.
- *Closing* means: look at the open elements from the top down, not counting the root. If one has a name in the wanted set, close it and every element above it. If one has a name in the stop set first, or none matches, close nothing.
  - A start tag named `address`, `article`, `aside`, `blockquote`, `center`, `dd`, `details`, `dialog`, `dir`, `div`, `dl`, `dt`, `fieldset`, `figcaption`, `figure`, `footer`, `form`, `h1` to `h6`, `header`, `hgroup`, `hr`, `li`, `listing`, `main`, `menu`, `nav`, `ol`, `p`, `plaintext`, `pre`, `search`, `section`, `summary`, `table`, `ul` or `xmp` closes with wanted `p` and stops `applet`, `caption`, `html`, `marquee`, `object`, `table`, `td`, `template`, `th` (the scope set).
  - Then `li` closes `li`, stopping at the scope set, `menu`, `ol` and `ul`. `dd` and `dt` close `dd` or `dt`, stopping at the scope set and `dl`. `tr` closes `tr`, stopping at `table`, `tbody`, `tfoot`, `thead`. `td` and `th` close `td` or `th`, stopping at `table` and `tr`. `tbody`, `tfoot` and `thead` close any of the three, stopping at `table`.
- An end tag named `br` is a start tag named `br`. Any other end tag closes the topmost open element with its name, and every element above it; if no open element has its name, it is ignored.

At the end of the text every element is closed. The tree is the root.

### From a tree to text

Three sets of names decide how an element is read:

- **Block**: `address`, `article`, `aside`, `blockquote`, `body`, `caption`, `center`, `dd`, `details`, `dialog`, `dir`, `div`, `dl`, `dt`, `fieldset`, `figcaption`, `figure`, `footer`, `form`, `h1` to `h6`, `header`, `hgroup`, `hr`, `html`, `legend`, `li`, `main`, `menu`, `nav`, `ol`, `p`, `pre`, `search`, `section`, `summary`, `table`, `tbody`, `td`, `tfoot`, `th`, `thead`, `tr`, `ul`.
- **Skipped**, whose content is never text: `head`, `noscript`, `script`, `style`, `template`.
- **Lost**, which hold something text cannot carry: `applet`, `audio`, `canvas`, `embed`, `frame`, `iframe`, `img`, `math`, `object`, `svg`, `video`.

The element given is walked in document order, with a current paragraph that starts empty. A paragraph is a list of pieces of text and line breaks.

- Text is added to the current paragraph.
- A skipped element is passed over with its content.
- A lost element is passed over with its content, and its name is added to the losses.
- `br` adds a line break to the current paragraph.
- `table` ends the current paragraph, then gives its own paragraphs (below).
- A block element ends the current paragraph, its content is walked, and the paragraph is ended again.
- Any other element, including the root of an HTML page, has its content walked in place.

When the walk is over, the current paragraph is ended. *Ending a paragraph* turns it into a string, keeps that string as the next paragraph if it is not empty, and starts a new, empty current paragraph. A paragraph becomes a string like this: split it into lines at its line breaks; in each line, replace every run of white space (the five ASCII code points) by one U+0020 and remove U+0020 at both ends; drop the lines that are empty; join the rest with U+000A. A paragraph ended while the walk is inside a `pre` element, at any depth, the end of the `pre` element itself included, is kept as it is instead: its pieces are joined, with U+000A for each line break; U+000D U+000A and then U+000D become U+000A; and lines with nothing but white space are removed from its start and its end only.

**A table** gives, in this order:

- one paragraph for each of its captions with any text, in document order;
- one paragraph that holds its rows, one line each, in document order, unless no row has any text.

The table's captions are the `caption` elements inside it, not looking inside `table`, `td`, `th` or `tr` elements. Its rows are the `tr` elements inside it, not looking inside `caption`, `table`, `td` or `th` elements. A row's cells are the `td` and `th` elements inside the row, not looking inside `caption`, `table` or `tr` elements. Every cell gives its text on one line, and the row's line is its cells' texts joined by U+0009; a row whose cells all have empty text gives no line. A cell or caption's text on one line is its content with every block element and every `br` inside it counted as a space at its start and its end, every run of white space made one U+0020, and U+0020 removed at both ends; skipped elements inside it are passed over, and lost elements are passed over and added to the losses. Column and row spans are ignored: each cell appears once.

Text in a table that is in none of its captions and none of its rows' cells is left out. Each such piece that is not all white space adds `table` to the losses, each lost element there adds its name, and skipped elements there are passed over.

**The result** is the paragraphs joined by two U+000A, so that one empty line separates them, and the losses, in the order the walk met them; within a table, those in its captions come first, then those in its rows, then the rest. Losses are what the page held that is not in the text: a caller that needs the whole provision refuses a text with any loss. The result is not yet normalised; the stored text is the normalisation of it.

What extraction leaves to others, on purpose: list numbers and bullets that a browser draws (they are not text unless the page writes them); an image's description; style sheets; the decoding of an HTML page's bytes; and PDF files, which need a reader the standard library does not have, so a provision published only as a PDF is imported by hand for now.

## Test vectors

The files in [`tests/vectors/`](tests/vectors/) are JSON, so that every invisible code point is written as an escape. Each carries a `schema` field naming its format.

- `normalisation.json` (`text-normalisation-vectors/1`) has `stored`: cases with an `input` and either the `output` stored form and its `sha256`, or the `error` normalisation must fail with; and `matching`: cases with a `text`, a `quote`, the quote's `matching_form` and whether the quote `occurs` in the text. Each case names its `script`.
- `extraction.json` (`text-extraction-vectors/1`) has `cases`, each with a `format` (`xml`, whose `input` is the document as UTF-8, or `html`), an `input`, and either the expected `text` and `losses` or the `error` reading must fail with.

The unit tests run every vector, and a second implementation should run them too.
