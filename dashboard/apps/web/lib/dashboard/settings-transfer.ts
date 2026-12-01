import {
  SettingsTransferPreviewSchema,
  SettingsTransferResultSchema,
  type SettingsTransferPreview,
  type SettingsTransferResult,
} from "@dashboard/types";
import { extractApiError } from "@/lib/format";
import type { Notify } from "./feedback";
import { createStore, type Observable } from "./store";

/** Where an import is: nothing chosen, a file previewed against this Factory, or applied. */
export type SettingsTransferPhase = "idle" | "reading" | "previewed" | "applying" | "applied";

export interface SettingsTransferState {
  phase: SettingsTransferPhase;
  exporting: boolean;
  fileName: string | null;
  /** The parsed file, held so the preview and the apply read the same bytes. */
  document: unknown;
  preview: SettingsTransferPreview | null;
  /** Section ids the operator ticked to import. */
  selected: string[];
  result: SettingsTransferResult | null;
  /** A problem with the chosen file, or with applying it; the file stays chosen so it can be retried. */
  error: string;
}

export interface DownloadPort {
  (fileName: string, text: string): void;
}

/**
 * Settings Export and import (ADR 0132). Export downloads a secret-free file the backend builds.
 * Import is two steps: `choose` previews a file against this Factory, then `apply` replaces the
 * ticked sections. Nothing here handles a credential: the backend never puts one in the file.
 */
export interface SettingsTransfer extends Observable<SettingsTransferState> {
  exportSettings(): Promise<void>;
  /** Read a chosen file's text and preview it. A bad file is an `error`, not a throw. */
  choose(fileName: string, text: string): Promise<void>;
  toggle(sectionId: string): void;
  apply(): Promise<void>;
  /** Forget the chosen file and any result. */
  reset(): void;
}

export interface SettingsTransferDeps {
  notify: Notify;
  download?: DownloadPort;
}

export const EXPORT_FILE_NAME = "software-factory-settings.json";

export function browserDownload(fileName: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(url);
}

const message = (err: unknown) => (err instanceof Error ? err.message : String(err));
const EMPTY: SettingsTransferState = {
  phase: "idle",
  exporting: false,
  fileName: null,
  document: null,
  preview: null,
  selected: [],
  result: null,
  error: "",
};

/** Sections that would change something are ticked by default; unchanged ones have nothing to import. */
export const defaultSelection = (preview: SettingsTransferPreview) =>
  preview.sections.filter((s) => s.status !== "unchanged").map((s) => s.id);

export function createSettingsTransfer(
  { notify, download = browserDownload }: SettingsTransferDeps,
  initial: Partial<SettingsTransferState> = {},
): SettingsTransfer {
  const store = createStore<SettingsTransferState>({ ...EMPTY, ...initial });

  async function post<T>(path: string, body: unknown, parse: (value: unknown) => T): Promise<T> {
    const res = await fetch(`/api/settings-transfer/${path}`, {
      method: "POST",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error((await extractApiError(res)).message);
    return parse(await res.json());
  }

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,

    async exportSettings() {
      if (store.snapshot().exporting) return;
      store.update((s) => ({ ...s, exporting: true }));
      try {
        const res = await fetch("/api/settings-transfer/export", { cache: "no-store" });
        if (!res.ok) throw new Error((await extractApiError(res)).message);
        download(EXPORT_FILE_NAME, JSON.stringify(await res.json(), null, 2) + "\n");
        notify("Settings Export downloaded.", "success");
      } catch (err) {
        notify(`Exporting settings failed: ${message(err)}`, "error");
      } finally {
        store.update((s) => ({ ...s, exporting: false }));
      }
    },

    async choose(fileName, text) {
      store.update((s) => ({ ...EMPTY, exporting: s.exporting, phase: "reading", fileName }));
      let document: unknown;
      try {
        document = JSON.parse(text);
      } catch {
        store.update((s) => ({ ...s, phase: "idle", error: "That file is not valid JSON." }));
        return;
      }
      try {
        const preview = await post("preview", { document }, (body) => SettingsTransferPreviewSchema.parse(body));
        store.update((s) => ({ ...s, phase: "previewed", document, preview, selected: defaultSelection(preview) }));
      } catch (err) {
        store.update((s) => ({ ...s, phase: "idle", error: message(err) }));
      }
    },

    toggle(sectionId) {
      store.update((s) => ({
        ...s,
        selected: s.selected.includes(sectionId) ? s.selected.filter((id) => id !== sectionId) : [...s.selected, sectionId],
      }));
    },

    async apply() {
      const { phase, document, selected } = store.snapshot();
      if (phase !== "previewed" || selected.length === 0) return;
      store.update((s) => ({ ...s, phase: "applying", error: "" }));
      try {
        const result = await post("apply", { document, sections: selected }, (body) => SettingsTransferResultSchema.parse(body));
        store.update((s) => ({ ...s, phase: "applied", result }));
        const failed = result.sections.filter((s) => s.outcome === "failed").length;
        if (failed) notify(`${failed} section${failed === 1 ? "" : "s"} could not be imported.`, "error");
        else notify("Settings imported.", "success");
      } catch (err) {
        store.update((s) => ({ ...s, phase: "previewed", error: message(err) }));
      }
    },

    reset() {
      store.update((s) => ({ ...EMPTY, exporting: s.exporting }));
    },
  };
}
