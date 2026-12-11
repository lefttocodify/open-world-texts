# Security and takedown requests

This repository follows the security and takedown policy of the main Open World Laws repository, in [SECURITY.md of lefttocodify/open-world-laws](https://github.com/lefttocodify/open-world-laws/blob/main/SECURITY.md). This page says what that policy means for the text mirror.

## Reporting a vulnerability

Report a security problem privately, through the main repository's [private vulnerability reporting form](https://github.com/lefttocodify/open-world-laws/security/advisories/new). Do not open a public issue for it.

In the text mirror, these count as security problems:

- a way to change, rename or remove a snapshot, a norm entry, a capture entry, a cut entry or a note entry that is already on `main` without the append-only check failing;
- a way to get text into the mirror whose hash does not match it, or that was not taken from the publisher its front matter names;
- a way for a pull request to run code in a job that holds a secret or can write to the repository.

Only the latest commit on `main` is supported.

## Takedown requests

A publisher, or anyone else who holds rights in a text held here, can ask the project to stop holding it, by the route in the main repository's policy: the same private form, or a public issue there if the request can be public. Say which text you mean, with a link to its file in this repository or to the official page, and on what grounds.

The project answers by switching that source to link-only. In the mirror, a maintainer takes each of its texts down in a pull request: the commit cuts the text out of its snapshot file, keeps the front matter, records the file, the day and the reason in `takedowns.json`, and removes the words of the publisher's notes on that provision from its note entries. The mirror then keeps the official link, the version date and the hash of the text, and stops holding the text itself. Taking a text down is the one change to existing files that the mirror allows, and the append-only check allows it only with that record. [schemas/README.md](schemas/README.md#takedowns) gives the exact rule.

A takedown does not remove the text from the repository's history. Earlier commits still hold it, on GitHub and in every clone and fork, and so do the raw copy in the evidence store and any web-archive capture of the page. When that matters, the maintainers rewrite the history without the text, move the main repository's pin, ask GitHub Support to drop its cached copies, and remove the raw copy and the capture, as [schemas/README.md](schemas/README.md#git-history-still-holds-the-text) describes. Copies that others made before cannot be recalled.
