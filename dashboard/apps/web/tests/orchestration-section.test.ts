import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { ApplyResultsList, DriftNotice, RawYamlEditor, SchemaField, diff } from "@/components/settings/orchestration-section";

describe("Orchestration Spec controls", () => {
  it("renders nested controls from a schema with referenced role definitions", () => {
    const html = renderToStaticMarkup(createElement(SchemaField, {
      name: "roles",
      schema: { type: "object", additionalProperties: { $ref: "#/$defs/Role" } },
      definitions: {
        Role: { type: "object", properties: { delegate: { $ref: "#/$defs/Delegate" } } },
        Delegate: { type: "object", properties: { provider: { type: "string" }, model: { type: "string" }, effort: { type: "string" } } },
      },
      value: { lookup: { delegate: { provider: "codex", model: "gpt-6-luna", effort: "medium" } } },
      path: ["subagents", "roles"],
      onChange: vi.fn(),
    }));

    expect(html).toContain("lookup");
    expect(html).toContain("Provider");
    expect(html).toContain("gpt-6-luna");
    expect(html).toContain("medium");
  });

  it("shows a diff for a Customized Section whose Built-in Default changed", () => {
    const html = renderToStaticMarkup(createElement(DriftNotice, {
      savedYaml: "prompts:\n  value: old",
      defaultYaml: "prompts:\n  value: new",
    }));
    expect(html).toContain("Built-in Default changed");
    expect(html).toContain("-   value: old");
    expect(html).toContain("+   value: new");
    expect(diff("same", "same")).toContain("--- saved/default");
  });

  it("renders the raw YAML editor, validation path, file controls, and both comparisons", () => {
    const html = renderToStaticMarkup(createElement(RawYamlEditor, {
      raw: "subagents: {}",
      storedYaml: "subagents:\n  roles: {}",
      defaultYaml: "subagents:\n  roles:\n    default: {}",
      validation: { valid: false, errors: [{ section: "subagents", path: "subagents.roles.default.delegate.model", message: "Field required" }] },
      saving: false,
      onChange: vi.fn(),
      onValidate: vi.fn(),
      onSave: vi.fn(),
    }));
    expect(html).toContain('aria-label="Orchestration Spec YAML"');
    expect(html).toContain("Validate YAML");
    expect(html).toContain("Save YAML");
    expect(html).toContain("Download");
    expect(html).toContain("Upload");
    expect(html).toContain("<strong>subagents</strong> · subagents.roles.default.delegate.model: Field required");
    expect(html).toContain("Diff against stored spec");
    expect(html).toContain("Diff against Built-in Default");
  });

  it("renders every Apply effect bucket for each sandbox", () => {
    const html = renderToStaticMarkup(createElement(ApplyResultsList, { results: [{
      sandbox: { id: "sbx-1", name: "builder" }, ok: true, applied: ["writing_model"],
      needs_new_session: ["subagents"], needs_relaunch: ["opencode"], needs_new_sandbox: ["t3"],
      message: "Live patch applied.",
    }] }));
    expect(html).toContain("builder");
    expect(html).toContain("Applied: writing_model");
    expect(html).toContain("Needs new session: subagents");
    expect(html).toContain("Needs relaunch: opencode");
    expect(html).toContain("Needs new sandbox: t3");
  });
});
