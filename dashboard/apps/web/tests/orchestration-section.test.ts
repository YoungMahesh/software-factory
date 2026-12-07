import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApplyResultsList, DriftNotice, RawYamlEditor, SchemaField, diff } from "@/components/settings/orchestration-section";
import {
  buildSubagentsWithDefaultModel,
  canonicalEqual,
  nextEffortForModel,
  saveGeneralSpecViaSpec,
  savePromptsViaSpec,
  saveWritingModelViaSpec,
  scaffoldSchemaValue,
} from "@/lib/agent-config";

afterEach(() => {
  vi.unstubAllGlobals();
});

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
    expect(html).toContain("Add role");
  });

  it("handles nullable arrays, open additionalProperties maps, string/boolean options, and multiline prompts", () => {
    const html = renderToStaticMarkup(createElement(SchemaField, {
      name: "root",
      isRoot: true,
      schema: {
        type: "object",
        properties: {
          options: { anyOf: [{ type: "array", items: { type: "string" } }, { type: "null" }] },
          settings: { type: "object", additionalProperties: true },
          choice_options: {
            type: "object",
            additionalProperties: { anyOf: [{ type: "string" }, { type: "boolean" }] },
          },
          work_on_issues_template: { type: "string", minLength: 1, maxLength: 20000 },
          force_subagent_model: { anyOf: [{ type: "string" }, { const: "off", type: "string" }] },
        },
      },
      value: {
        options: ["a", "b"],
        settings: { mcp: { local: true } },
        choice_options: { fast: true, effort: "xhigh" },
        work_on_issues_template: "Line 1\nLine 2",
        force_subagent_model: "claude-haiku-5-5",
      },
      path: ["test"],
      onChange: vi.fn(),
    }));

    expect(html).toContain("Move up");
    expect(html).toContain("Move down");
    expect(html).toContain("mcp (JSON)");
    expect(html).toContain("Add entry");
    expect(html).not.toContain("Add role");
    expect(html).toContain("<textarea");
    expect(html).toContain("Line 1\nLine 2");
    expect(html).toContain("claude-haiku-5-5");
  });

  it("scaffolds nested required object values cleanly from schema", () => {
    const skeleton = scaffoldSchemaValue(
      {
        $ref: "#/$defs/Role",
      },
      {
        Role: {
          type: "object",
          properties: {
            delegate: { $ref: "#/$defs/Delegate" },
            native: { anyOf: [{ type: "object" }, { type: "null" }], default: null },
            fallback: { type: "array", items: { $ref: "#/$defs/Delegate" } },
          },
        },
        Delegate: {
          type: "object",
          properties: {
            provider: { type: "string" },
            model: { type: "string" },
            effort: { type: "string" },
          },
        },
      },
    );
    expect(skeleton).toEqual({
      delegate: { provider: "", model: "", effort: "" },
      native: null,
      fallback: [],
    });
    expect(canonicalEqual({ b: 2, a: 1 }, { a: 1, b: 2 })).toBe(true);
  });

  it("shows an accurate ordered diff and keep/reset choices for a drifted Customized Section", () => {
    const html = renderToStaticMarkup(createElement(DriftNotice, {
      savedYaml: "prompts:\n  shared: true\n  value: old",
      defaultYaml: "prompts:\n  shared: true\n  value: new\n  added: true",
      onKeep: vi.fn(),
      onReset: vi.fn(),
    }));
    expect(html).toContain("Built-in Default changed");
    expect(html).toContain("Keep current copy");
    expect(html).toContain("Reset to default");
    expect(html).toContain("-   value: old");
    expect(html).toContain("+   value: new");
    expect(html).toContain("+   added: true");
    expect(diff("same", "same")).toContain("--- saved/default");
    // Repeated YAML lines in separate positions stay visible when changed.
    const repeated = diff("a:\n  model: x\nb:\n  model: x", "a:\n  model: x\nb:\n  model: y");
    expect(repeated).toContain("-   model: x");
    expect(repeated).toContain("+   model: y");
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
    expect(html).toContain("Applied:");
    expect(html).toContain("writing_model");
    expect(html).toContain("Needs new session:");
    expect(html).toContain("subagents");
    expect(html).toContain("Needs relaunch:");
    expect(html).toContain("opencode");
    expect(html).toContain("Needs new sandbox:");
    expect(html).toContain("t3");
  });

  it("moves Writing Model and Prompts saves onto /api/agent-config and refreshes Factory Settings", async () => {
    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const payload = JSON.parse(String(init?.body)) as { sections: Record<string, Record<string, string>> };
      return Response.json({
        yaml: "yaml",
        sections: {},
        document: payload.sections,
        default_yaml: "yaml",
        default_document: payload.sections,
        section_yaml: {},
        default_section_yaml: {},
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const reloadSettings = vi.fn(async () => undefined);
    const notify = vi.fn();

    await saveWritingModelViaSpec({
      writingModel: "codex-bad",
      options: [{
        id: "codex-bad", provider: "codex", model: "gpt-6-luna", label: "Codex Luna",
        is_default: false, thought_levels: [], issues_ready: false, issues_detail: "signed out",
      }],
      reloadSettings,
      notify,
    });
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/agent-config");
    expect(JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body))).toEqual({
      sections: { writing_model: { selected: "codex-bad" } },
      replace: false,
    });
    expect(reloadSettings).toHaveBeenCalledTimes(1);
    expect(notify).toHaveBeenCalledWith(
      "Saved. Scratchpad Issues cannot use Codex Luna yet: signed out",
      "info",
    );

    await savePromptsViaSpec({
      workOnIssuesTemplate: "Template {{issues}}",
      issueImprovementPrompt: "Improve prompt",
      reloadSettings,
      notify,
    });
    expect(fetchMock.mock.calls[1]?.[0]).toBe("/api/agent-config");
    expect(JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body))).toEqual({
      sections: {
        prompts: {
          work_on_issues_template: "Template {{issues}}",
          issue_improvement_prompt: "Improve prompt",
        },
      },
      replace: false,
    });
    expect(reloadSettings).toHaveBeenCalledTimes(2);
    expect(notify).toHaveBeenCalledWith("Prompts saved.", "success");
  });

  it("updates Thinking Effort on model switch and saves both Writing Model and Default Subagent Model", async () => {
    const luna = {
      id: "codex-luna", provider: "codex", model: "gpt-6-luna", label: "Codex · GPT-6 Luna",
      is_default: false, default_thought_level: "medium",
      thought_levels: [
        { id: "low", label: "Low" }, { id: "medium", label: "Medium" },
        { id: "high", label: "High" }, { id: "xhigh", label: "Extra High" }, { id: "max", label: "Max" },
      ],
      issues_ready: true, issues_detail: "ready",
    };
    const deepseek = {
      id: "opencode-go-deepseek", provider: "opencode", model: "opencode-go/deepseek-v4.1-flash",
      label: "OpenCode Go · DeepSeek V4.1 Flash 1017", is_default: false, default_thought_level: "high",
      thought_levels: [{ id: "low", label: "Low" }, { id: "high", label: "High" }, { id: "max", label: "Max" }],
      issues_ready: true, issues_detail: "ready",
    };
    const haiku = {
      id: "claude-haiku", provider: "claudeAgent", model: "claude-haiku-5-5",
      label: "Claude · Haiku 5.5", is_default: false, default_thought_level: "medium",
      thought_levels: [
        { id: "low", label: "Low" }, { id: "medium", label: "Medium" }, { id: "high", label: "High" },
        { id: "xhigh", label: "Extra High" }, { id: "max", label: "Max" }, { id: "ultrathink", label: "Ultrathink" },
      ],
      issues_ready: true, issues_detail: "ready",
    };

    // Incompatible effort resets to the new model's declared default; compatible effort is preserved.
    expect(nextEffortForModel(deepseek, "medium")).toBe("high");
    expect(nextEffortForModel(deepseek, "low")).toBe("low");
    expect(nextEffortForModel(luna, "ultrathink")).toBe("medium");

    const updatedSubagents = buildSubagentsWithDefaultModel(
      {
        roles: {
          default: {
            delegate: { provider: "codex", model: "gpt-6-luna", effort: "xhigh" },
            native: { claude: "claude-haiku-5-5", codex: "gpt-6-luna" },
            fallback: [{ provider: "claude", model: "claude-haiku-5-5", effort: "medium" }],
          },
          lookup: {
            delegate: { provider: "codex", model: "gpt-6-luna", effort: "medium" },
            native: { claude: "claude-haiku-5-5", codex: "gpt-6-luna" },
          },
        },
        force_subagent_model: "claude-haiku-5-5",
      },
      haiku,
      "high",
    );
    expect(updatedSubagents).toEqual({
      roles: {
        default: {
          delegate: { provider: "claude", model: "claude-haiku-5-5", effort: "high" },
          native: { claude: "claude-haiku-5-5", codex: "gpt-6-luna" },
          fallback: [{ provider: "claude", model: "claude-haiku-5-5", effort: "medium" }],
        },
        lookup: {
          delegate: { provider: "claude", model: "claude-haiku-5-5", effort: "high" },
          native: { claude: "claude-haiku-5-5", codex: "gpt-6-luna" },
        },
      },
      force_subagent_model: "claude-haiku-5-5",
    });

    const fetchMock = vi.fn(async (_url: string, init?: RequestInit) => {
      const payload = JSON.parse(String(init?.body)) as { sections: Record<string, Record<string, unknown>> };
      return Response.json({
        yaml: "yaml", sections: {}, document: payload.sections,
        default_yaml: "yaml", default_document: payload.sections, section_yaml: {}, default_section_yaml: {},
      });
    });
    vi.stubGlobal("fetch", fetchMock);
    const reloadSettings = vi.fn(async () => undefined);
    const notify = vi.fn();

    await saveGeneralSpecViaSpec({
      writingModel: "opencode-go-deepseek",
      writingEffort: "max",
      writingDirty: true,
      subagentSection: updatedSubagents,
      subagentDirty: true,
      options: [luna, deepseek, haiku],
      reloadSettings,
      notify,
    });
    expect(JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body))).toEqual({
      sections: {
        writing_model: { selected: "opencode-go-deepseek", effort: "max" },
        subagents: updatedSubagents,
      },
      replace: false,
    });
    expect(notify).toHaveBeenCalledWith("Writing Model and Default Subagent Model saved.", "success");
  });
});
