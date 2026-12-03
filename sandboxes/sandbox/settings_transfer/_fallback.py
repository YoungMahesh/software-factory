"""Non-secret fallback defaults; imported policies never modify active enrollments."""
from pydantic import ValidationError
from sandbox.model_fallback import Policy
from ._plan import FieldChange, SectionPlan, Skipped, change_of

ID = "model_fallback"
LABEL = "Model Fallback"


def export(store):
    return store.get_fallback_policy().model_dump()


def _rules_text(rules) -> str:
    if not rules:
        return "None"
    return "; ".join(
        f"{rule.provider}/{rule.model} -> {', '.join(f'{choice.instance_id}:{choice.model}' for choice in rule.sequence)}"
        for rule in rules
    )


def plan(store, incoming):
    current = store.get_fallback_policy()
    try:
        target = Policy.model_validate(incoming)
    except ValidationError:
        return SectionPlan(ID, LABEL, "unchanged", skipped=[Skipped(LABEL, "The fallback policy is invalid; existing defaults are retained.")])
    status = "unchanged" if target == current else "new" if current == Policy() else "changed"
    fields = [FieldChange(name, label, getattr(current, name), getattr(target, name),
                          change_of(getattr(current, name), getattr(target, name)))
              for name, label in (("enabled", "Enable fallback defaults"),)]
    fields.append(FieldChange("rules", "Fallback sequences", _rules_text(current.rules), _rules_text(target.rules),
                              change_of(current.rules, target.rules)))
    result = SectionPlan(ID, LABEL, status, fields=fields,
                         warnings=["Sign-in availability is checked in the destination sandbox at enrollment. Existing enrollments are unchanged."])
    if status != "unchanged":
        result.apply = lambda: store.save_fallback_policy(target)
    return result
