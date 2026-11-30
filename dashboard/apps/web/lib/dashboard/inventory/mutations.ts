import type { FactoryAppView, SandboxSummary, SnapshotSummary } from "@dashboard/types";
import { extractApiError } from "@/lib/format";
import type { Core } from "./types";

const message = (err: unknown) => (err instanceof Error ? err.message : String(err));

export interface Mutations {
  openFactoryApp(app: FactoryAppView): Promise<void>;
  deleteFactoryApp(app: FactoryAppView): Promise<void>;
  terminateSandbox(sandbox: SandboxSummary): Promise<void>;
  deleteSnapshotRecord(snapshot: SnapshotSummary): Promise<void>;
  recordPairUrl(sandboxId: string, url: string): void;
}

/**
 * Changes to what exists: each asks first where it destroys something, reports the result, and
 * refreshes every list afterwards so no caller can forget to.
 */
export function createMutations(
  { store, deps }: Core,
  reload: (options: { silent: boolean }) => Promise<void>,
): Mutations {
  const { notify, confirm } = deps;

  async function openFactoryApp(app: FactoryAppView) {
    try {
      const res = await fetch(`/api/apps/${encodeURIComponent(app.app_id)}/open`, { method: "POST" });
      if (!res.ok) {
        const err = await extractApiError(res);
        if (res.status === 409 && err.code === "sandbox_stopped") {
          notify("Sandbox stopped — use Relaunch or Resume Snapshot.", "error");
          await reload({ silent: true });
          return;
        }
        throw new Error(err.message);
      }
      const data = (await res.json()) as { handoff_url: string };
      deps.navigate(data.handoff_url);
    } catch (err) {
      notify(`Could not open T3 chat: ${message(err)}`, "error");
    }
  }

  async function deleteFactoryApp(app: FactoryAppView) {
    const accepted = await confirm({
      title: "Delete Factory App",
      message:
        app.runtime_status === "running"
          ? `Delete "${app.title}" and remove its workspace from the sandbox? (The sandbox and its other workspaces keep running.)`
          : `Delete "${app.title}" from Factory Apps?`,
      confirmLabel: "Delete",
      destructive: true,
    });
    if (!accepted) return;
    try {
      const res = await fetch(`/api/apps/${encodeURIComponent(app.app_id)}`, { method: "DELETE" });
      if (!res.ok) throw new Error((await extractApiError(res)).message);
      notify(`Deleted "${app.title}".`);
      await reload({ silent: false });
    } catch (err) {
      notify(`Delete failed: ${message(err)}`, "error");
    }
  }

  async function terminateSandbox(sandbox: SandboxSummary) {
    const accepted = await confirm({
      title: "Terminate Sandbox",
      message: `Are you sure you want to terminate sandbox ${sandbox.name ? `${sandbox.name} (${sandbox.id})` : sandbox.id}?`,
      confirmLabel: "Terminate",
      destructive: true,
    });
    if (!accepted) return;
    try {
      const profileParam = sandbox.profile ? `?profile=${encodeURIComponent(sandbox.profile)}` : "";
      const res = await fetch(`/api/sandboxes/${encodeURIComponent(sandbox.id)}/terminate${profileParam}`, {
        method: "POST",
      });
      if (!res.ok) throw new Error((await extractApiError(res, "Termination failed")).message);
      notify(`Sandbox ${sandbox.id} terminated.`);
      store.update((state) => {
        if (!(sandbox.id in state.sandboxCosts)) return state;
        const sandboxCosts = { ...state.sandboxCosts };
        delete sandboxCosts[sandbox.id];
        return { ...state, sandboxCosts };
      });
      await reload({ silent: false });
    } catch (err) {
      notify(`Error terminating sandbox: ${message(err)}`, "error");
    }
  }

  async function deleteSnapshotRecord(snapshot: SnapshotSummary) {
    const accepted = await confirm({
      title: "Remove Snapshot Record",
      message: `Remove snapshot record ${snapshot.image_id} from the registry?`,
      confirmLabel: "Remove",
      destructive: true,
    });
    if (!accepted) return;
    try {
      const res = await fetch(`/api/snapshots/${encodeURIComponent(snapshot.image_id)}`, { method: "DELETE" });
      if (!res.ok) throw new Error((await extractApiError(res)).message);
      notify("Snapshot record removed.");
      await reload({ silent: false });
    } catch (err) {
      notify(`Error deleting snapshot record: ${message(err)}`, "error");
    }
  }

  return {
    openFactoryApp,
    deleteFactoryApp,
    terminateSandbox,
    deleteSnapshotRecord,
    recordPairUrl: (sandboxId, url) =>
      store.update((state) => ({
        ...state,
        sandboxes: state.sandboxes.map((item) =>
          item.id === sandboxId ? { ...item, t3_pair_url: url } : item,
        ),
      })),
  };
}
