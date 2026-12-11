"""`modal-sandbox reservation`: hold the Live Factory, Staging Factory, or Factory Host while work is in progress (ADR 0187).

Commands read the session reservation from FACTORY_RESERVATION_ID and FACTORY_RESERVATION_TOKEN. The token is printed
only by `acquire` and `takeover`; keep it out of logs and shared transcripts.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys

from ._guard import BLOCKED_EXIT_STATUS, OWNER_ENV, RESERVATION_ID_ENV, RESERVATION_TOKEN_ENV, is_blocked
from ._ledger import DEFAULT_TTL_SECONDS, ReservationError
from ._remote import resolve_transport
from ._scopes import SCOPES

COMMANDS = ("status", "acquire", "renew", "release", "takeover")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="modal-sandbox reservation",
        description=(
            "Reserve the Live Factory, the Staging Factory, or the whole Factory Host while you deploy, verify, "
            "or restore it. Live and Staging reservations can coexist; a Factory Host reservation conflicts with both."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    status = commands.add_parser("status", help="List active and stale reservations.")
    status.add_argument("--scope", choices=sorted(SCOPES))

    acquire = commands.add_parser("acquire", help="Reserve a scope and print its id and token once.")
    _add_owner_and_ttl(acquire)
    acquire.add_argument("--scope", required=True, choices=sorted(SCOPES))
    acquire.add_argument("--purpose", required=True, help="What the work is, shown to other agents when they are refused.")

    renew = commands.add_parser("renew", help="Extend a reservation's heartbeat.")
    renew.add_argument("reservation_id", nargs="?", help=f"Defaults to ${RESERVATION_ID_ENV}.")
    renew.add_argument("--ttl-minutes", type=int, default=DEFAULT_TTL_SECONDS // 60)

    release = commands.add_parser("release", help="Release a reservation when its work is finished.")
    release.add_argument("reservation_id", nargs="?", help=f"Defaults to ${RESERVATION_ID_ENV}.")

    takeover = commands.add_parser("takeover", help="Replace a stale reservation after confirming its work stopped.")
    takeover.add_argument("reservation_id")
    takeover.add_argument("--purpose", required=True)
    _add_owner_and_ttl(takeover)
    takeover.add_argument(
        "--confirm-previous-work-stopped",
        action="store_true",
        help="Required. Confirm that the previous holder's deploy, verification or restore has stopped.",
    )
    return parser


def _add_owner_and_ttl(command: argparse.ArgumentParser) -> None:
    command.add_argument("--owner", help=f"Who holds the reservation (defaults to ${OWNER_ENV} or this process).")
    command.add_argument("--ttl-minutes", type=int, default=DEFAULT_TTL_SECONDS // 60,
                         help="Minutes without a heartbeat before the reservation is stale (default 30).")


def run(args: argparse.Namespace, ledger) -> dict:
    ttl = args.ttl_minutes * 60 if hasattr(args, "ttl_minutes") else DEFAULT_TTL_SECONDS
    if args.command == "status":
        return {"reservations": ledger.status(scope=args.scope)}
    if args.command == "acquire":
        return ledger.acquire(scope=args.scope, owner=_owner(args), purpose=args.purpose, ttl_seconds=ttl)
    if args.command == "renew":
        reservation_id, token = _session(args)
        return ledger.renew(reservation_id=reservation_id, token=token, ttl_seconds=ttl)
    if args.command == "release":
        reservation_id, token = _session(args)
        return ledger.release(reservation_id=reservation_id, token=token)
    if args.command == "takeover":
        return ledger.takeover(
            reservation_id=args.reservation_id, owner=_owner(args), purpose=args.purpose,
            ttl_seconds=ttl, confirmed=args.confirm_previous_work_stopped,
        )
    raise ValueError(f"Unknown reservation command {args.command!r}.")


def _owner(args: argparse.Namespace) -> str:
    return args.owner or os.environ.get(OWNER_ENV, "").strip() or f"pid {os.getpid()} on {socket.gethostname()}"


def _session(args: argparse.Namespace) -> tuple[str, str]:
    reservation_id = args.reservation_id or os.environ.get(RESERVATION_ID_ENV, "").strip()
    token = os.environ.get(RESERVATION_TOKEN_ENV, "")
    if not reservation_id:
        raise ValueError(f"Pass a reservation id or set {RESERVATION_ID_ENV}.")
    if not token:
        raise ValueError(f"Set {RESERVATION_TOKEN_ENV} to the token printed by `acquire`.")
    return reservation_id, token


def main(argv: list[str] | None = None, *, ledger=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = run(args, ledger if ledger is not None else resolve_transport())
    except ReservationError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return BLOCKED_EXIT_STATUS if is_blocked(exc) else 1
    except ValueError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.command == "acquire":
        print(
            f"Run commands under this reservation with {RESERVATION_ID_ENV}={result['id']} and "
            f"{RESERVATION_TOKEN_ENV}=<token above>. Renew it with `modal-sandbox reservation renew` while work runs.",
            file=sys.stderr,
        )
    return 0
