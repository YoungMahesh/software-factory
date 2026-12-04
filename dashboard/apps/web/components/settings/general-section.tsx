"use client";

import { useContext, useEffect, useMemo, useState } from "react";
import type { ApplyWritingModelResult } from "@dashboard/types";
import { Loader2, RefreshCw } from "lucide-react";
import { BlockedNotice } from "@/components/blocked-notice";
import { DashboardContext, useFactorySettings } from "@/hooks/use-dashboard";
import { fetchAgentConfig, saveWritingModelViaSpec } from "@/lib/agent-config";
import { GENERAL_SECTION_ID, SettingsSection } from "./section-nav";
import { settingsSectionMeta } from "./sections";
import { useOptionalSettingsDrafts } from "./settings-drafts";

const STATUS_LABELS: Record<ApplyWritingModelResult["status"], string> = {
  applied: "Applied",
  unchanged: "Already set",
  skipped: "Skipped — model not usable there",
  no_t3: "No T3 Code",
  unreachable: "Unreachable",
};

const field =
  "w-full bg-canvas border border-hairline focus:border-primary rounded-lg px-3 py-2.5 sm:py-2 text-base sm:text-sm text-ink focus:outline-none";
const button =
  "inline-flex items-center justify-center gap-2 px-4 py-2.5 sm:py-2 rounded-lg text-sm font-semibold transition-colors disabled:opacity-50";

