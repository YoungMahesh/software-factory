import type { AppTemplateKind, ModelChoice } from "@dashboard/types";

/** Everything the Builder form can say about the Builder Workspace to launch. */
export interface BuilderDraftState {
  prompt: string;
  name: string;
  repo: string | null;
  branch: string;
  template: AppTemplateKind;
  web_app: boolean;
  mobile_app: boolean;
  vm: boolean;
  memory: number | null;
  testing: boolean;
  full_clone: boolean;
  t3: boolean;
  no_t3_persist: boolean;
  t3_usage_volume: string;
  t3_port: number;
  t3_ssh_host: string;
  metro_port: number;
  modal: boolean;
  sops: boolean;
  browser: boolean;
  react_native: boolean;
  no_cloudflare: boolean;
  xfce: boolean;
  xfce_port: number;
  xfce_password: string;
  profile: string;
  provider: string;
  model: string;
  thought_level: string;
}

export const DEFAULT_MODEL: ModelChoice = {
  provider: "antigravity",
  model: "gemini-4-hydrogen",
  label: "Antigravity · Gemini 4 Hydrogen",
  is_default: true,
  thought_levels: [
    { id: "low", label: "Low" },
    { id: "medium", label: "Medium" },
    { id: "high", label: "High" },
    { id: "xhigh", label: "Extra" },
  ],
  default_thought_level: "xhigh",
};

export function initialDraft(): BuilderDraftState {
  return {
    prompt: "",
    name: "",
    repo: null,
    branch: "",
    template: "nextjs",
    web_app: true,
    mobile_app: false,
    vm: true,
    memory: 1,
    testing: false,
    full_clone: false,
    t3: true,
    no_t3_persist: false,
    t3_usage_volume: "t3code-usage-v1",
    t3_port: 3775,
    t3_ssh_host: "",
    metro_port: 8081,
    modal: true,
    sops: true,
    browser: false,
    react_native: false,
    no_cloudflare: true,
    xfce: false,
    xfce_port: 3000,
    xfce_password: "",
    profile: "",
    provider: "antigravity",
    model: "gemini-4-hydrogen",
    thought_level: "xhigh",
  };
}

type Rule = (draft: BuilderDraftState) => BuilderDraftState;

/**
 * The rules that couple one field to another. Each takes the draft to the next draft, so the
 * Builder form never has to know which switches imply which.
 */
export const draftRules = {
  /** Back to new-app mode: the web app follows the template again. */
  clearRepository: (): Rule => (d) => ({ ...d, repo: null, branch: "", web_app: d.template === "nextjs" }),

  /** An existing repository replaces new-app mode, so neither app flavour is scaffolded. */
  selectRepository:
    (repo: string, branch: string): Rule =>
    (d) => ({ ...d, repo, branch, mobile_app: false, web_app: false }),

  /** Picking a model resets thinking to that model's default (or none when it has no levels). */
  selectModel:
    (model: ModelChoice): Rule =>
    (d) => ({
      ...d,
      provider: model.provider,
      model: model.model,
      thought_level:
        model.thought_levels && model.thought_levels.length > 0 ? (model.default_thought_level ?? "") : "",
    }),

  selectTemplate:
    (template: AppTemplateKind): Rule =>
    (d) =>
      template === "nextjs"
        ? { ...d, template, web_app: true }
        : { ...d, template, mobile_app: false, web_app: false },

  /** Turning the VM off drops its memory; turning it on restores at least 1 GB. */
  setVm:
    (on: boolean): Rule =>
    (d) => ({ ...d, vm: on, memory: on ? (d.memory ?? 1) : null }),

  /** The XFCE desktop needs a VM. */
  setXfce:
    (on: boolean): Rule =>
    (d) => ({
      ...d,
      xfce: on,
      vm: on ? true : d.vm,
      memory: on ? (d.memory ?? 1) : d.memory,
    }),
};
