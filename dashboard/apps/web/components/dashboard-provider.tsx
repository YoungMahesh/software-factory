"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useRouter } from "next/navigation";
import type {
  AppTemplateKind,
  LaunchResponse,
  LaunchStatusResponse,
  ModelChoice,
  SandboxSummary,
  ScratchpadNoteDetailView,
} from "@dashboard/types";
import { FreshSandboxModal } from "@/components/modals/fresh-sandbox-modal";
import { LaunchResultModal } from "@/components/modals/launch-result-modal";
import {
  SnapshotCreateModal,
  type SnapshotTarget,
} from "@/components/modals/snapshot-create-modal";
import {
  SnapshotLaunchModal,
  type SnapshotLaunchTarget,
} from "@/components/modals/snapshot-launch-modal";
import { T3LinksModal } from "@/components/modals/t3-links-modal";
import {
  useDashboardModules,
  useFactorySettings,
  useModalProfile,
  useNotify,
  useT3Connect,
} from "@/hooks/use-dashboard";
import { useLaunchObserver } from "@/hooks/use-launch-observer";
import { extractApiError } from "@/lib/format";
import { IssueEditor } from "@/lib/issue-editor";
import { launchRepositoryName } from "@dashboard/types";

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

const DEFAULT_MODEL: ModelChoice = {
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

interface DashboardContextValue {
  models: ModelChoice[];

  builderDraft: BuilderDraftState;
  setBuilderDraft: React.Dispatch<React.SetStateAction<BuilderDraftState>>;
  builderSubmitting: boolean;
  activeLaunch: LaunchStatusResponse | null;
  trackLaunch: (requestId: string) => Promise<void>;
  dismissActiveLaunch: () => void;

  issueEditor: IssueEditor;

  loadNoteIntoBuilder: (note: ScratchpadNoteDetailView) => void;

  submitAppPrompt: () => Promise<void>;
  relaunchFactoryApp: (
    app: { app_id: string },
    opts?: { resume?: boolean },
  ) => Promise<void>;

  openFreshLaunchModal: () => void;
  openSnapshotModal: (target: SnapshotTarget) => void;
  openLaunchFromSnapshotModal: (target: SnapshotLaunchTarget) => void;
  openT3LinksModal: (target: SandboxSummary) => void;
}

const DashboardContext = createContext<DashboardContextValue | null>(null);

export function useDashboard(): DashboardContextValue {
  const ctx = useContext(DashboardContext);
  if (!ctx) {
    throw new Error("useDashboard must be used within DashboardProvider");
  }
  return ctx;
}

export function DashboardProvider({ children }: { children: ReactNode }) {
  const router = useRouter();

  const [models, setModels] = useState<ModelChoice[]>([DEFAULT_MODEL]);
  const [issueEditor] = useState(() => new IssueEditor());
  useEffect(() => {
    const beforeUnload = (event: BeforeUnloadEvent) => { if (issueEditor.dirty) event.preventDefault(); };
    window.addEventListener("beforeunload", beforeUnload);
    return () => { issueEditor.dispose(); window.removeEventListener("beforeunload", beforeUnload); };
  }, [issueEditor]);
  const t3 = useT3Connect();
  const factorySettings = useFactorySettings();
  const { factorySettings: settingsModule, scratchpadNotes, modalProfile, inventory } =
    useDashboardModules();
  const { selected: selectedProfile, profiles } = useModalProfile();

  const [builderDraft, setBuilderDraft] = useState<BuilderDraftState>({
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
  });
  const [builderSubmitting, setBuilderSubmitting] = useState(false);
  const [activeLaunch, setActiveLaunch] = useState<LaunchStatusResponse | null>(null);


  // Modals
  const [freshModalOpen, setFreshModalOpen] = useState(false);
  const [snapshotTarget, setSnapshotTarget] = useState<SnapshotTarget | null>(null);
  const [launchSnapshotTarget, setLaunchSnapshotTarget] = useState<SnapshotLaunchTarget | null>(
    null,
  );
  const [t3LinksTarget, setT3LinksTarget] = useState<SandboxSummary | null>(null);
  const [resultModalState, setResultModalState] = useState<{
    result: LaunchResponse | null;
    logs: string[];
  }>({ result: null, logs: [] });

  const showToast = useNotify();

  const { track: trackLaunch, dismiss: dismissActiveLaunch } = useLaunchObserver({
    onStatus: setActiveLaunch,
    onRefresh: () => inventory.reloadSilently(),
  });

  // Initial hydration
  useEffect(() => {
    async function init() {
      await Promise.all([
        modalProfile.load(),
        fetch("/api/models", { cache: "no-store" })
          .then((r) => (r.ok ? r.json() : []))
          .then((items: ModelChoice[]) => {
            if (Array.isArray(items) && items.length > 0) {
              setModels(items);
              const def = items.find((m) => m.is_default) ?? items[0];
              setBuilderDraft((prev) => ({
                ...prev,
                provider: def.provider,
                model: def.model,
                thought_level:
                  prev.provider === def.provider &&
                  prev.model === def.model &&
                  prev.thought_level
                    ? prev.thought_level
                    : (def.default_thought_level ?? ""),
              }));
            }
          })
          .catch((e) => console.error("Failed fetching models:", e)),
        settingsModule.load(),
        scratchpadNotes.load(),
      ]);
      // The Builder starts on the Default Repository; deselecting it returns to new-app mode.
      const initialSelection = settingsModule.defaultSelection();
      if (initialSelection) {
        setBuilderDraft((prev) => (prev.repo ? prev : { ...prev, ...initialSelection }));
      }
      await inventory.reload();

      if (typeof window !== "undefined") {
        const params = new URLSearchParams(window.location.search);
        const pendingLaunch = params.get("launch");
        if (pendingLaunch) {
          await trackLaunch(pendingLaunch);
        }
      }
    }
    void init();
  }, [inventory, modalProfile, scratchpadNotes, settingsModule, trackLaunch]);

  // Hash-route compatibility redirect
  useEffect(() => {
    if (typeof window === "undefined") return;
    const hash = window.location.hash.replace(/^#/, "");
    const search = window.location.search;
    if (hash === "sandboxes" || hash === "snapshots" || hash === "scratchpad") {
      router.replace(`/${hash}${search}`);
    } else if (hash === "builder") {
      router.replace(`/${search}`);
    }
  }, [router]);

  const submitAppPrompt = useCallback(async () => {
    const hasRepo = Boolean(builderDraft.repo && builderDraft.repo.trim());
    const hasPrompt = Boolean(builderDraft.prompt && builderDraft.prompt.trim());
    if ((!hasRepo && !hasPrompt) || builderSubmitting) return;

    setBuilderSubmitting(true);
    try {
      const effectiveVm = Boolean(builderDraft.vm || builderDraft.xfce);
      const effectiveMobile =
        !hasRepo && builderDraft.template === "nextjs" ? builderDraft.mobile_app : false;
      const effectiveReactNative = Boolean(builderDraft.react_native || effectiveMobile);
      const payload = {
        prompt: hasPrompt ? builderDraft.prompt.trim() : "",
        name: builderDraft.name.trim() || null,
        repo: hasRepo ? builderDraft.repo!.trim() : null,
        branch: hasRepo && builderDraft.branch.trim() ? builderDraft.branch.trim() : null,
        template: builderDraft.template,
        web_app: builderDraft.web_app,
        mobile_app: effectiveMobile,
        vm: effectiveVm,
        memory: effectiveVm ? builderDraft.memory : null,
        testing: builderDraft.testing,
        full_clone: builderDraft.full_clone,
        t3: builderDraft.t3,
        no_t3_persist: builderDraft.no_t3_persist,
        t3_usage_volume: builderDraft.t3_usage_volume.trim() || "t3code-usage-v1",
        t3_port: builderDraft.t3_port,
        t3_ssh_host: builderDraft.t3_ssh_host.trim() || null,
        metro_port: builderDraft.metro_port,
        modal: builderDraft.modal,
        sops: builderDraft.sops,
        browser: builderDraft.browser,
        react_native: effectiveReactNative,
        no_cloudflare: builderDraft.no_cloudflare,
        xfce: builderDraft.xfce,
        xfce_port: builderDraft.xfce_port,
        xfce_password: builderDraft.xfce_password.trim() || null,
        profile:
          builderDraft.profile || (selectedProfile !== "all" ? selectedProfile : null),
        provider: builderDraft.provider,
        model: builderDraft.model,
        thought_level: builderDraft.thought_level || null,
      };
      const res = await fetch("/api/apps", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await extractApiError(res);
        throw new Error(err.message);
      }
      const data = (await res.json()) as { request_id: string };
      const nextSelection = settingsModule.defaultSelection();
      setBuilderDraft((prev) => ({
        ...prev,
        prompt: "",
        name: "",
        repo: nextSelection?.repo ?? null,
        branch: nextSelection?.branch ?? "",
        web_app: prev.template === "nextjs",
      }));
      await inventory.reloadSilently();
      await trackLaunch(data.request_id);
    } catch (err) {
      showToast(
        `Launch failed: ${err instanceof Error ? err.message : String(err)}`,
        "error",
      );
    } finally {
      setBuilderSubmitting(false);
    }
  }, [builderDraft, builderSubmitting, selectedProfile, inventory, trackLaunch, showToast, settingsModule]);

  const relaunchFactoryApp = useCallback(
    async (app: { app_id: string }, { resume = false }: { resume?: boolean } = {}) => {
      if (!app?.app_id) return;
      try {
        const suffix = resume ? "?resume=true" : "";
        const res = await fetch(
          `/api/apps/${encodeURIComponent(app.app_id)}/relaunch${suffix}`,
          { method: "POST" },
        );
        if (!res.ok) {
          const err = await extractApiError(res);
          throw new Error(err.message);
        }
        const data = (await res.json()) as { request_id: string };
        await inventory.reloadSilently();
        await trackLaunch(data.request_id);
      } catch (err) {
        showToast(
          `Relaunch failed: ${err instanceof Error ? err.message : String(err)}`,
          "error",
        );
      }
    },
    [inventory, trackLaunch, showToast],
  );

  const loadNoteIntoBuilder = useCallback(
    (note: ScratchpadNoteDetailView) => {
      if (!note?.content) return;
      setBuilderDraft((prev) => ({ ...prev, prompt: note.content }));
      showToast(`Loaded '${note.title}' into Builder prompt.`);
      router.push("/");
    },
    [router, showToast],
  );

  const value = useMemo<DashboardContextValue>(
    () => ({
      models,
      builderDraft,
      setBuilderDraft,
      builderSubmitting,
      activeLaunch,
      trackLaunch,
      dismissActiveLaunch,
      issueEditor,
      loadNoteIntoBuilder,
      submitAppPrompt,
      relaunchFactoryApp,
      openFreshLaunchModal: () => setFreshModalOpen(true),
      openSnapshotModal: (target) => setSnapshotTarget(target),
      openLaunchFromSnapshotModal: (target) => setLaunchSnapshotTarget(target),
      openT3LinksModal: (target) => setT3LinksTarget(target),
    }),
    [
      models,
      builderDraft,
      builderSubmitting,
      activeLaunch,
      trackLaunch,
      dismissActiveLaunch,
      issueEditor,
      loadNoteIntoBuilder,
      submitAppPrompt,
      relaunchFactoryApp,
    ],
  );

  return (
    <DashboardContext.Provider value={value}>
      {children}

      <FreshSandboxModal
        open={freshModalOpen}
        profiles={profiles}
        selectedProfile={selectedProfile}
        t3Connect={t3.view}
        defaultRepository={launchRepositoryName(factorySettings.settings?.default_repository, factorySettings.settings?.org ?? factorySettings.catalog.org)}
        onClose={() => setFreshModalOpen(false)}
        onToast={showToast}
        onLaunched={(result, logs) => {
          setFreshModalOpen(false);
          setResultModalState({ result, logs });
        }}
      />

      <SnapshotCreateModal
        target={snapshotTarget}
        onClose={() => setSnapshotTarget(null)}
        onToast={showToast}
        onCaptured={() => inventory.reload()}
      />

      <SnapshotLaunchModal
        target={launchSnapshotTarget}
        profiles={profiles}
        selectedProfile={selectedProfile}
        onClose={() => setLaunchSnapshotTarget(null)}
        onToast={showToast}
        onLaunched={(result) => {
          setLaunchSnapshotTarget(null);
          setResultModalState({ result, logs: [] });
        }}
      />

      <LaunchResultModal
        result={resultModalState.result}
        logs={resultModalState.logs}
        onClose={() => setResultModalState({ result: null, logs: [] })}
        onViewSandboxes={() => {
          setResultModalState({ result: null, logs: [] });
          router.push("/sandboxes");
          void inventory.reload();
        }}
        onToast={showToast}
      />

      <T3LinksModal
        target={t3LinksTarget}
        t3Connect={t3.view}
        t3ConnectFetchError={t3.fetchError}
        t3ConnectBusy={t3.busy}
        t3ConnectBusyLinks={t3.busyLinks}
        onLogin={t3.startLogin}
        onCancelLogin={t3.cancelLogin}
        onDisconnect={t3.disconnect}
        onSetConnected={(sandboxId, enabled, profile) => void t3.setSandboxLink(sandboxId, enabled, profile)}
        onClose={() => setT3LinksTarget(null)}
        onToast={showToast}
        onLinkGenerated={(sandboxId, url) => {
          inventory.recordPairUrl(sandboxId, url);
          setT3LinksTarget((prev) =>
            prev && prev.id === sandboxId ? { ...prev, t3_pair_url: url } : prev,
          );
        }}
      />
    </DashboardContext.Provider>
  );
}
