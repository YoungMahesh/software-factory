"""The leak guard's rules (ADR 0142 decision 5), with fake archives and fake secrets: no network, no real project."""

from __future__ import annotations

import pytest
from leak_support import (
    FACTORY,
    FACTORY_FILES,
    LINE_39,
    LINE_40,
    PROJECT_FILES,
    RUN_7,
    RUN_8,
    EnvStore,
    decrypt,
    sources,
)
from sandbox.projects._comparison import Proposal
from sandbox.projects._leak_guard import check_issue
from sandbox.projects._leak_secrets import MIN_SECRET_CHARS, SecretValues, load_secret_values
from sandbox.projects._leak_text import MIN_LINE_CHARS, MIN_TOKEN_RUN, PREVIEW_CHARS, name_pattern, preview
from sandbox.projects._proposal_issue import compose_issue

REPO, ORG = "my-app", "example-org"
SECRET = "hunter2-longer-secret"


def issue(evidence: str = "A generic scenario.", **fields):
    proposal = Proposal("auth-x", "auth", fields.pop("title", "Revoke sessions"), "safer-default", evidence,
                        fields.pop("generality", "Every project that signs people in has passwords that change."))
    return compose_issue(proposal, FACTORY)


def check(evidence: str = "A generic scenario.", *, org: str = ORG, **kwargs):
    secrets = kwargs.pop("secrets", None)
    srcs = sources(secrets=secrets, **kwargs)
    return check_issue(issue(evidence), repo=REPO, org=org, factory_repository=FACTORY, sources=srcs)


def rules(result):
    return {f.rule for f in result.refusals}


def test_the_thresholds_are_named_constants_with_the_adr_values():
    assert (MIN_LINE_CHARS, MIN_TOKEN_RUN, MIN_SECRET_CHARS) == (40, 8, 6)
    assert len(LINE_40) == MIN_LINE_CHARS and len(LINE_39) == MIN_LINE_CHARS - 1
    assert len(RUN_8.split()) == MIN_TOKEN_RUN and len(RUN_7.split()) == MIN_TOKEN_RUN - 1


def test_a_clean_draft_passes():
    result = check()
    assert result.passed and result.refusals == [] and result.warnings == []
    assert any("text files of the default branch" in note for note in result.notes)


@pytest.mark.parametrize("spelling", ["my-app", "my_app", "myApp", "MyApp", "MY-APP", "my app", "My.App", "myapp"])
def test_the_project_name_is_refused_in_every_spelling(spelling):
    result = check(f"Seen first in {spelling} during review.")
    assert rules(result) == {"project-name"}
    assert all(spelling not in f.message for f in result.refusals)
    assert "line" in result.refusals[0].message and "evidence" in result.refusals[0].message


@pytest.mark.parametrize("text", ["My-Apple", "mighty apps", "my  -  app", "mY_aPP"])
def test_name_patterns_are_separator_and_case_insensitive_but_not_loose(text):
    pattern = name_pattern("my-app")
    assert bool(pattern.search(text)) == (text in ("My-Apple", "mY_aPP"))


def test_the_project_name_is_refused_in_the_title_too():
    proposal = Proposal("auth-x", "auth", "Port the my-app way", "safer-default", "e", "g")
    result = check_issue(compose_issue(proposal, FACTORY), repo=REPO, org=ORG, factory_repository=FACTORY, sources=sources())
    assert {"project-name"} == rules(result) and "(title)" in result.refusals[0].message


def test_the_organization_name_is_refused_when_it_is_project_specific():
    result = check("Built for Example Org staff.")
    assert rules(result) == {"organization-name"}


def test_the_factorys_own_organization_is_not_project_specific():
    text = "Compare with how sFactory0 does it."
    assert check(text, org="sFactory0").passed and check(text, org="SFACTORY0").passed
    assert rules(check(text, org="other-org")) == set()


def test_a_copied_line_is_refused_at_exactly_the_threshold_and_not_one_character_under():
    refused = check(f"Seen:\n{LINE_40}\nend")
    assert rules(refused) == {"copied-line"}
    assert "src/ledger.ts:2" in refused.refusals[0].message and "evidence" in refused.refusals[0].message
    assert check(f"Seen:\n{LINE_39}\nend").passed
    project = {"src/ledger.ts": f"{LINE_39}\n"}
    assert check(f"{LINE_39}", project=project).passed


