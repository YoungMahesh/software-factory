"""Operator-visible fallback contracts; runtime state stays inside its sandbox."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=80)
    instance_id: str = Field(min_length=1, max_length=160)
    model: str = Field(min_length=1, max_length=160)
    options: dict[str, str | bool] = Field(default_factory=dict, max_length=12)

    def selection(self) -> dict:
        return {"instanceId": self.instance_id, "model": self.model, "options": self.options}


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=160)
    sequence: list[Choice] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def unique_choices(self):
        keys = [(c.instance_id, c.model) for c in self.sequence]
        if len(keys) != len(set(keys)):
            raise ValueError("A fallback sequence cannot contain duplicate choices")
        return self


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    rules: list[Rule] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique_rules(self):
        keys = [(r.provider, r.model) for r in self.rules]
        if len(keys) != len(set(keys)):
            raise ValueError("Only one fallback rule is allowed per starting Provider/model")
        return self


class EnrollmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["default", "off", "custom"] = "default"
    sequence: list[Choice] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def check_sequence(self):
        if self.mode == "custom" and not self.sequence:
            raise ValueError("Choose at least one custom fallback")
        if self.mode != "custom" and self.sequence:
            raise ValueError("Only Custom accepts a fallback sequence")
        return self


def resolve_sequence(request: EnrollmentRequest, policy: Policy, provider: str, model: str) -> list[Choice]:
    if request.mode == "off":
        return []
    if request.mode == "custom":
        return Rule(provider=provider, model=model, sequence=request.sequence).sequence
    if policy.enabled:
        return next((rule.sequence for rule in policy.rules if (rule.provider, rule.model) == (provider, model)), [])
    return []
