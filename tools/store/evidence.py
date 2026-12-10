"""Open the evidence store that a command names: a local folder, or the R2 bucket."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import r2
import store

LOCAL = "local:"
R2 = "r2"


def r2_configured(environ: Mapping[str, str]) -> bool:
    """Say whether the environment holds every variable the R2 store needs."""
    return all(environ.get(name) for name in r2.ENVIRONMENT)


def open_store(spec: str, root: Path, environ: Mapping[str, str]) -> store.Store:
    """Open the store a spec names: local:<folder>, or r2.

    Args:
        spec: local:<folder> for a folder, made when needed; r2 for the bucket
            that the import's settings name.
        root: the repository's root, where the settings are.
        environ: the environment, where the R2 store finds its account and key.

    Raises:
        store.StoreError: the spec names no store, or the R2 store's settings
            or environment are incomplete.
    """
    if spec.startswith(LOCAL) and spec != LOCAL:
        return store.LocalStore(Path(spec.removeprefix(LOCAL)))
    if spec == R2:
        return r2.R2Store.from_environment(store.load_settings(root), environ)
    message = f"no such store: {spec!r}; use local:<folder> or r2"
    raise store.StoreError(message)