def test_a_copied_line_is_found_whatever_its_indentation_and_wrapping():
    assert rules(check(f"Seen: {LINE_40} end")) == {"copied-line"}
    project = {"a.txt": "alpha_beta_gamma_delta_epsilon_zeta_eta_theta\n"}
    assert rules(check("   alpha_beta_gamma_delta_epsilon_zeta_eta_theta   ", project=project)) == {"copied-line"}


def test_a_draft_line_inside_a_longer_project_line_is_copied_too():
    project = {"a.txt": f"padding before {LINE_40} padding after\n"}
    assert rules(check(LINE_40, project=project)) == {"copied-line"}


def test_a_run_of_eight_tokens_is_refused_and_seven_are_not():
    refused = check(f"We noticed {RUN_8} in review.")
    assert rules(refused) == {"copied-run"}
    assert "docs/notes.md:2" in refused.refusals[0].message and "8 consecutive words" in refused.refusals[0].message
    assert check(f"We noticed {RUN_7}. Unrelated words follow.").passed


def test_a_run_ignores_case_and_punctuation_and_line_breaks():
    assert rules(check("Ant, BAT; cow\ndog (eel) fox - gnu: HEN!")) == {"copied-run"}


def test_a_longer_copied_run_is_one_finding_with_its_length():
    run = "aa bb cc dd ee ff gg hh ii jj kk ll"
    result = check(run, project={"a.md": f"{run}\n"})
    assert [f.rule for f in result.refusals] == ["copied-run"] and "12 consecutive words" in result.refusals[0].message


def test_text_that_is_also_in_the_factory_repository_is_allowed():
    shared = {**FACTORY_FILES, "docs/b.md": f"Elsewhere: {RUN_8}\n  {LINE_40}\n"}
    assert check(f"{RUN_8}\n{LINE_40}", factory=shared).passed


def test_only_the_shared_part_is_allowed():
    shared = {"docs/b.md": f"Elsewhere: {RUN_8}\n"}
    result = check(f"{RUN_8}\n{LINE_40}", factory=shared)
    assert rules(result) == {"copied-line"}


def test_a_match_shows_at_most_a_few_characters_and_never_the_line():
    result = check(f"Seen:\n{LINE_40}\nend")
    message = result.refusals[0].message
    assert LINE_40 not in message and preview(LINE_40) in message and len(preview(LINE_40)) <= PREVIEW_CHARS + 3
    run = check(f"{RUN_8}").refusals[0].message
    assert RUN_8 not in run and "ant bat cow" not in run


def test_a_secret_value_is_refused_by_name_of_its_key_and_never_printed():
    secrets = SecretValues(values={"hunter2-longer-secret": "API_KEY in default.env"})
    result = check("The key is hunter2-longer-secret, done.", secrets=secrets)
    assert rules(result) == {"secret-value"}
    assert "API_KEY in default.env" in result.refusals[0].message
    assert all("hunter2" not in f.message for f in result.refusals + result.warnings) and "hunter2" not in "".join(result.notes)


def test_secret_values_come_from_every_decrypted_env_file_of_the_project():
    store = EnvStore({"default.env": "ENC:API_KEY=abcdef123456\nPORT=3000\nSHORT=12345\n",
                      "staging.env": "ENC:DATABASE_URL='postgres://u:pw-secret@h/db'\n",
                      "env.map": "default.env=.env\n"})
    secrets = load_secret_values(store, ORG, "t", REPO, decrypt=decrypt, extra=[("ghp_tokenvalue1234", "the GitHub token")])
    assert set(secrets.values) == {"abcdef123456", "postgres://u:pw-secret@h/db", "ghp_tokenvalue1234"}
    assert secrets.unreadable == {} and secrets.files == 2
    for leaked in ("abcdef123456", "postgres://u:pw-secret@h/db", "ghp_tokenvalue1234"):
        assert rules(check(f"leak {leaked} here", secrets=secrets)) == {"secret-value"}
    assert check("Port 3000 and 12345 are fine.", secrets=secrets).passed


