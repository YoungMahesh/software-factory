"""Characterization pins for the Builder's feature matching (ADR 0150), taken before it derives from the registry."""

from __future__ import annotations

from types import SimpleNamespace

from sandbox.apps._features import (
    FEATURE_FLAGS,
    FeatureRequirements,
    SandboxFeatures,
    features_for_app,
    features_from_launch,
    unmet,
)
from sandbox.core import LaunchRequest, LaunchResponse


def _response() -> LaunchResponse:
    return LaunchResponse(sandbox_id="sb-1", app_name="app", sandbox_name="app-1", t3_url="https://t3.example")


def test_the_matched_flags_and_their_order_are_pinned():
    assert FEATURE_FLAGS == ("vm", "react_native", "browser", "xfce", "modal", "sops", "t3_persist")


def test_the_feature_models_declare_the_pinned_fields():
    assert list(SandboxFeatures.model_fields) == [
        "sandbox_id", "sandbox_name", "app_name", "profile", "testing", "origin", "status", "t3", "t3_url",
        "vm", "memory", "react_native", "browser", "xfce", "modal", "sops", "t3_persist", "created_at", "updated_at",
    ]
    assert list(FeatureRequirements.model_fields) == [
        "profile", "testing", "vm", "react_native", "browser", "xfce", "modal", "sops", "t3_persist",
    ]


def test_unmet_names_every_missing_flag_in_the_pinned_order():
    required = FeatureRequirements(
        profile="p", testing=True, **{flag: True for flag in FEATURE_FLAGS},
    )
    assert unmet(required, SandboxFeatures(sandbox_id="s")) == [
        "t3", "profile", "testing", "vm", "react_native", "browser", "xfce", "modal", "sops", "t3_persist",
    ]
    assert unmet(required, SandboxFeatures(sandbox_id="s", t3=True, profile="p", testing=True, vm=True, sops=True)) == [
        "react_native", "browser", "xfce", "modal", "t3_persist",
    ]


def test_requirements_for_an_app_are_pinned():
    none = FeatureRequirements.for_app(SimpleNamespace())
    assert none.model_dump() == {
        "profile": None, "testing": False, "vm": False, "react_native": False, "browser": False,
        "xfce": False, "modal": False, "sops": False, "t3_persist": True,
    }
    everything = FeatureRequirements.for_app(SimpleNamespace(
        profile="p", testing=True, xfce=True, mobile_app=True, browser=True, modal=True, sops=True,
        no_t3_persist=True, vm=False, memory=8, t3_port=1, full_clone=True,
    ))
    assert everything.model_dump() == {
        "profile": "p", "testing": True, "vm": True, "react_native": True, "browser": True,
        "xfce": True, "modal": True, "sops": True, "t3_persist": False,
    }
    assert FeatureRequirements.for_app(SimpleNamespace(vm=True, react_native=True)).model_dump(exclude={"t3_persist"}) == {
        "profile": None, "testing": False, "vm": True, "react_native": True, "browser": False,
        "xfce": False, "modal": False, "sops": False,
    }


def test_features_for_a_builder_sandbox_are_pinned():
    features = features_for_app(SimpleNamespace(profile="p", xfce=True, mobile_app=True, modal=True, sops=True, memory=8))
    assert features.model_dump(exclude={"created_at", "updated_at"}) == {
        "sandbox_id": "pending", "sandbox_name": None, "app_name": "builder-sandbox", "profile": "p",
        "testing": False, "origin": "builder", "status": "ready", "t3": True, "t3_url": None, "vm": True,
        "memory": 8, "react_native": True, "browser": True, "xfce": True, "modal": True, "sops": True,
        "t3_persist": True,
    }
    plain = features_for_app(SimpleNamespace(memory=8, no_t3_persist=True))
    assert (plain.vm, plain.memory, plain.t3_persist, plain.browser, plain.t3) == (False, None, False, True, True)


def test_features_recorded_for_a_launch_are_pinned():
    def record(**kwargs):
        features = features_from_launch(LaunchRequest(name="n", **kwargs), _response(), origin="cli")
        return features.model_dump(exclude={"created_at", "updated_at"})

    assert record() == {
        "sandbox_id": "sb-1", "sandbox_name": "app-1", "app_name": "app", "profile": None, "testing": False,
        "origin": "cli", "status": "ready", "t3": False, "t3_url": "https://t3.example", "vm": False,
        "memory": None, "react_native": False, "browser": False, "xfce": False, "modal": False, "sops": False,
        "t3_persist": False,
    }
    assert record(t3=True)["browser"] is True  # a T3 Code Server implies browser tooling
    assert record(t3=True)["t3_persist"] is True
    assert record(t3=True, no_t3_persist=True)["t3_persist"] is False
    assert record(no_t3_persist=False)["t3_persist"] is False  # persistence needs a T3 Code Server
    xfce = record(xfce=True, memory=3)
    assert (xfce["vm"], xfce["xfce"], xfce["memory"]) == (True, True, 3)
    assert record(vm=True, modal=True, sops=True, react_native=True, browser=True, profile="p", testing=True) == {
        "sandbox_id": "sb-1", "sandbox_name": "app-1", "app_name": "app", "profile": "p", "testing": True,
        "origin": "cli", "status": "ready", "t3": False, "t3_url": "https://t3.example", "vm": True,
        "memory": None, "react_native": True, "browser": True, "xfce": False, "modal": True, "sops": True,
        "t3_persist": False,
    }
