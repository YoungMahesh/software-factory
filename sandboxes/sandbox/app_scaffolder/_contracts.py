"""Public request, result, and cloud option contracts for the App Scaffolder."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sandbox.app_scaffolder._features import AdoptedFeature
from sandbox.app_scaffolder._release import TemplateRelease


@dataclass
class CloudWiringOptions:
    """Opt-in cloud automation options executed after local template scaffolding."""

    github: bool = False
    public_repo: bool = False
    repo_name: str | None = None
    provision_db: bool = False
    provision_s3: bool = False
    deploy: bool = False
    subdomain: str | None = None
    base_domain: str | None = None
    skip_migrate: bool = False


@dataclass
class AppScaffoldRequest:
    """Configuration options controlling App Template materialization."""

    project_name: str
    project_dir: Path
    mobile_app: bool = False
    db: bool = True
    auth: bool = True
    skills: bool = True
    install: bool = True
    git: bool = True
    force: bool = False
    template_dir: Path | None = None
    skills_source_dir: Path | None = None


@dataclass
class AppScaffoldResult:
    """Result summary emitted after materializing an application workspace."""

    project_name: str
    project_dir: Path
    mobile_app: bool
    db: bool
    auth: bool
    skills: bool
    installed_deps: bool
    git_initialized: bool
    git_committed: bool
    reused_existing_git: bool
    template_dir: Path
    template_release: TemplateRelease | None
    template_release_error: str | None
    git_commit: str | None
    git_branch: str | None
    features: tuple[AdoptedFeature, ...] = ()
    install_message: str | None = None
    install_notes: tuple[str, ...] = ()
    payload_resynced: tuple[str, ...] = ()
