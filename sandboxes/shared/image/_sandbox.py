"""Sandbox images layered on the Shared Base Image, one manifest layer at a time.

The optional layers are the rows of `OPTIONAL_LAYERS`, read from
`manifest.yaml`. Each Launch Option names the layers it adds (`image_layers`
in `sandbox.launch_options`); `rank` fixes the order they are applied in,
which Modal's cache keys on.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

import modal

from ._base import add_local_files_if_present, base_image
from ._manifest import FileSpec, LayerSpec, manifest
from ._render import render_steps
from ._versions import VERSION_CONTEXT


def _layer(layer_id: str) -> LayerSpec:
    return next(layer for layer in manifest.layers if layer.id == layer_id)


def _file(layer_id: str, name: str) -> FileSpec:
    return next(staged for staged in _layer(layer_id).files if staged.name == name)


LOCAL_CODEXPROFILE = _file("t3_opencode", "codexprofile").source
REMOTE_CODEXPROFILE = _file("t3_opencode", "codexprofile").install
LOCAL_CLAUDEPROFILE = _file("t3_opencode", "claudeprofile").source
REMOTE_CLAUDEPROFILE = _file("t3_opencode", "claudeprofile").install
LOCAL_T3_KEYBINDINGS = _file("t3_runtime", "t3-keybindings").source
REMOTE_T3_KEYBINDINGS = _file("t3_runtime", "t3-keybindings").install
LOCAL_T3_WRAPPER = _file("t3_runtime", "t3-wrapper").source
REMOTE_T3_WRAPPER = _file("t3_runtime", "t3-wrapper").install


@dataclass(frozen=True)
class Layer:
    """One optional image layer: what it adds to the image and the PATH entries it contributes."""

    id: str
    rank: int
    apply: Callable[[modal.Image], modal.Image]
    path_prefixes: tuple[str, ...] = ()


def _apply_layer(layer: LayerSpec, image: modal.Image) -> modal.Image:
    """Applies one manifest layer in the order the cached image was built."""
    if layer.env:
        image = image.env(dict(layer.env))
    if layer.apt:
        image = image.apt_install(*layer.apt)
    commands = render_steps(layer.install, VERSION_CONTEXT)
    if commands:
        image = image.run_commands(*commands)
    if layer.files:
        image = add_local_files_if_present(
            image, [(staged.source, staged.install) for staged in layer.files]
        )
    return image


def _react_native_layer(image: modal.Image) -> modal.Image:
    return _apply_layer(_layer("react_native"), image)


def _t3_opencode_layer(image: modal.Image) -> modal.Image:
    return _apply_layer(_layer("t3_opencode"), image)


def _browser_layer(image: modal.Image) -> modal.Image:
    return _apply_layer(_layer("browser"), image)


def _modal_tooling_layer(image: modal.Image) -> modal.Image:
    return _apply_layer(_layer("modal_tooling"), image)


def _t3_runtime_layer(image: modal.Image) -> modal.Image:
    return _apply_layer(_layer("t3_runtime"), image)


def _xfce_layer(image: modal.Image) -> modal.Image:
    return _apply_layer(_layer("xfce"), image)


# The order the layers are applied in is the order of their commands in the cached image: it is a fact of its
# own, so it is the `rank`, not the order of the Launch Options (the T3 Code runtime follows the browser and
# Modal tooling layers, the T3 Code opencode install precedes them).
OPTIONAL_LAYERS: tuple[Layer, ...] = tuple(
    Layer(layer.id, layer.rank, partial(_apply_layer, layer), layer.path_prefixes)
    for layer in sorted(manifest.layers, key=lambda layer: layer.rank)
)
OPTIONAL_LAYER_IDS: tuple[str, ...] = tuple(layer.id for layer in OPTIONAL_LAYERS)


def build_sandbox_image(
    *,
    modal_tooling: bool = False,
    react_native: bool = False,
    xfce: bool = False,
) -> modal.Image:
    """Builds a customized sandbox image layered on top of base_image.

    The registry says which layers each requested option adds (and which options it implies); the layers are
    applied in `rank` order."""
    from sandbox.launch_options import (
        image_layers,
    )  # read when called: the registry imports this package

    requested = {"modal": modal_tooling, "react_native": react_native, "xfce": xfce}
    enabled = image_layers(name for name, on in requested.items() if on)
    image = base_image
    path_prefixes: list[str] = []
    for layer in sorted(OPTIONAL_LAYERS, key=lambda layer: layer.rank):
        if layer.id in enabled:
            image = layer.apply(image)
            path_prefixes.extend(layer.path_prefixes)

    if path_prefixes:
        image = image.env({"PATH": ":".join(path_prefixes) + ":${PATH}"})

    return image
