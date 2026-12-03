"""Agreement and self-validation tests for the Launch Request stage table (ADR 0148, item 6)."""

from __future__ import annotations

import typing
import unittest

from sandbox.apps._models import RESUMABLE_STEPS, LaunchStatus
from sandbox.apps._stages import STAGES, Stage, resumable_statuses, stage, validate_stages

# Statuses a Launch Request holds outside the pipeline's stages: queued, ready or failed.
NON_STAGE_STATUSES = {"queued", "ready", "failed"}


class TestStageTableAgreesWithLaunchStatus(unittest.TestCase):
    def test_launch_status_stage_members_equal_the_table_statuses(self):
        stage_members = set(typing.get_args(LaunchStatus)) - NON_STAGE_STATUSES
        self.assertEqual(stage_members, {entry.status for entry in STAGES})

    def test_table_statuses_follow_the_launch_status_literal_order(self):
        literal_order = [status for status in typing.get_args(LaunchStatus) if status in {e.status for e in STAGES}]
        self.assertEqual([entry.status for entry in STAGES], literal_order)

    def test_resumable_steps_are_derived_from_the_table(self):
        self.assertEqual(RESUMABLE_STEPS, tuple(entry.status for entry in STAGES if entry.resumable))
        self.assertEqual(RESUMABLE_STEPS, resumable_statuses())


class TestStageTableSelfValidation(unittest.TestCase):
    def test_the_shipped_table_validates(self):
        validate_stages(STAGES)

    def test_duplicate_status_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate launch stage status: waiting_t3"):
            validate_stages((Stage("waiting_t3", "A", True), Stage("waiting_t3", "B", False)))

    def test_blank_label_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "has no label"):
            validate_stages((Stage("waiting_t3", "   ", True),))

    def test_repo_label_without_placeholder_is_rejected(self):
        with self.assertRaisesRegex(ValueError, r"no \{repo\} placeholder"):
            validate_stages((Stage("scaffolding_workspace", "Local", True, repo_label="Clone it"),))

    def test_lookup_of_an_unknown_status_fails_loudly(self):
        with self.assertRaises(KeyError):
            stage("ready")


class TestStageLabels(unittest.TestCase):
    def test_repo_label_replaces_the_label_only_for_a_repo_backed_app(self):
        scaffold = stage("scaffolding_workspace")
        self.assertEqual(scaffold.label_for("acme-org/acme-api"), "Cloning acme-org/acme-api")
        self.assertEqual(scaffold.label_for(None), "Preparing local Git workspace")
        self.assertEqual(scaffold.label_for(""), "Preparing local Git workspace")

    def test_stages_without_a_repo_label_keep_their_label_for_every_app(self):
        waiting = stage("waiting_t3")
        self.assertEqual(waiting.label_for("acme-org/acme-api"), "Waiting for T3 Code Server")
        self.assertEqual(waiting.label_for(None), "Waiting for T3 Code Server")


if __name__ == "__main__":
    unittest.main()
