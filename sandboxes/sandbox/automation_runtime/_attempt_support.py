"""Small attempt bookkeeping operations shared by the runtime executor."""

from ._sink import RunSink
from ._state import get_attr_or_key


def quota_identity(credentials, entry):
    if hasattr(credentials, "quota_key"):
        return credentials.quota_key(entry)
    return str(get_attr_or_key(entry, "provider") or ""), str(get_attr_or_key(entry, "sign_in_id") or "")


def record_attempt(sink: RunSink, run, fence, container, attempts, index, outcome, t3_run, selection=None):
    row = {"index": index + 1, "run_id": t3_run, "status": outcome.status,
           "failure_class": outcome.failure_class, "failure_code": outcome.failure_code,
           "quota_exhausted": outcome.quota_exhausted}
    if selection is not None:
        row.update(provider=selection.provider, model=selection.model, sign_in_id=selection.sign_in_id)
    attempts.append(row)
    sink.save_meta(container, {"attempts": attempts})
    sink.persist(run, fence, attempts=attempts)


def skip_attempt(sink: RunSink, run, fence, container, attempts, index, selection, reason, quota_exhausted):
    row = {"index": index + 1, "run_id": None, "status": "skipped", "failure_class": reason,
           "failure_code": reason, "quota_exhausted": quota_exhausted, "provider": selection.provider,
           "model": selection.model, "sign_in_id": selection.sign_in_id}
    attempts.append(row)
    sink.save_meta(container, {"attempts": attempts, "attempt_start": index + 1})
    sink.persist(run, fence, attempts=attempts)
    sink.log(run, fence, f"Skipped fallback {selection.provider}/{selection.model}: {reason}")
