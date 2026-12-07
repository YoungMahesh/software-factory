"use client";

import { useCallback, useEffect, useState } from "react";
import type { Project } from "@dashboard/types";
import { fetchProjects } from "@/lib/projects";

interface ProjectsState {
  projects: Project[] | null;
  error: string | null;
}

/** The connected Factory Projects, or null until the first load finishes. */
export function useProjects(): ProjectsState & { reload: () => Promise<void> } {
  const [state, setState] = useState<ProjectsState>({ projects: null, error: null });

  const applyLoadResult = useCallback((promise: Promise<Project[]>, signal?: AbortSignal) => {
    return promise.then(
      (projects) => {
        if (!signal?.aborted) setState({ projects, error: null });
      },
      (error) => {
        if (!signal?.aborted) {
          setState({ projects: null, error: error instanceof Error ? error.message : String(error) });
        }
      },
    );
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void applyLoadResult(fetchProjects(controller.signal), controller.signal);
    return () => controller.abort();
  }, [applyLoadResult]);

  const reload = useCallback(() => applyLoadResult(fetchProjects()), [applyLoadResult]);

  return { ...state, reload };
}
