"use client";

import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { launchRepositoryName, type LaunchResponse, type SandboxSummary } from "@dashboard/types";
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
import { windowBrowser } from "@/lib/dashboard";
import { IssueEditor } from "@/lib/issue-editor";

interface DashboardContextValue {
  issueEditor: IssueEditor;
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

  const [issueEditor] = useState(() => new IssueEditor());
  useEffect(() => {
    const beforeUnload = (event: BeforeUnloadEvent) => { if (issueEditor.dirty) event.preventDefault(); };
    window.addEventListener("beforeunload", beforeUnload);
    return () => { issueEditor.dispose(); window.removeEventListener("beforeunload", beforeUnload); };
  }, [issueEditor]);
  const t3 = useT3Connect();
  const factorySettings = useFactorySettings();
  const { factorySettings: settingsModule, scratchpadNotes, modalProfile, inventory, builder } =
    useDashboardModules();
  const { selected: selectedProfile, profiles } = useModalProfile();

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

  // Initial hydration
  useEffect(() => {
    async function init() {
      await Promise.all([
        modalProfile.load(),
        builder.loadModels(),
        settingsModule.load(),
        scratchpadNotes.load(),
      ]);
      // The Builder starts on the Default Repository; deselecting it returns to new-app mode.
      builder.preselectDefaultRepository();
      await inventory.reload();

      const pendingLaunch = windowBrowser.pendingLaunchId();
      if (pendingLaunch) await builder.track(pendingLaunch);
    }
    void init();
  }, [builder, inventory, modalProfile, scratchpadNotes, settingsModule]);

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

  const value = useMemo<DashboardContextValue>(
    () => ({
      issueEditor,
      openFreshLaunchModal: () => setFreshModalOpen(true),
      openSnapshotModal: (target) => setSnapshotTarget(target),
      openLaunchFromSnapshotModal: (target) => setLaunchSnapshotTarget(target),
      openT3LinksModal: (target) => setT3LinksTarget(target),
    }),
    [issueEditor],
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
