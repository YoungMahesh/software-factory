"""Pins Builder matching after T3 and browser tooling became unconditional."""

from types import SimpleNamespace

from sandbox.apps._features import (
    FEATURE_FLAGS, FeatureRequirements, SandboxFeatures, features_for_app,
    features_from_launch, unmet,
)
from sandbox.core import LaunchRequest, LaunchResponse


def _response(*, has_t3: bool = True) -> LaunchResponse:
    return LaunchResponse(
        sandbox_id="sb-1", app_name="app", sandbox_name="app-1",
        t3_url="https://t3.example" if has_t3 else None,
        t3_port=3775 if has_t3 else None,
    )


def test_t3_and_browser_are_not_builder_match_flags():
    assert FEATURE_FLAGS == ("vm", "react_native", "xfce", "modal", "sops")
    assert "t3" not in FEATURE_FLAGS and "browser" not in FEATURE_FLAGS and "t3_persist" not in FEATURE_FLAGS


def test_old_feature_records_with_removed_fields_still_load():
    features = SandboxFeatures.model_validate({"sandbox_id": "old", "t3": False, "browser": False, "t3_persist": False})
    assert (features.t3, features.browser, features.t3_persist) == (False, False, False)
    assert "t3" in unmet(FeatureRequirements(), features)


def test_requirements_derive_browser_and_usage_sync_for_testing_too():
    required = FeatureRequirements.for_app(SimpleNamespace())
    assert required.browser is True and required.t3_persist is True
    testing = FeatureRequirements.for_app(SimpleNamespace(testing=True))
    assert testing.t3_persist is True


def test_builder_sandboxes_always_record_t3_browser_and_usage_sync():
    features = features_for_app(SimpleNamespace(testing=True))
    assert features.t3 and features.browser
    assert features.t3_persist


def test_features_from_launch_use_response_snapshot_presence_and_testing_rule():
    normal = features_from_launch(LaunchRequest(name="n"), _response(), origin="cli")
    assert normal.t3 and normal.browser and normal.t3_persist
    testing = features_from_launch(LaunchRequest(name="n", testing=True), _response(), origin="cli")
    assert testing.t3 and testing.browser and testing.t3_persist
    absent = features_from_launch(LaunchRequest(name="n", from_snapshot="old"), _response(has_t3=False), origin="snapshot")
    assert not absent.t3 and absent.t3_url is None
