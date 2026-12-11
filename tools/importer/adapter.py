"""What a publisher format gives the import: a norm, and its provisions cut into versions.

Each publisher format is a module of this folder, written for the
publisher's own documentation. It reads a fetched page as data and returns
a Cut; the import writes the files. No adapter runs code it fetched or
fills a template from it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

STATUSES = ("in-force", "repealed", "annulled", "spent", "not-yet-in-force")
"""A provision's or a norm's status, on the one scale of contract 1."""

REASONS = (
    "no-day",
    "before-made",
    "cannot-cut",
    "replaced-by-left-out",
    "same-day",
    "undone",
    "out-of-order",
    "unknown-kind",
    "no-provision-id",
    "shared-id",
    "repeats-taken-down",
    "corrected",
    "changed-from-start",
    "changed",
)
"""Why a block or a version is left out, as contract 1's cut entries say it."""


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
class Note:
    """One of the publisher's notes beside a wording, as the page gives it.

    The import keeps two kinds: a note that names the wording's own norm in the
    publisher's reference to it, and a note whose class dates the version itself.
    """

    note_class: str | None
    """The note's class in the page, or None when it has none."""
    text: str
    """Its words, as one line, up to where it starts to quote an earlier wording."""
    quotes_earlier: bool
    """Whether the note went on to quote an earlier wording, which the text leaves out."""
    class_day: str | None
    """The day its class gives, YYYY-MM-DD, or None."""
    word_days: tuple[str, ...]
    """The days its words give after the phrases the contract lists, in the order they come."""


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
    notes: tuple[Note, ...] | None = None
    """The publisher's notes kept beside a wording, in the page's order, which may be none;
    None for a marker, and for a page that gives no notes, such as a first publication."""
    block: str | None = None
    """The id in the page of the block the wording comes from, where notes are read."""
    page_day: str | None = None
    """The day the page gives the version the wording comes from, where notes are read. It
    differs from version only where the page lists a provision's wordings out of order."""
    written_by: str | None = None
    """The norm the page names as the wording's own, where notes are read."""


@dataclass(frozen=True)
class LeftOut:
    """A block of a provision, or a version of one, that a cut leaves out, and why."""

    block: str | None
    """The block's id in the page, or None when the page gives none."""
    title: str | None
    """The block's title in the page, or None when it has none."""
    provision: str | None
    """The provision id the block's snapshots have or would have, or None when it gives none."""
    version: str | None
    """The day of the version left out; None for the whole block, or a version with no day."""
    reason: str
    """One of REASONS."""
    remark: str
    """The remark on it, in words, as the cut's problems give it."""


@dataclass(frozen=True)
class Cut:
    """A page cut into provisions and versions, with what could not be cut cleanly."""

    norm: Norm
    language: str
    authentic: bool
    versions: tuple[Version, ...]
    problems: tuple[str, ...]
    """Remarks: each thing the adapter left out or had to decide, in words, for the summary."""
    not_provisions: tuple[tuple[str, int], ...] = ()
    """Parts of the page that are not provisions, such as a preamble, and how many of each."""
    left_out: tuple[LeftOut, ...] = ()
    """Each block of a provision, or version of one, that the cut leaves out, in page order."""
    blocks: tuple[tuple[str, str | None, str | None], ...] = ()
    """Each provision cut, with the id and the title of its block in the page."""
    first_published: bool = False
    """Whether the page is the norm as its gazette first published it, not a consolidated text:
    each wording is the first one, held from the norm's first day until its marker."""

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


class FirstPublished(Protocol):
    """A publisher format for a norm as its gazette first published it, not consolidated.

    Its cut holds each provision's first wording from the norm's first day,
    and a marker from the first later change that the norm's record lists for
    it. To read some changes it needs the records of other norms, such as a
    correction of errors: related() names them, the import fetches each and
    keeps it in the evidence store, and cut() reads them.
    """

    @property
    def accept(self) -> str | None:
        """Return the media type the import asks for, when the publisher serves several."""
        ...

    def norm_url(self, norm: str) -> str:
        """Return the link of the norm's first publication, from the publisher's identifier."""
        ...

    def norm_from_link(self, url: str) -> str | None:
        """Return the norm a link to a first publication is about, or None for any other link."""
        ...

    def read_norm(self, data: bytes, retrieved: str) -> tuple[Norm, tuple[str, ...]]:
        """Read what a fetched page says about the whole norm, without cutting its text."""
        ...

    def related(self, data: bytes) -> tuple[str, ...]:
        """Return the norms whose records the cut of a fetched page also reads."""
        ...

    def cut(self, data: bytes, retrieved: str, related: Mapping[str, bytes] | None = None) -> Cut:
        """Cut a fetched page into a norm and its provisions' first wordings and markers.

        Args:
            data: the page's bytes as fetched.
            retrieved: the day the page was fetched, YYYY-MM-DD.
            related: the records related() names, by norm, as fetched.
        """
        ...
