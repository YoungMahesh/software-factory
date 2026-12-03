"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { useFactorySettings } from "@/hooks/use-dashboard";
import { IssueImprovementSection } from "./issue-improvement-section";
import { SettingsSection } from "./section-nav";
import { settingsSectionMeta } from "./sections";
import { useOptionalSettingsDrafts } from "./settings-drafts";
import { WorkOnIssuesSection } from "./work-on-issues-section";

export const PROMPTS_SECTION_ID = "settings-prompts";

const button =
  "inline-flex items-center justify-center gap-2 px-4 py-2.5 sm:py-2 rounded-lg text-sm font-semibold transition-colors disabled:opacity-50";

/** Prompts section: Work on Issues Template and Issue Improvement Prompt, saved independently of General (ADR 0145). */
export function PromptsSection() {
  const settings = useFactorySettings();
  const drafts = useOptionalSettingsDrafts();
  const saved = settings.settings;

  const [localDraft, setLocalDraft] = useState<{ workOnIssues?: string; issueImprovement?: string }>({});
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const draft = drafts ? drafts.prompts : localDraft;
  const setDraft = (patch: { workOnIssues?: string; issueImprovement?: string }) =>
    drafts ? drafts.setPrompts(patch) : setLocalDraft((d) => ({ ...d, ...patch }));
  const clearDraft = () => (drafts ? drafts.clearPrompts() : setLocalDraft({}));

  const workOnIssues = draft.workOnIssues ?? saved?.work_on_issues_template ?? "";
  const issueImprovement = draft.issueImprovement ?? saved?.issue_improvement_prompt ?? "";
  const dirty =
    !!saved &&
    (workOnIssues !== (saved.work_on_issues_template ?? "") ||
      issueImprovement !== (saved.issue_improvement_prompt ?? ""));
  const textEmpty = !workOnIssues.trim() || !issueImprovement.trim();

  async function save() {
    if (!saved || saving || !dirty || textEmpty) return;
    setSaving(true);
    setError("");
    const outcome = await settings.save({
      writingModel: saved.writing_model,
      defaultRepository: saved.default_repository ?? "",
      workOnIssuesTemplate: workOnIssues,
      issueImprovementPrompt: issueImprovement,
    });
    if (outcome.ok) clearDraft();
    else setError(outcome.error);
    setSaving(false);
  }

  const meta = settingsSectionMeta("prompts");

  return (
    <SettingsSection
      id={PROMPTS_SECTION_ID}
      title={meta.label}
      groupLabel="Workspace"
      description={meta.description}
    >
      {!saved ? (
        <div className="py-10 text-center text-sm text-muted">Loading prompts…</div>
      ) : (
        <>
          <WorkOnIssuesSection
            value={workOnIssues}
            defaultText={saved.work_on_issues_default ?? ""}
            onChange={(value) => setDraft({ workOnIssues: value })}
          />

          <IssueImprovementSection
            value={issueImprovement}
            defaultText={saved.issue_improvement_default ?? ""}
            onChange={(value) => setDraft({ issueImprovement: value })}
          />

          {error && (
            <div role="alert" className="p-3 rounded-lg bg-error/10 border border-error/30 text-xs text-error break-words">
              {error}
            </div>
          )}

          <div className="flex flex-col sm:flex-row sm:items-center gap-2.5">
            <button
              id="settings-prompts-save-btn"
              type="button"
              disabled={saving || !dirty || textEmpty}
              onClick={() => void save()}
              className={`${button} bg-primary hover:bg-primary-active text-on-primary`}
            >
              {saving && <Loader2 className="w-4 h-4 animate-spin" />}
              {saving ? "Saving…" : "Save prompts"}
            </button>
            {dirty && !saving && <span className="text-xs text-muted">Unsaved changes</span>}
          </div>
        </>
      )}
    </SettingsSection>
  );
}
