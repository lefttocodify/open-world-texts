# The import

The import is the one way text comes into the mirror from a publisher. Given a jurisdiction and an official link, it checks the link against the jurisdiction's approved publishers and fetches the page within limits. These are its first parts:

- [`registry.py`](registry.py) reads a jurisdiction's approved publishers from the main repository.
- [`fetch.py`](fetch.py) fetches a page within the approved domains and the limits.
- [`capture.py`](capture.py) asks a public web archive for a capture of a page.

They use the Python standard library only, with the mirror's tools in [`../mirror`](../mirror).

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

## Tests

`python -m unittest discover -s tools/importer/tests`, or `tools/ci/checks.py tests` with the rest. They need no network and no secret: a fake site stands in for the web.