def test_json_and_yaml_env_files_contribute_every_scalar():
    store = EnvStore({"keys.json": 'ENC:{"a": {"b": "nested-secret-1"}, "n": 123456789}',
                      "cfg.yml": "ENC:token: yaml-secret-22\nlist:\n  - list-secret-333\n"})
    secrets = load_secret_values(store, ORG, "t", REPO, decrypt=decrypt)
    assert {"nested-secret-1", "123456789", "yaml-secret-22", "list-secret-333"} <= set(secrets.values)


def test_an_env_file_that_cannot_be_decrypted_refuses_and_echoes_nothing():
    store = EnvStore({"default.env": "ENC:API_KEY=abcdef123456\n", "staging.env": "not-encrypted-DB_PASS=topsecretvalue"})
    secrets = load_secret_values(store, ORG, "t", REPO, decrypt=decrypt)
    assert list(secrets.unreadable) == ["staging.env"] and "topsecretvalue" not in str(secrets.unreadable)
    result = check(secrets=secrets)
    assert rules(result) == {"env-unreadable"} and "staging.env" in result.refusals[0].message
    assert "topsecretvalue" not in result.refusals[0].message


def test_a_folder_inside_the_env_folder_is_not_skipped():
    class Store(EnvStore):
        def list_directory(self, path):
            return [{"name": "nested", "type": "dir"}]

    secrets = load_secret_values(Store({}), ORG, "t", REPO, decrypt=decrypt)
    assert "nested" in secrets.unreadable and rules(check(secrets=secrets)) == {"env-unreadable"}


def test_staging_env_is_never_decrypted_inside_a_sandbox():
    calls = []

    def spy(text):
        calls.append(text)
        return decrypt(text)

    store = EnvStore({"default.env": "ENC:API_KEY=abcdef123456\n", "staging.env": "ENC:DB_PASS=stagingsecret1\n"})
    secrets = load_secret_values(store, ORG, "t", REPO, in_sandbox=True, decrypt=spy)
    assert list(secrets.unreadable) == ["staging.env"] and "stagingsecret1" not in secrets.values
    assert calls == ["ENC:API_KEY=abcdef123456\n"]
    assert "never read inside a sandbox" in secrets.unreadable["staging.env"]


def test_a_project_without_env_files_checks_no_secrets():
    secrets = load_secret_values(EnvStore({}), ORG, "t", REPO, decrypt=decrypt)
    assert secrets.values == {} and check(secrets=secrets).passed


def test_project_vocabulary_is_a_warning_and_never_blocks():
    result = check("Ledger rows named zorblax_entries get rotated.")
    assert result.passed and [w.rule for w in result.warnings] == ["project-vocabulary"]
    assert "zorblax_entries" in result.warnings[0].message


def test_vocabulary_the_factory_also_uses_is_not_a_warning():
    factory = {**FACTORY_FILES, "docs/c.md": "zorblax_entries are fine here\n"}
    assert check("Ledger rows named zorblax_entries get rotated.", factory=factory).warnings == []


def test_every_hard_rule_is_reported_at_once_and_a_failed_check_is_not_passed():
    secrets = SecretValues(values={"hunter2-longer-secret": "API_KEY in default.env"})
    result = check(f"my-app uses hunter2-longer-secret\n{LINE_40}", secrets=secrets)
    assert rules(result) == {"project-name", "secret-value", "copied-line"} and not result.passed


def test_findings_are_capped_per_rule():
    project = {"a.txt": "\n".join(f"{'k' * 38}{n:02d}" for n in range(30))}
    draft = "\n".join(f"{'k' * 38}{n:02d}" for n in range(30))
    result = check(draft, project=project)
    assert len([f for f in result.refusals if f.rule == "copied-line"]) == 9 and "and 22 more" in result.refusals[-1].message


def test_a_binary_file_is_skipped_and_counted():
    project = {**PROJECT_FILES, "logo.bin": "\0\0" + LINE_40}
    result = check(LINE_40.upper(), project=project)
    assert result.passed and "1 binary files skipped" in " ".join(result.notes)


