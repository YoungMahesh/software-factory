"""Deep interface for Modal Profiles: list, add, replace a token, choose the default, and remove.

The token secret is write-only. A save is verified against Modal first and stores nothing when verification fails;
the first read imports ``MODAL_TOKENS`` once and the store is authoritative from then on.
"""

import logging
import os
from collections.abc import Mapping

from . import _modal_model as model
from . import _state
from ._errors import Conflict, Rejected, Unavailable, UnknownProfile
from ._modal_usage import ModalProbe, Probe, remote_blockers, workspace_blockers
from ._modal_verify import Verifier, verify_with_modal
from ._state import ModalProfileEntry, Record

logger = logging.getLogger(__name__)

ENVIRONMENT_VARIABLES = ("MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET", "MODAL_ENVIRONMENT")


def _import_tokens(record: Record, environ: Mapping[str, str]) -> None:
    """Import the MODAL_TOKENS profiles offline, once; the one flagged ``active`` (else the first) is the default."""
    if record.modal_seeded:
        return
    record.modal_seeded = True
    if record.modal_profiles:
        return
    from sandbox.profiles import parse_modal_tokens_data

    parsed = parse_modal_tokens_data(environ.get("MODAL_TOKENS", ""))
    for name, data in parsed.items():
        try:
            record.modal_profiles.append(ModalProfileEntry(
                name=model.profile_name(name), token_id=data["token_id"], token_secret=data["token_secret"],
                environment=model.environment_name(data.get("environment")), imported=True,
            ))
        except Rejected:
            # The name is not a secret; the credentials are never logged.
            logger.warning("Ignoring MODAL_TOKENS profile %r: its name or environment is not valid here.", name)
            continue
        if data.get("active") is True and not any(p.default for p in record.modal_profiles):
            record.modal_profiles[-1].default = True
    if record.modal_profiles and not any(profile.default for profile in record.modal_profiles):
        record.modal_profiles[0].default = True


def _without(message: str, *secrets: str) -> str:
    """A verifier's message must be fixed text; drop it if it somehow carries a submitted credential."""
    return "The credentials were refused." if any(item and item in message for item in secrets) else message


