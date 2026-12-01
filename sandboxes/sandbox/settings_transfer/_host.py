"""Host defaults: every exportable, non-secret key of the Host Configuration registry, enumerated generically."""

from sandbox.host_config import HostConfig, Rejected
from sandbox.host_config._transfer import exportable_keys, replace_settings, stored_settings

from ._plan import FieldChange, SectionPlan, Skipped, change_of

ID = "host_settings"
LABEL = "Host defaults"


def export(config: HostConfig) -> dict:
    return stored_settings(config)


def plan(config: HostConfig, incoming: dict) -> SectionPlan:
    keys = {key.name: key for key in exportable_keys(config)}
    current = stored_settings(config)
    accepted: dict[str, str] = {}
    kept: set[str] = set()
    skipped: list[Skipped] = []
    for name, value in incoming.items():
        try:
            key = config.registry.get(name)
        except KeyError:
            skipped.append(Skipped(name, "This Factory does not know this setting."))
            continue
        label = key.label
        if key.secret:
            skipped.append(Skipped(label, "Credentials are never imported."))
        elif name not in keys:
            skipped.append(Skipped(label, "This setting is not part of a Settings Export."))
        elif not isinstance(value, str):
            skipped.append(Skipped(label, "The value must be text."))
        else:
            try:
                accepted[name] = key.validate(value)
            except Rejected as exc:
                skipped.append(Skipped(label, str(exc)))
            else:
                continue
        if name in keys:
            kept.add(name)
    # Replace, never merge: a setting the file lacks is cleared, except one the file carried but could not validate.
    target = {name: value for name, value in current.items() if name in kept} | accepted
    fields = [
        FieldChange(name, keys[name].label, current.get(name), target.get(name),
                    change_of(current.get(name), target.get(name), has_current=name in current, has_incoming=name in target))
        for name in keys if name in current or name in target
    ]
    status = "unchanged" if target == current else ("changed" if current else "new")
    result = SectionPlan(ID, LABEL, status, fields=fields, skipped=skipped)
    if status != "unchanged":
        dropped = {name for name in current if name not in target}
        result.apply = lambda: replace_settings(config, accepted, dropped)
    return result