@pytest.mark.parametrize("text", ["see my-\napp here", "see my\u200b-app", "see \uff4d\uff59-app", "see M\u00adY_APP",
                                  "see my\u2060app", "see my\\_app here", "see my<wbr>-app here",
                                  "see my<x-wbr>-app here", "see my<!-- -->-app here",
                                  "see m\u0443-app here", "see my-\u03b1\u03c1\u03c1 here",
                                  "see <my-app> here", "see <myapp> here"])
def test_a_name_split_by_a_line_break_hidden_markup_or_lookalike_characters_is_refused(text):
    assert rules(check(text)) == {"project-name"}


def test_a_copied_line_is_found_when_only_spacing_around_punctuation_changes():
    project = {"src/orders.ts": "const ledger = orders.load ( account_id, currency );\n"}
    assert rules(check("const ledger = orders.load(account_id, currency);", project=project)) == {"copied-line"}
    compact = {"src/orders.ts": "const ledger = orders.load(account_id, currency);\n"}
    assert rules(check("const ledger = orders.load ( account_id , currency ) ;", project=compact)) == {"copied-line"}


def test_a_secret_spelled_with_hidden_characters_is_refused():
    secrets = SecretValues(values={SECRET: "API_KEY in default.env"})
    assert rules(check(f"key {SECRET[:6]}\u200b{SECRET[6:]}", secrets=secrets)) == {"secret-value"}
    assert rules(check(f"key {SECRET[:6]}  \n {SECRET[6:]}", secrets=secrets)) == {"secret-value"}
    assert rules(check(f"key {SECRET[:7]}\\{SECRET[7:]}", secrets=secrets)) == {"secret-value"}
    assert rules(check(f"key {SECRET[:6]}<wbr>{SECRET[6:]}", secrets=secrets)) == {"secret-value"}
    assert rules(check(f"key {SECRET.upper()}", secrets=secrets)) == {"secret-value"}
    assert rules(check(f"key {SECRET[:4].upper()}  \n {SECRET[4:]}", secrets=secrets)) == {"secret-value"}
    assert rules(check(f"key {SECRET[:6]} {SECRET[6:]}", secrets=secrets)) == set()
    assert rules(check(f"key {SECRET}", secrets=secrets)) == {"secret-value"}


def test_a_secret_with_spaces_or_markup_chars_is_still_refused():
    secrets = SecretValues(values={"alpha secret phrase": "PHRASE in default.env", "abc<tag>def": "TAG in default.env"})
    assert rules(check("alpha\n  secret phrase", secrets=secrets)) == {"secret-value"}
    assert rules(check("use abc<tag>def here", secrets=secrets)) == {"secret-value"}
    assert rules(check("alphasecretphrase", secrets=secrets)) == set()


def test_a_matched_line_that_holds_a_secret_shows_no_characters_at_all():
    secret_line = "token-line-with-secret-value-padding-padding"
    secrets = SecretValues(values={"token-line-with-secret": "TOKEN in default.env"})
    result = check(secret_line, project={"a.txt": f"{secret_line}\n"}, secrets=secrets)
    assert rules(result) == {"copied-line", "secret-value"}
    copied = next(f for f in result.refusals if f.rule == "copied-line")
    assert '("")' in copied.message and "token-li" not in " ".join(f.message for f in result.refusals)


def test_a_vocabulary_warning_is_not_produced_for_a_refused_draft():
    assert check(f"my-app zorblax_entries {LINE_40}").warnings == []


def test_an_unreadable_project_archive_or_factory_archive_raises_instead_of_passing():
    from sandbox.projects._github import ProjectGitHubError

    bad = sources()
    broken = type(bad)(project=lambda: ("c" * 40, b"not a tarball"), factory=bad.factory, secrets=bad.secrets)
    with pytest.raises(ProjectGitHubError, match="unreadable"):
        check_issue(issue(), repo=REPO, org=ORG, factory_repository=FACTORY, sources=broken)
    broken = type(bad)(project=bad.project, factory=lambda: b"junk", secrets=bad.secrets)
    with pytest.raises(ProjectGitHubError, match="unreadable"):
        check_issue(issue(), repo=REPO, org=ORG, factory_repository=FACTORY, sources=broken)