class ModalProfiles:
    def __init__(self, store=None, verifier: Verifier | None = None, probe: Probe | None = None, environ: Mapping[str, str] | None = None):
        if store is None:
            from sandbox.apps._store import get_default_store
            store = get_default_store()
        self.store = store
        self._verifier = verifier or verify_with_modal
        self._probe = probe or ModalProbe()
        self._environ = environ

    # -- reads ----------------------------------------------------------------------------------------------
    def entries(self) -> list[ModalProfileEntry]:
        """Every stored profile, secrets included: for the code that builds Modal clients, never for a response."""
        with self.store._tx(read_only=True) as conn:
            record = self.store._db_get_singleton(conn, _state.CREDENTIALS_RECORD, Record)
        if record is not None and record.modal_seeded:
            return list(record.modal_profiles)
        environ = os.environ if self._environ is None else self._environ

        def transition(current: Record) -> list[ModalProfileEntry]:
            _import_tokens(current, environ)
            return list(current.modal_profiles)

        return _state.modify(self.store, _state.CREDENTIALS_RECORD, transition)

    def default_name(self) -> str | None:
        return next((entry.name for entry in self.entries() if entry.default), None)

    def overview(self) -> dict:
        entries = self.entries()
        return {"profiles": [model.view(entry) for entry in entries], "default": next((e.name for e in entries if e.default), None)}

    # -- writes ---------------------------------------------------------------------------------------------
    def _verify(self, token_id: str, token_secret: str) -> None:
        """Ask Modal before anything is stored, outside any transaction; a failure leaves the stored profiles alone."""
        try:
            self._verifier(token_id, token_secret)
        except Rejected as exc:
            raise Rejected(_without(str(exc), token_id, token_secret)) from None
        except Unavailable as exc:
            raise Unavailable(_without(str(exc), token_id, token_secret)) from None
        except Exception:
            raise Unavailable("These credentials could not be checked. Try again.") from None

    def _change(self, transition):
        result = _state.modify(self.store, _state.CREDENTIALS_RECORD, transition)
        self._changed()
        return result

    def _changed(self) -> None:
        """Cached Modal clients hold the old tokens; the process environment follows the default profile."""
        from sandbox.profiles import clear_client_cache

        clear_client_cache()
        self.apply_to_environment()

    def add(self, name: str, token_id: str, token_secret: str, environment: str | None = None) -> dict:
        name = model.profile_name(name)
        token_id, token_secret = model.token_pair(token_id, token_secret)
        environment = model.environment_name(environment)
        if any(entry.name == name for entry in self.entries()):
            raise Conflict("A Modal Profile with this name already exists. Names cannot be changed; choose another.")
        self._verify(token_id, token_secret)

        def store(record: Record) -> None:
            if any(entry.name == name for entry in record.modal_profiles):
                raise Conflict("A Modal Profile with this name already exists. Names cannot be changed; choose another.")
            # The first profile is the default, so exactly one profile is always the default.
            record.modal_profiles.append(ModalProfileEntry(
                name=name, token_id=token_id, token_secret=token_secret, environment=environment,
                default=not record.modal_profiles,
            ))

        self._change(store)
        return self.overview()

    def update_token(self, name: str, token_id: str, token_secret: str) -> dict:
        token_id, token_secret = model.token_pair(token_id, token_secret)
        self._require(name)
        self._verify(token_id, token_secret)

        def replace(record: Record) -> None:
            entry = _find(record, name)
            entry.token_id, entry.token_secret = token_id, token_secret
            entry.imported, entry.updated_at = False, _state.now_iso()

        self._change(replace)
        return self.overview()

    def set_default(self, name: str) -> dict:
        self._require(name)

        def choose(record: Record) -> None:
            _find(record, name)
            for entry in record.modal_profiles:
                entry.default = entry.name == name

        self._change(choose)
        return self.overview()

    def remove(self, name: str) -> dict:
        entries = self.entries()
        target = next((entry for entry in entries if entry.name == name), None)
        if target is None:
            raise UnknownProfile(name)
        if target.default and len(entries) > 1:
            raise Conflict("This is the default Modal Profile. Choose another default before removing it.")
        default = next((entry.name for entry in entries if entry.default), None)
        blockers = workspace_blockers(self.store, name, default) + remote_blockers(self.store, name, self._probe)
        self._refuse(name, blockers)

        def drop(record: Record) -> ModalProfileEntry:
            # Read from Modal first, so look again at the store's own records, which a launch may have just written.
            self._refuse(name, workspace_blockers(self.store, name, default))
            entry = _find(record, name)
            record.modal_profiles.remove(entry)
            return entry

        removed = self._change(drop)
        self.apply_to_environment(removed)
        return self.overview()

    def _refuse(self, name: str, blockers: list[str]) -> None:
        if blockers:
            raise Conflict(f"Modal Profile “{name}” is still used by {'; '.join(blockers)}. Remove it once nothing uses it.")

    def _require(self, name: str) -> None:
        if not any(entry.name == name for entry in self.entries()):
            raise UnknownProfile(name)

    # -- process environment --------------------------------------------------------------------------------
    def apply_to_environment(self, removed: ModalProfileEntry | None = None) -> None:
        """Make the stored default profile the process's Modal credentials, replacing whatever the environment held.

        With no default left, only values that came from the profile just removed are dropped.
        """
        default = next((entry for entry in self.entries() if entry.default), None)
        if default is not None:
            os.environ["MODAL_TOKEN_ID"] = default.token_id
            os.environ["MODAL_TOKEN_SECRET"] = default.token_secret
            os.environ["MODAL_ENVIRONMENT"] = default.environment or model.DEFAULT_ENVIRONMENT
        elif removed is not None:
            for variable, value in (("MODAL_TOKEN_ID", removed.token_id), ("MODAL_TOKEN_SECRET", removed.token_secret)):
                if os.environ.get(variable) == value:
                    del os.environ[variable]
            if os.environ.get("MODAL_ENVIRONMENT") == (removed.environment or model.DEFAULT_ENVIRONMENT):
                os.environ.pop("MODAL_ENVIRONMENT", None)


def _find(record: Record, name: str) -> ModalProfileEntry:
    for entry in record.modal_profiles:
        if entry.name == name:
            return entry
    raise UnknownProfile(name)
