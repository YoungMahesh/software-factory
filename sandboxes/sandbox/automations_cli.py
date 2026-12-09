"""Sandbox-facing registration client for Factory Automation Tasks."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


urlopen = build_opener(_NoRedirect()).open


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="modal-sandbox automations",
        description="Register or check Factory Automation Tasks from a development sandbox.",
        epilog=(
            "Dashboard setup: create a repository-scoped credential in Automations → Saved tasks, then set\n"
            "FACTORY_AUTOMATIONS_URL=https://<factory-host>/api/automations,\n"
            "FACTORY_AUTOMATION_CREDENTIAL_ID=<credential-id>, and\n"
            "FACTORY_AUTOMATION_CREDENTIAL=<secret>. Keep the secret private.\n"
            "Registration JSON uses the Saved-task fields (name, repo, skill, prompt, files, dockerfile,\n"
            "required_tools, schedule_time, deadline_minutes, models). Issue labels are retired."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="action", required=True)
    register = commands.add_parser("register", help="Register a task JSON file and run its check")
    register.add_argument("task_json", type=Path, help="Path to a JSON task specification")
    register.add_argument("--skill-file", type=Path, default=None, help="Optional local skill file to bundle with the task")
    check = commands.add_parser("check", help="Check an already registered task")
    check.add_argument("task_id", help="Task ID returned by register")
    return parser


def _configuration() -> tuple[str, str, str]:
    endpoint = os.environ.get("FACTORY_AUTOMATIONS_URL", "").rstrip("/")
    credential_id = os.environ.get("FACTORY_AUTOMATION_CREDENTIAL_ID", "")
    credential = os.environ.get("FACTORY_AUTOMATION_CREDENTIAL", "")
    missing = [name for name, value in (
        ("FACTORY_AUTOMATIONS_URL", endpoint),
        ("FACTORY_AUTOMATION_CREDENTIAL_ID", credential_id),
        ("FACTORY_AUTOMATION_CREDENTIAL", credential),
    ) if not value]
    if missing:
        raise ValueError("Missing required environment variables: " + ", ".join(missing))
    parsed = urlsplit(endpoint)
    local = parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    if ((parsed.scheme != "https" and not local) or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment or parsed.path != "/api/automations"):
        raise ValueError("FACTORY_AUTOMATIONS_URL must be an HTTPS /api/automations endpoint (HTTP is allowed on loopback)")
    return endpoint, credential_id, credential


def _request(url: str, method: str, body: dict | None, credential_id: str, credential: str) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = Request(url, data=data, method=method, headers={
        "Accept": "application/json",
        "X-Automation-Credential-Id": credential_id,
        "X-Automation-Credential": credential,
        **({"Content-Type": "application/json"} if data is not None else {}),
    })
    try:
        with urlopen(req, timeout=60) as response:
            payload = response.read(2 * 1024 * 1024)
    except HTTPError as exc:
        raise RuntimeError(f"Factory Backend request failed with HTTP {exc.code}") from None
    except (URLError, TimeoutError):
        # Do not render request headers or the configured credential in diagnostics.
        raise RuntimeError("Could not reach the Factory Backend") from None
    try: return json.loads(payload.decode().replace(credential, "[REDACTED]"))
    except (UnicodeDecodeError, json.JSONDecodeError): raise RuntimeError("Factory Backend returned invalid JSON") from None


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    try:
        endpoint, credential_id, credential = _configuration()
        if args.action == "register":
            spec = json.loads(args.task_json.read_text(encoding="utf-8"))
            if not isinstance(spec, dict): raise ValueError("Task JSON must contain an object")
            if args.skill_file is not None:
                skill_text = args.skill_file.read_text(encoding="utf-8")
                files = dict(spec.get("files") or {})
                bundle_name = f"skills/{args.skill_file.name}"
                files[bundle_name] = skill_text
                spec["files"] = files
                if not spec.get("skill"):
                    spec["skill"] = f"Follow the bundled skill in /state/task-inputs/{bundle_name}."
            created = _request(endpoint, "POST", spec, credential_id, credential)
            print(json.dumps({"registration": created}, indent=2))
            task_id = created.get("id")
            if not task_id: raise RuntimeError("Registration response did not include a task ID")
            checked = _request(f"{endpoint}/{quote(str(task_id), safe='')}/check", "POST", None, credential_id, credential)
            print(json.dumps({"check": checked}, indent=2))
        else:
            checked = _request(f"{endpoint}/{quote(args.task_id, safe='')}/check", "POST", None, credential_id, credential)
            print(json.dumps(checked, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Automation {args.action} failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
