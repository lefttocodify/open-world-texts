# Text normalisation

A small library that every text in the mirror passes through, and the specification it follows. Normalisation turns the text cut out of a fetched page into the bytes a snapshot file stores, whose SHA-256 is the text's hash, and into the form a quote is matched in.

- [`normalise.py`](normalise.py) is normalisation version 1, which a snapshot names in its front matter as `norm: 1`.
- [`tests/vectors/`](tests/vectors/) holds the test vectors: inputs and the exact outputs the version must give for them.

It uses the Python standard library only, reads nothing but its arguments, and writes nothing. The same input always gives the same output.

This file is the specification. It is meant to be exact enough for a second implementation, in any language, to give the same output for every input. A difference between the code and this file is a bug, and the test vectors show which of the two is meant.

## Versions

A change that gives a different output for any input is a new version. New snapshots name the new version in `norm`; files already in the mirror keep the version they were written under, and their bytes. The checks learn a new version's stored form in the same pull request that adds it.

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

The stored form is exactly what the mirror's check in [`tools/mirror/front_matter.py`](../mirror/front_matter.py) accepts: the check passes a text if and only if normalising it changes nothing. A text with empty lines at its start keeps them.

### The matching form

A quote is found in a text, a snapshot in a fetched page, by comparing both in the matching form:

1. Remove every U+FEFF at the start, and apply steps 2 and 3 above.
2. Replace every run of one or more code points with the Unicode property White_Space by one U+0020, then remove a U+0020 at the start and at the end.

The 25 White_Space code points are U+0009 to U+000D, U+0020, U+0085, U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F and U+3000. A text with a surrogate code point has no matching form. A quote occurs in a text when the quote's matching form is not empty and is a substring of the text's matching form, compared code point by code point; it may start or end inside a word. Nothing else is folded here either: the comparison is exact.

The matching form of a text and of its stored form are the same, so a quote may be checked against the stored text without the page it came from.

## Test vectors

The file in [`tests/vectors/`](tests/vectors/) is JSON, so that every invisible code point is written as an escape. It carries a `schema` field naming its format.

- `normalisation.json` (`text-normalisation-vectors/1`) has `stored`: cases with an `input` and either the `output` stored form and its `sha256`, or the `error` normalisation must fail with; and `matching`: cases with a `text`, a `quote`, the quote's `matching_form` and whether the quote `occurs` in the text. Each case names its `script`.

The unit tests run every vector, and a second implementation should run them too.
