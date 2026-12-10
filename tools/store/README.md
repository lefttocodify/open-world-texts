# The evidence store

Every page the import fetches is kept as it arrived, byte for byte, under the SHA-256 of its bytes. That hash is the `raw_sha256` of every snapshot cut from the page, so anyone can fetch the raw copy and check that the snapshot's text came from it.

A copy lives at the key `sha256/<raw_sha256>`, and a copy is never overwritten or changed: the same bytes always have the same key, and different bytes never do.

## The interface

[`store.py`](store.py) defines `Store`, which every backend implements:

- `has(raw_sha256)` says whether the store holds the copy with that hash;
- `put(data)` keeps a copy of the bytes, unless the store holds it already, and returns its hash;
- `get(raw_sha256)` returns the copy, after checking that its bytes have that hash;
- `name` says which store it is, for messages.

Every failure is a `StoreError`: a store out of reach, a refusal, a missing copy, or bytes that do not match their hash.

## The two backends

**A local folder**, `LocalStore` in [`store.py`](store.py), for tests and dry runs. The copy with a hash is the file `sha256/<raw_sha256>` inside the folder, which is made when needed. A copy is written to a temporary file in the same folder and then moved into place, so it is there whole or not at all.

**Cloudflare R2**, `R2Store` in [`r2.py`](r2.py), the store the import workflow writes to. It speaks R2's S3 interface over HTTPS with the standard library only, at `https://<account id>.r2.cloudflarestorage.com/<bucket>/sha256/<raw_sha256>`, and signs each request with AWS Signature Version 4 for the region `auto` ([`sigv4.py`](sigv4.py)). It sends `HEAD` to see whether a copy is there, `PUT` to keep one, and `GET` to read one back. The hash of each body is signed, so R2 refuses a body that changed on the way. Every copy is stored as `application/octet-stream`, so that its public address never serves a fetched page as a web page.

R2 reads three variables from the environment, and never shows their values:

| Variable | What it holds |
| --- | --- |
| `CLOUDFLARE_ACCOUNT_ID` | The Cloudflare account that owns the bucket: 32 lowercase hexadecimal characters. |
| `R2_ACCESS_KEY_ID` | The id of an R2 API token that may read and write the bucket. |
| `R2_SECRET_ACCESS_KEY` | That token's secret. |

## Settings

The bucket and the public address are settings, not secrets. They are in the `[evidence]` table of [`tools/import.toml`](../import.toml):

```toml
[evidence]
bucket = "owl-evidence"
public_url = "https://evidence.lefttocodify.com/"
```

The public address of a copy is `public_url` followed by its key: `https://evidence.lefttocodify.com/sha256/<raw_sha256>`.

## Choosing a backend

A command that uses the store takes a store spec, which [`evidence.py`](evidence.py) opens:

- `local:<folder>` uses a local folder;
- `r2` uses the bucket in the settings, with the account and the token from the environment. If a variable is missing, it fails before any request, and says which.

Nothing needs R2 to exist: every test and every dry run uses a local folder, and `evidence.r2_configured` lets a workflow fall back to a local folder until the secrets exist.

## Tests

The signer is tested against published vectors, in [`tests/vectors/sigv4.json`](tests/vectors/sigv4.json): the AWS C Auth signing test suite, without the cases that need path normalisation (which S3 does not do) or a session token (which the store does not use), and the four worked examples of the Amazon S3 API Reference. The R2 backend is tested against a fake server, so the tests need no network and no secret.