/** General Factory Settings: Writing Model (backed by the Orchestration Spec), Default Repository, and live apply (ADR 0145, ADR 0155). */
export function GeneralSettingsSection() {
  const dashboard = useContext(DashboardContext);
  const settings = useFactorySettings();
  const drafts = useOptionalSettingsDrafts();
  const saved = settings.settings;
  const repoCatalog = settings.catalog;

  const [localDraft, setLocalDraft] = useState<{ writingModel?: string; defaultRepo?: string }>({});
  const [localSpecWritingModel, setLocalSpecWritingModel] = useState<string | null>(null);
  const [localResults, setLocalResults] = useState<ApplyWritingModelResult[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      void fetchAgentConfig()
        .then((spec) => {
          if (!active) return;
          const selected = spec.document.writing_model?.selected;
          if (typeof selected === "string") {
            setLocalSpecWritingModel(selected);
            drafts?.setSpecWritingModel(selected);
          }
          drafts?.syncOrchestrationServer(spec.document);
          drafts?.syncOrchestrationYamlServer(spec.yaml);
        })
        .catch(() => {
          // Keep existing settings view when offline or unmounted in unit tests.
        });
    }, 0);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const draft = drafts ? drafts.general : localDraft;
  const setDraft = (patch: { writingModel?: string; defaultRepo?: string }) =>
    drafts ? drafts.setGeneral(patch) : setLocalDraft((d) => ({ ...d, ...patch }));
  const clearDraft = () => (drafts ? drafts.clearGeneral() : setLocalDraft({}));
  const results = drafts ? drafts.applyResults : localResults;
  const setResults = (next: ApplyWritingModelResult[] | null) =>
    drafts ? drafts.setApplyResults(next) : setLocalResults(next);

  const savedWritingModel = localSpecWritingModel ?? drafts?.specWritingModel ?? saved?.writing_model ?? "";
  const writingModel = draft.writingModel ?? savedWritingModel;
  const defaultRepo = draft.defaultRepo ?? saved?.default_repository ?? "";
  const options = saved?.options ?? [];
  const selected = options.find((o) => o.id === writingModel);
  const writingModelDirty = !!saved && writingModel !== savedWritingModel;
  const defaultRepoDirty = !!saved && defaultRepo !== (saved.default_repository ?? "");
  const dirty = writingModelDirty || defaultRepoDirty;

  const repoChoices = useMemo(() => {
    const names = repoCatalog.repos.map((r) => r.full_name);
    if (defaultRepo && !names.includes(defaultRepo)) names.unshift(defaultRepo);
    return names;
  }, [repoCatalog.repos, defaultRepo]);

  async function save() {
    if (!saved || saving || !dirty) return;
    setSaving(true);
    setError("");
    try {
      if (writingModelDirty) {
        const nextSpec = await saveWritingModelViaSpec({
          writingModel,
          options,
          reloadSettings: settings.load,
          notify: dashboard?.feedback.notify ?? (() => undefined),
        });
        const nextSelected = nextSpec.document.writing_model?.selected;
        if (typeof nextSelected === "string") {
          setLocalSpecWritingModel(nextSelected);
          drafts?.setSpecWritingModel(nextSelected);
        }
        drafts?.syncOrchestrationServer(nextSpec.document, ["writing_model"]);
        drafts?.syncOrchestrationYamlServer(nextSpec.yaml);
      }
      if (defaultRepoDirty) {
        const outcome = await settings.save({
          writingModel,
          defaultRepository: defaultRepo,
        });
        if (!outcome.ok) {
          setError(outcome.error);
          setSaving(false);
          return;
        }
      }
      clearDraft();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setSaving(false);
    }
  }

  async function applyToRunning() {
    if (applying || dirty) return;
    setApplying(true);
    setError("");
    const outcome = await settings.applyToRunning();
    if (outcome.ok) setResults(outcome.results);
    else setError(outcome.error);
    setApplying(false);
  }

  const meta = settingsSectionMeta("general");

  return (
    <SettingsSection
      id={GENERAL_SECTION_ID}
      title={meta.label}
      groupLabel="Workspace"
      description={meta.description}
    >
      {!saved ? (
        <div className="py-10 text-center text-sm text-muted">Loading settings…</div>
      ) : (
        <>
          <section
            id="settings-writing-model"
            className="bg-surface-soft border border-hairline rounded-2xl p-4 sm:p-6 shadow-sm space-y-4 scroll-mt-4"
          >
            <div>
              <h4 className="text-base font-semibold text-ink">Writing Model</h4>
              <p className="text-xs sm:text-sm text-muted">
                One model, no fallback. It drafts Scratchpad Issues and is selected in T3 Code for
                source-control writing and text generation in newly launched sandboxes.
              </p>
            </div>
            <select
              id="settings-writing-model-select"
              aria-label="Writing Model"
              className={field}
              value={writingModel}
              onChange={(e) => setDraft({ writingModel: e.target.value })}
            >
              {options.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.label}
                </option>
              ))}
            </select>
            <ul className="space-y-1.5" aria-label="Provider readiness for Scratchpad Issues">
              {options.map((o) => (
                <li key={o.id} className="flex flex-wrap items-baseline gap-x-2 text-xs sm:text-sm">
                  <span
                    className={`inline-block px-2 py-0.5 rounded-full border text-[11px] ${
                      o.issues_ready
                        ? "bg-success/15 border-success/40 text-ink"
                        : "bg-error/10 border-error/30 text-error"
                    }`}
                  >
                    {o.issues_ready ? "Ready" : "Needs attention"}
                  </span>
                  <span className="text-ink">{o.label}</span>
                  <span className="text-muted break-words">{o.issues_detail}</span>
                </li>
              ))}
            </ul>
            {selected && !selected.issues_ready && (
              <p role="status" className="text-xs text-error">
                Scratchpad Issues will fail with this model until its credentials are ready. Sandboxes
                can still use it where the provider is signed in.
              </p>
            )}
            <p className="text-xs text-muted">
              Saving affects Scratchpad Issues immediately and every sandbox launched afterwards,
              including snapshot resumes. Running sandboxes keep their current T3 settings until you
              apply it below.
            </p>
          </section>

          <section
            id="settings-default-repository"
            className="bg-surface-soft border border-hairline rounded-2xl p-4 sm:p-6 shadow-sm space-y-4 scroll-mt-4"
          >
            <div>
              <h4 className="text-base font-semibold text-ink">Default Repository</h4>
              <p className="text-xs sm:text-sm text-muted">
                Preselected in the Launch Sandbox form, the Builder, and new Issue Drafts. Choose
                another repository there at any time, or clear it here for no preselection.
              </p>
            </div>
            <div className="flex flex-col sm:flex-row gap-2">
              <select
                id="settings-default-repository-select"
                aria-label="Default Repository"
                className={field}
                value={defaultRepo}
                onChange={(e) => setDraft({ defaultRepo: e.target.value })}
              >
                <option value="">None — no preselection</option>
                {repoChoices.map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
              <button
                type="button"
                className={`${button} bg-surface-card border border-hairline text-ink hover:bg-canvas`}
                disabled={settings.refreshingRepositories}
                onClick={() => void settings.refreshRepositories()}
              >
                <RefreshCw className={`w-3.5 h-3.5 ${settings.refreshingRepositories ? "animate-spin" : ""}`} />
                {settings.refreshingRepositories ? "Refreshing…" : "Refresh repositories"}
              </button>
            </div>
            <BlockedNotice featureId="repository-catalog" />
          </section>

          {error && (
            <div role="alert" className="p-3 rounded-lg bg-error/10 border border-error/30 text-xs text-error break-words">
              {error}
            </div>
          )}

          <div className="flex flex-col sm:flex-row gap-2.5">
            <button
              id="settings-save-btn"
              type="button"
              disabled={saving || !dirty}
              onClick={() => void save()}
              className={`${button} bg-primary hover:bg-primary-active text-on-primary`}
            >
              {saving && <Loader2 className="w-4 h-4 animate-spin" />}
              {saving ? "Saving…" : "Save"}
            </button>
            <button
              id="settings-apply-btn"
              type="button"
              disabled={applying || dirty}
              title={dirty ? "Save your changes first" : undefined}
              onClick={() => void applyToRunning()}
              className={`${button} bg-surface-card border border-hairline text-ink hover:bg-canvas`}
            >
              {applying && <Loader2 className="w-4 h-4 animate-spin" />}
              {applying ? "Applying…" : "Apply to running sandboxes"}
            </button>
          </div>

          {results && (
            <section id="settings-apply-results" className="bg-surface-soft border border-hairline rounded-2xl p-4 space-y-2">
              <h4 className="text-sm font-semibold text-ink">Apply results</h4>
              {results.length === 0 ? (
                <p className="text-xs text-muted">No running sandboxes.</p>
              ) : (
                <ul className="space-y-1.5">
                  {results.map((r) => (
                    <li key={r.sandbox_id} className="text-xs sm:text-sm break-words">
                      <span className="font-mono text-ink">{r.name}</span>{" "}
                      <span className="font-medium text-ink">{STATUS_LABELS[r.status]}</span>
                      {r.message && <span className="text-muted"> — {r.message}</span>}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </>
      )}
    </SettingsSection>
  );
}
