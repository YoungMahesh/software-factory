"""Generated Markdown blocks: regions of docs rewritten from code registries.

A doc marks a region with ``<!-- generated:NAME -->`` ... ``<!-- /generated:NAME -->``.
Each ``Generator`` in ``_generators.py`` names a file, a block and a renderer.
``python -m sandbox.docgen`` rewrites the blocks; ``--check`` reports drift without writing.
"""

from __future__ import annotations

from ._blocks import Drift, Generator, apply_blocks, check_blocks, render_block_text
from ._generators import GENERATORS

__all__ = ["GENERATORS", "Drift", "Generator", "apply_blocks", "check_blocks", "render_block_text"]
