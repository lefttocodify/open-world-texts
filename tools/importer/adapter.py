"""What a publisher format gives the import: a norm, and its provisions cut into versions.

Each publisher format is a module of this folder, written for the
publisher's own documentation. It reads a fetched page as data and returns
a Cut; the import writes the files. No adapter runs code it fetched or
fills a template from it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

STATUSES = ("in-force", "repealed", "annulled", "spent", "not-yet-in-force")
"""A provision's or a norm's status, on the one scale of contract 1."""


@dataclass(frozen=True)
class Norm:
    """What the publisher says about the whole norm, for its norm entry."""

    norm: str
    title: str
    rank: str
    dated: str | None
    published: str | None
    in_force_from: str | None
    ended: str | None
    updated: str | None
    status: str


@dataclass(frozen=True)
class Listed:
    """A norm on the list of a collection."""

    norm: str
    updated_at: str | None
    """When the publisher last changed the norm, YYYY-MM-DDTHH:MM:SSZ, where the list says."""


@dataclass(frozen=True)
class Version:
    """One version of one provision, in the page's language."""

    provision: str
    """The provision id, as contract 1 writes it."""
    version: str
    """The day this wording came into force, YYYY-MM-DD."""
    title: str | None
    text: str
    """The text in its stored form: extracted, then normalised."""
    status: str
    """One of STATUSES; or not-held for a marker, a version with no title and no text, which
    says that the mirror holds no wording of the provision from its day, since the page does
    not say which wording was in force then."""
    gazette: str | None
    """For a consolidated text, the link to the gazette issue behind this version."""


@dataclass(frozen=True)
class Cut:
    """A page cut into provisions and versions, with what could not be cut cleanly."""

    norm: Norm
    language: str
    authentic: bool
    versions: tuple[Version, ...]
    problems: tuple[str, ...]
    """Remarks: each thing the adapter left out or had to decide, in words, for the summary."""
    left_out: tuple[tuple[str, int], ...] = ()
    """Parts of the page that are not provisions, such as a preamble, and how many of each."""

    @property
    def provisions(self) -> int:
        """Return how many provisions the cut holds."""
        return len({version.provision for version in self.versions})


class Adapter(Protocol):
    """A publisher format: how to find a norm's page and how to cut it."""

    @property
    def accept(self) -> str | None:
        """Return the media type the import asks for, when the publisher serves several."""
        ...

    def norm_url(self, norm: str) -> str:
        """Return the link of a norm's page, from the publisher's identifier for it."""
        ...

    def norm_from_link(self, url: str) -> str | None:
        """Return the identifier of the norm a publisher's link is about, or None."""
        ...

    def list_url(self, offset: int, limit: int) -> str:
        """Return the link of one page of the list of every norm of the collection."""
        ...

    def parse_list(self, data: bytes) -> list[Listed]:
        """Return the norms on one page of the list, in order, with when each last changed."""
        ...

    def read_norm(self, data: bytes, retrieved: str) -> tuple[Norm, tuple[str, ...]]:
        """Read what a fetched page says about the whole norm, without cutting its text.

        Args:
            data: the page's bytes as fetched.
            retrieved: the day the page was fetched, YYYY-MM-DD.

        Returns:
            The norm, as the cut of the same page gives it, and the remarks on it.
        """
        ...

    def cut(self, data: bytes, retrieved: str) -> Cut:
        """Cut a fetched page into a norm and its provisions' versions.

        Args:
            data: the page's bytes as fetched.
            retrieved: the day the page was fetched, YYYY-MM-DD, against which
                versions not yet in force are told apart.
        """
        ...
