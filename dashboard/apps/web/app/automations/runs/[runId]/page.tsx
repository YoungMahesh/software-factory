"use client";

import { useState } from "react";
import { useParams } from "next/navigation";
import { Sparkles } from "lucide-react";
import { AutomationLiveRun } from "@/components/automation-live-run";
import { AutomationRunCanvas } from "@/components/automation-run-canvas";
import {
  DEMO_RUNS,
  DEMO_RUN_LABELS,
  DEMO_RUN_ORDER,
  type DemoRunKey,
} from "@/lib/dashboard/automation-orchestration";

const button =
  "rounded-full border border-hairline bg-canvas px-2.5 py-1 text-[11px] font-medium text-muted transition hover:border-primary/40 hover:text-ink";
const activeButton = "border-primary/40 bg-primary/10 text-primary-active";

export default function AutomationRunPage() {
  const params = useParams<{ runId: string }>();
  const runId = Array.isArray(params?.runId) ? params.runId[0] : params?.runId;
  const [demoKey, setDemoKey] = useState<DemoRunKey>("running");

  if (runId !== "demo") {
    return <AutomationLiveRun runId={runId || ""} />;
  }

  const run = DEMO_RUNS[demoKey];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-primary/30 bg-primary/10 p-3">
        <div className="flex items-start gap-2">
          <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-primary-active" />
          <div>
            <p className="text-xs font-semibold text-ink">Design preview · seeded orchestration data</p>
            <p className="text-[11px] text-muted">Switch the run state to inspect the plan, the activity feed, and the review gate.</p>
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Preview run state">
          {DEMO_RUN_ORDER.map((key) => (
            <button
              key={key}
              type="button"
              className={`${button} ${demoKey === key ? activeButton : ""}`}
              aria-pressed={demoKey === key}
              onClick={() => setDemoKey(key)}
            >
              {DEMO_RUN_LABELS[key]}
            </button>
          ))}
        </div>
      </div>
      <AutomationRunCanvas key={demoKey} run={run} preview />
    </div>
  );
}
