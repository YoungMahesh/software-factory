"""The Launch Option registry validates itself and agrees with the explicit models it is pinned to (ADR 0148, 0150)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from sandbox.apps._features import FEATURE_FLAGS, FeatureRequirements, SandboxFeatures
from sandbox.cli import create_parser
from sandbox.core import LaunchRequest, validate_launch_request
from sandbox.launch_options import (
    LAUNCH_OPTIONS,
    EnvVar,
    Tunnel,
    active_options,
    apply_launch_options,
    launch_values,
    option_error,
    render_launch_options_table,
    validate_options,
)
from shared.image import browser_enabled
from startup_support import inlined_startup

STARTUP_SH = inlined_startup()
BY_NAME = {option.name: option for option in LAUNCH_OPTIONS}
# LaunchRequest fields that describe the target or the Profile preview, not a Launch Option.
TARGET_FIELDS = {"profile_preview", "repo", "testing", "github_branch", "name", "from_snapshot"}
# Command line arguments that are not Launch Options and stay written in cli.py.
WRITTEN_FLAGS = {
    "--remote", "--endpoint-url", "--snapshot", "--from-snapshot", "--snapshot-ttl", "--snapshot-timeout",
    "--terminate", "--name", "--github-branch", "--repo", "--testing", "--test", "--no-ssh-config",
}


def _with(target, **changes):
    """The shipped table with one entry changed."""
    return tuple(replace(o, **changes) if o.name == target else o for o in LAUNCH_OPTIONS)


def _add(option):
    return (*LAUNCH_OPTIONS, option)


def test_the_shipped_table_is_valid():
    validate_options(LAUNCH_OPTIONS)


@pytest.mark.parametrize(
    ("table", "message"),
    [
        (_add(BY_NAME["vm"]), "duplicate name"),
        (_with("browser", name="other"), "does not match its name"),
        (_with("t3_ssh_host", requires=("nope",)), "unknown option 'nope'"),
        (_with("xfce", implies=("nope",)), "unknown option 'nope'"),
        (_with("no_t3_persist", conflicts=("nope",)), "unknown option 'nope'"),
        (_with("t3", env=(EnvVar("X", option="nope"),)), "unknown option 'nope'"),
        (_with("t3", tunnel=Tunnel("nope", 1)), "unknown option 'nope'"),
        (_with("t3", hook="nope"), "unknown hook 'nope'"),
        (_with("t3", env=(EnvVar("X"),)), "a value or an option"),
        (_with("modal", aliases=("--sops",)), "duplicate flag"),
        (_with("sops", match_rank=1), "duplicate match_rank"),
        (_with("xfce", tunnel=Tunnel("xfce_port", 1)), "duplicate tunnel rank"),
        (_with("vm", help=""), "help text and doc are required"),
        (_with("vm", doc=""), "help text and doc are required"),
        (_with("vm", kind="flag"), "kind must be"),
    ],
)
def test_a_bad_table_fails_loudly(table, message):
    with pytest.raises(ValueError, match=message):
        validate_options(table)


# --- agreement with the explicit models ---------------------------------------------------------


def test_registry_names_are_the_launch_request_fields_that_are_options():
    assert {option.name for option in LAUNCH_OPTIONS} == set(LaunchRequest.model_fields) - TARGET_FIELDS


def test_registry_defaults_are_the_launch_request_defaults():
    for option in LAUNCH_OPTIONS:
        assert LaunchRequest.model_fields[option.name].default == option.default, option.name


def test_feature_flags_are_the_matched_options():
    matched = {option.feature_name for option in LAUNCH_OPTIONS if option.matched}
    assert set(FEATURE_FLAGS) == matched
    assert len(FEATURE_FLAGS) == len(matched)


def _bool_fields(model) -> set[str]:
    return {name for name, field in model.model_fields.items() if field.annotation is bool}


def test_the_feature_models_hold_one_boolean_per_matched_option():
    # `t3` is always required and `testing` matches exactly: neither is in the matched list.
    for model in (SandboxFeatures, FeatureRequirements):
        assert _bool_fields(model) - {"t3", "testing"} == set(FEATURE_FLAGS), model.__name__
    assert {"t3", "testing"} <= _bool_fields(SandboxFeatures) and "t3" in BY_NAME


def test_every_command_line_launch_flag_comes_from_the_registry():
    parser = create_parser()
    actions = {s: action for action in parser._actions for s in action.option_strings}
    for option in LAUNCH_OPTIONS:
        for flag in option.flags:
            assert actions[flag].dest == option.name
            assert actions[flag].default == option.default
            assert actions[flag].help == option.help
    registered = {flag for option in LAUNCH_OPTIONS for flag in option.flags}
    others = {s for s in actions if s.startswith("--") and s != "--help"} - registered
    assert others == WRITTEN_FLAGS


def test_every_enable_variable_the_registry_sets_is_read_by_startup_sh():
    startup = STARTUP_SH.read_text()
    declared = {var.name for option in LAUNCH_OPTIONS for var in option.env if var.name.startswith("ENABLE_")}
    assert declared >= {"ENABLE_T3", "ENABLE_XFCE", "ENABLE_REACT_NATIVE", "ENABLE_MODAL", "ENABLE_SOPS", "ENABLE_BROWSER"}
    assert [name for name in sorted(declared) if name not in startup] == []


def test_implication_agrees_with_the_image_builder_and_the_request_check():
    assert BY_NAME["t3"].implies == ("browser",)
    assert browser_enabled(t3=True) is True and browser_enabled() is False
    assert "browser" in active_options({"t3": True}) and "browser" not in active_options({})
    req = LaunchRequest(name="n", xfce=True)
    validate_launch_request(req)
    assert req.vm is True


# --- interpreters ---------------------------------------------------------------------------------


def _values(**overrides):
    return {**{o.name: o.default for o in LAUNCH_OPTIONS}, **overrides}


def test_apply_sets_plain_environment_ports_and_runs_hooks():
    effects = apply_launch_options(_values(t3=True, t3_ssh_host="alias", react_native=True, no_cloudflare=True))
    assert effects.env["ENABLE_T3"] == "1" and effects.env["T3_SSH_HOST"] == "alias"
    assert effects.env["ENABLE_BROWSER"] == "1" and effects.env["ENABLE_CLOUDFLARE"] == "0"
    assert effects.encrypted_ports == [3775, 8081]  # ranked: T3 Code, XFCE, then Metro
    assert effects.t3_persist is True and effects.memory_gb is None
    assert apply_launch_options(_values(t3=True, no_t3_persist=True)).t3_persist is False


def test_an_unset_option_with_a_variable_leaves_it_out():
    assert "XFCE_PASSWORD" not in apply_launch_options(_values(xfce=True)).env
    assert apply_launch_options(_values(xfce=True, xfce_password="pw")).env["XFCE_PASSWORD"] == "pw"
    assert apply_launch_options(_values(xfce=True)).encrypted_ports == []  # the web port rides the Cloudflare Tunnel


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"t3_ssh_host": "h"}, "--t3-ssh-host can only be used with --t3."),
        ({"no_t3_persist": True}, "--no-t3-persist can only be used with --t3."),
        ({"t3_usage_volume": "v"}, "--t3-usage-volume can only be used with --t3."),
        ({"t3": True, "no_t3_persist": True, "t3_usage_volume": "v"}, "--no-t3-persist and --t3-usage-volume cannot be used together."),
        ({"memory": 2}, "--memory must be positive GB and can only be used with --vm."),
        ({"t3": True, "t3_port": 4000}, None),
        ({"memory": 2, "xfce": True}, None),
    ],
)
def test_option_error_names_the_first_problem(overrides, message):
    assert option_error(_values(**overrides)) == message


def test_the_command_line_leaves_options_with_their_own_message_to_the_request_check():
    assert option_error(_values(memory=2), command_line=True) is None
    assert option_error(_values(t3_ssh_host="h"), command_line=True) == "--t3-ssh-host can only be used with --t3."


def test_launch_values_read_defaults_for_missing_attributes():
    class Partial:
        t3 = True

    values = launch_values(Partial())
    assert values["t3"] is True and values["t3_port"] == 3775 and set(values) == set(BY_NAME)


def test_the_docs_table_keeps_the_reference_columns_and_wording():
    table = render_launch_options_table().splitlines()
    assert table[0] == "| Flag | Type | Default | Description |"
    assert "| `--t3-port` | integer | `3775` | T3 server port, used with `--t3`. |" in table
    assert "| `--t3-ssh-host` | string | Instance name | Override SSH alias used by T3 and CLI connection registration; requires `--t3`. |" in table
    assert "| `--vm` | flag | `False` | Provision a Linux VM Sandbox with Docker daemon instead of standard container. |" in table
    assert len(table) == 2 + len(LAUNCH_OPTIONS)


def test_a_value_option_is_active_only_when_it_differs_from_its_default():
    assert active_options(_values()) == frozenset()
    assert active_options(_values(t3_port=4000, t3_ssh_host="", xfce_password="")) == {"t3_port"}
    assert active_options(_values(t3_usage_volume="v", memory=0)) == {"t3_usage_volume"}
    assert active_options(_values(xfce=True, t3_ssh_host="h")) == {"xfce", "vm", "t3_ssh_host"}
    assert active_options(_values(t3=True)) == {"t3", "browser"}


def test_volumes_are_listed_by_mount_path_gradle_before_t3_code():
    effects = apply_launch_options(_values(t3=True, react_native=True))
    assert list(effects.volumes) == ["/root/.gradle/caches", "/root/.gradle/wrapper", "/root/.t3-storage"]
