"""The registry of generated blocks. Later work adds one ``Generator`` per block here."""

from __future__ import annotations

from ._blocks import Generator

# Register a block by adding an entry, for example:
#   Generator("docs/reference/environment.md", "env-keys", render_env_keys),
# where render_env_keys() returns the Markdown body (no markers) for that block.
GENERATORS: tuple[Generator, ...] = ()
