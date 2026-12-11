// Time split of a Test Run report (ADR 0187): preflight, setup, test execution and cleanup are reported apart, so a
// comparison of two runs shows which part changed. Stage durations come from the stage rows the suite records.
export const SETUP_STAGES = ["prepare-fixture", "create-issue", "start-services", "runtime-ready", "local-factory-ready"];
export const EXECUTION_STAGES = ["browser-journey", "subagent-evidence", "publication-evidence", "independent-check", "reload-evidence"];
export const CLEANUP_STAGES = ["cleanup"];

/** Milliseconds between a stage's start and finish; a stage that never finished contributes nothing. */
export function stageMilliseconds(stage) {
  if (!stage?.started_at || !stage?.finished_at) return 0;
  return Math.max(0, Date.parse(stage.finished_at) - Date.parse(stage.started_at));
}

function sumStages(stages, ids) {
  return stages.filter((stage) => ids.includes(stage.id)).reduce((total, stage) => total + stageMilliseconds(stage), 0);
}

/**
 * @param {{stages: Array<{id: string, started_at: string | null, finished_at: string | null}>, preflightMs: number, totalMs: number}} input
 */
export function reportTimings({stages, preflightMs, totalMs}) {
  return {
    preflight_ms: Math.max(0, Math.round(preflightMs)),
    setup_ms: sumStages(stages, SETUP_STAGES),
    execution_ms: sumStages(stages, EXECUTION_STAGES),
    cleanup_ms: sumStages(stages, CLEANUP_STAGES),
    total_ms: Math.max(0, Math.round(totalMs)),
  };
}
