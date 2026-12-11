"""A merged usage entry keeps the read with more rows for the same transcript (ADR 0156 amendment)."""

from __future__ import annotations

from shared import t3_usage_layout

PATH = "/root/.codex-profile/sessions/2026/12/11/rollout-a.jsonl"


def _row(tokens: int) -> list:
    return [1796731200, 0, 0, 0, 0, 0, 0, 0, 0, 0, tokens]


def _cache(rows: list[list], models: list[str]) -> dict:
    return {
        "version": 17,
        "models": models,
        "sessions": ["s"],
        "files": {PATH: {"r": rows}},
        "sources": {},
    }


def test_thinner_later_read_does_not_replace_fuller_entry():
    base = _cache([_row(10), _row(20), _row(30)], ["gpt"])
    later_thin = _cache([_row(10)], ["gpt"])

    merged = t3_usage_layout._merge([base, later_thin])

    assert [row[-1] for row in merged["files"][PATH]["r"]] == [10, 20, 30]


def test_fuller_later_read_replaces_thinner_entry():
    base = _cache([_row(10)], ["gpt"])
    later_full = _cache([_row(10), _row(20), _row(30)], ["gpt"])

    merged = t3_usage_layout._merge([base, later_full])

    assert [row[-1] for row in merged["files"][PATH]["r"]] == [10, 20, 30]


def test_equal_row_counts_keep_the_later_read():
    base = _cache([_row(1), _row(2)], ["gpt"])
    later = _cache([_row(7), _row(8)], ["gpt"])

    merged = t3_usage_layout._merge([base, later])

    assert [row[-1] for row in merged["files"][PATH]["r"]] == [7, 8]


def test_kept_entry_keeps_its_own_model_names():
    base = _cache([_row(1), _row(2), _row(3)], ["gpt"])
    later_thin = _cache([_row(9)], ["other"])

    merged = t3_usage_layout._merge([base, later_thin])

    names = {merged["models"][row[1]] for row in merged["files"][PATH]["r"]}
    assert names == {"gpt"}
