"""In-memory adapters for the Profile Pool seams, shared by every pool, login, quota and launch test."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from sandbox.apps._store import FactoryStateStore

RUNNING, FINISHED, ABSENT, MISMATCHED, UNKNOWN = "running", "finished", "absent", "mismatched", "unknown"
PREFIXES = {"codex": ("CODEX_PROFILE_VOLUME_PREFIX", "profiles"), "claude": ("CLAUDE_PROFILE_VOLUME_PREFIX", "claude-profiles")}
OWNER = "/owner.json"


class MemoryVolume:
    """A Modal Volume that keeps its files in a dict."""

    def __init__(self, key):
        self.object_id, self.files = str(key), {}
        self.upload_error = False
        self.mounts = []
        self.on_hydrate = None

    def hydrate(self):
        if self.on_hydrate:
            self.on_hydrate(self)

    def listdir(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        return [SimpleNamespace(path=path)]

    def read_file(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        return [self.files[path]]

    def remove_file(self, path, recursive=False):
        if path not in self.files:
            raise FileNotFoundError(path)
        del self.files[path]

    def with_mount_options(self, **options):
        self.mounts.append(options)
        return self

    @contextmanager
    def batch_upload(self, **kwargs):
        volume = self

        class Upload:
            def put_file(self, stream, path, mode):
                assert mode == 0o600
                if volume.upload_error:
                    raise OSError("private failure detail")
                volume.files[path] = stream.read()

        yield Upload()


class MemoryBackend:
    """Modal workspaces, Volumes, sandbox liveness and the clock, all controllable from a test."""

    def __init__(self, profiles=None, active="one"):
        self.profiles = profiles or {"one": "dev", "two": "prod"}
        self.active = active
        self.volumes, self.sandboxes, self.default_liveness = {}, {}, RUNNING
        self.script = []  # liveness answers handed out first, in order, before `sandboxes` is consulted
        self.skew = timedelta()
        self.lookups = []

    def now(self):
        return datetime.now(timezone.utc) + self.skew

    def advance(self, **delta):
        self.skew += timedelta(**delta)

    def active_profile(self):
        return self.active

    def resolve_scope(self, profile):
        profile = profile or self.active
        if profile == "all" or (profile and profile not in self.profiles):
            raise ValueError("Choose one configured Modal Profile")
        return profile, self.profiles.get(profile) or "main", profile

    def open_volume(self, name, *, client, environment, create=False):
        # A Volume belongs to its workspace, however the caller's client names it: aliases share one object.
        workspace = next((profile for profile, env in self.profiles.items() if env == environment), client)
        key = (workspace, environment, name)
        return self.volumes.setdefault(key, MemoryVolume(key))

    def sandbox_liveness(self, owner, *, client, environment, tag):
        self.lookups.append((owner["name"], client, environment, tag))
        if self.script:
            return self.script.pop(0)
        return self.sandboxes.get(owner["name"], self.default_liveness)


class Harness:
    """One provider's Profile Pool over a real FactoryStateStore and an in-memory backend."""

    def __init__(self, provider, store, backend, prefix):
        self.provider, self.store, self.backend, self.prefix = provider, store, backend, prefix
        self.pool = store.profile_pool(provider)

    def volume(self, label="A", profile="one", testing=False):
        self.pool.status({"profile": profile, "testing": testing})  # creates the pool's volumes
        environment = self.backend.profiles[profile]
        return self.backend.volumes[(profile, environment, ("test-" if testing else "") + f"{self.prefix}-{label.lower()}")]

    def begin(self, label="A", scope=None):
        return self.pool.begin_login(scope or {}, label)

    def hold(self, attempt_id, label="A", scope=None):
        return self.pool.login(scope or {}, label, attempt_id)

    def status(self, scope=None):
        return self.pool.status(scope or {})

    def claim(self, name="ghost", app="repo", scope=None):
        return self.pool.claim_for_sandbox(scope or {}, name=name, app=app)

    def write_owner(self, volume, record):
        import json
        volume.files[OWNER] = json.dumps(record).encode()

    @property
    def volumes(self):
        return self.backend.volumes


def build_harness(provider, tmp_path, monkeypatch):
    env, prefix = PREFIXES[provider]
    monkeypatch.setenv(env, prefix)
    backend = MemoryBackend()
    store = FactoryStateStore(tmp_path)
    store.profile_backend = backend
    return Harness(provider, store, backend, prefix)
