"""The Quota Refresher policy: Ping Settings, Ping Interval, and No-ping Period."""

from pydantic import ValidationError

from sandbox.quotas._policy import NoPingPeriod, PingSettings, QuotaPolicy, describe_policy_change

from ._plan import FieldChange, SectionPlan, Skipped, change_of

ID = "quota_refresher"
LABEL = "Quota Refresher"
IMPORT_SUMMARY = "Imported settings"
_PROVIDERS = {"codex": "Codex", "claude": "Claude", "antigravity": "Antigravity", "opencode": "OpenCode"}
_KNOWN = {"ping", "interval_minutes", "no_ping"}


def export(store) -> dict:
    return store.get_quota_state().policy.model_dump()


def _reason(exc: ValidationError) -> str:
    message = str(exc.errors()[0].get("msg", "")).removeprefix("Value error, ")
    return message[:1].upper() + message[1:] + ("" if message.endswith(".") else ".")


def _no_ping_text(period: NoPingPeriod) -> str:
    return f"{period.start}-{period.end} {period.timezone}" + ("" if period.enabled else " (off)")


def plan(store, incoming: dict) -> SectionPlan:
    current = store.get_quota_state().policy
    skipped = [Skipped(name, "This Factory does not know this setting.") for name in incoming if name not in _KNOWN]
    ping_in = incoming.get("ping", {})
    if not isinstance(ping_in, dict):
        skipped.append(Skipped("Ping Settings", "The value must be an object of on/off switches."))
        ping_in = current.ping.model_dump()
    ping = {}
    for name in ping_in:
        label = _PROVIDERS.get(name)
        if label is None:
            skipped.append(Skipped(f"Ping Setting {name}", "This Factory has no such Provider."))
        elif not isinstance(ping_in[name], bool):
            skipped.append(Skipped(f"{label} Ping Setting", "The value must be on or off."))
            ping[name] = getattr(current.ping, name)
        else:
            ping[name] = ping_in[name]
    interval = incoming.get("interval_minutes", QuotaPolicy().interval_minutes)
    try:
        QuotaPolicy(interval_minutes=interval)
    except ValidationError as exc:
        skipped.append(Skipped("Ping Interval", _reason(exc)))
        interval = current.interval_minutes
    no_ping_in = incoming.get("no_ping", {})
    no_ping = current.no_ping
    if not isinstance(no_ping_in, dict):
        skipped.append(Skipped("No-ping Period", "The value must be an object."))
    else:
        try:
            no_ping = NoPingPeriod(**{k: v for k, v in no_ping_in.items() if k in NoPingPeriod.model_fields})
        except ValidationError as exc:
            skipped.append(Skipped("No-ping Period", _reason(exc)))
    target = QuotaPolicy(ping=PingSettings(**ping), interval_minutes=interval, no_ping=no_ping)

    fields = [
        FieldChange(f"ping.{name}", f"{label} Ping Setting", getattr(current.ping, name), getattr(target.ping, name),
                    change_of(getattr(current.ping, name), getattr(target.ping, name)))
        for name, label in _PROVIDERS.items()
    ] + [
        FieldChange("interval_minutes", "Ping Interval", current.interval_minutes, target.interval_minutes,
                    change_of(current.interval_minutes, target.interval_minutes)),
        FieldChange("no_ping", "No-ping Period", _no_ping_text(current.no_ping), _no_ping_text(target.no_ping),
                    change_of(current.no_ping, target.no_ping)),
    ]
    status = "unchanged" if target == current else ("new" if current == QuotaPolicy() else "changed")
    result = SectionPlan(ID, LABEL, status, fields=fields, skipped=skipped)
    if status != "unchanged":
        summary = f"{IMPORT_SUMMARY}: {describe_policy_change(current, target)}"
        result.apply = lambda: store.set_quota_policy(target, change_summary=summary)
    return result
