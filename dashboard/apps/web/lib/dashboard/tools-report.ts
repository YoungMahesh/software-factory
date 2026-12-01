import { ToolsReportSchema, type ToolEntry } from "@dashboard/types";
import { createStore, type Observable } from "./store";

export interface ToolsReportState {
  /** Every tool the Local Factory runner checked; empty on a Factory Host. */
  tools: ToolEntry[];
  /** True when a Local Factory saved a report. A Factory Host has none, so no tool item is ever shown. */
  available: boolean;
  /** `idle` before the first load; anything but `ready` means the Setup Checklist shows no tool items. */
  status: "idle" | "ready" | "unavailable";
}

/**
 * The Local Factory's startup tool report for the Setup Checklist (ADR 0131, decision 4). The check
 * itself runs in `pnpm run dev`; this only reads the saved result from the Factory Backend.
 */
export interface ToolsReport extends Observable<ToolsReportState> {
  /** Load the report. A failure is logged and marks the module unavailable; it never throws. */
  load(): Promise<void>;
}

export function createToolsReport(initial: Partial<ToolsReportState> = {}): ToolsReport {
  const store = createStore<ToolsReportState>({ tools: [], available: false, status: "idle", ...initial });
  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    async load() {
      try {
        const res = await fetch("/api/host-config/tools", { cache: "no-store" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const report = ToolsReportSchema.parse(await res.json());
        store.set({ tools: report.tools, available: report.available, status: "ready" });
      } catch (err) {
        console.error("Failed loading the tool report:", err);
        store.set({ status: "unavailable" });
      }
    },
  };
}
