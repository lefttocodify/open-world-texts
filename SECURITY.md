# Security and takedown requests

This repository follows the security and takedown policy of the main Open World Laws repository, in [SECURITY.md of lefttocodify/open-world-laws](https://github.com/lefttocodify/open-world-laws/blob/main/SECURITY.md). This page says what that policy means for the text mirror.

## Reporting a vulnerability

Report a security problem privately, through the main repository's [private vulnerability reporting form](https://github.com/lefttocodify/open-world-laws/security/advisories/new). Do not open a public issue for it.

In the text mirror, these count as security problems:

- a way to change, rename or remove a snapshot, a norm entry or a capture entry that is already on `main` without the append-only check failing;
- a way to get text into the mirror whose hash does not match it, or that was not taken from the publisher its front matter names;
- a way for a pull request to run code in a job that holds a secret or can write to the repository.

Only the latest commit on `main` is supported.

## Takedown requests

A publisher, or anyone else who holds rights in a text held here, can ask the project to stop holding it, by the route in the main repository's policy: the same private form, or a public issue there if the request can be public. Say which text you mean, with a link to its file in this repository or to the official page, and on what grounds.

The project answers by switching that source to link-only. The mirror then keeps the official link, the version date and the hash of the text, and stops holding the text itself. Removing a text is the one change to existing files that the mirror allows, and only the maintainers make it.
