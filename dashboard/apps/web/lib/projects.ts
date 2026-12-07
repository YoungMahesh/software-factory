import {
  AdoptionPreviewSchema,
  DecisionSchema,
  LaunchAcceptedResponseSchema,
  ProjectDetailSchema,
  ProjectDetectionSchema,
  ProjectProvisionResultSchema,
  ProjectSchema,
  ProjectsSchema,
  type AdoptionPreview,
  type Decision,
  type LaunchAcceptedResponse,
  type Project,
  type ProjectDetail,
  type ProjectDetection,
  type ProjectProvisionResult,
} from "@dashboard/types";
import { extractApiError } from "@/lib/format";

/** The connected Factory Projects as the Factory Backend serves them (`GET /api/projects`, ADR 0158). */
export async function fetchProjects(signal?: AbortSignal): Promise<Project[]> {
  const response = await fetch("/api/projects", { cache: "no-store", signal });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return ProjectsSchema.parse(await response.json());
}

export async function connectProject(repo: string): Promise<Project> {
  const response = await fetch("/api/projects/connect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ repo }),
  });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return ProjectSchema.parse(await response.json());
}

export async function fetchProjectDetail(repo: string, signal?: AbortSignal): Promise<ProjectDetail> {
  const response = await fetch(`/api/projects/${encodeURIComponent(repo)}/detail`, {
    cache: "no-store",
    signal,
  });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return ProjectDetailSchema.parse(await response.json());
}

export async function detectProjectFeatures(repo: string): Promise<ProjectDetection> {
  const response = await fetch(`/api/projects/${encodeURIComponent(repo)}/detect`, {
    method: "POST",
  });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return ProjectDetectionSchema.parse(await response.json());
}

export async function previewProjectAdoption(
  repo: string,
  payload: {
    features: string[];
    signup_emails?: string[];
    title?: string;
    detection?: ProjectDetection | null;
  },
): Promise<AdoptionPreview> {
  const response = await fetch(`/api/projects/${encodeURIComponent(repo)}/decisions/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return AdoptionPreviewSchema.parse(await response.json());
}

export async function createProjectDecision(
  repo: string,
  payload: {
    features: string[];
    signup_emails?: string[];
    title?: string;
    detection?: ProjectDetection | null;
  },
): Promise<Decision> {
  const response = await fetch(`/api/projects/${encodeURIComponent(repo)}/decisions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return DecisionSchema.parse(await response.json());
}

export async function provisionProject(
  repo: string,
  payload: {
    decision_id: string;
    expected_sha256?: string;
    overwrite?: boolean;
    rotate_auth_secret?: boolean;
  },
): Promise<ProjectProvisionResult> {
  const response = await fetch(`/api/projects/${encodeURIComponent(repo)}/provision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return ProjectProvisionResultSchema.parse(await response.json());
}

export async function launchProjectIntegration(
  repo: string,
  payload: {
    decision_id: string;
    branch?: string;
    profile?: string;
    sandbox_id?: string;
    provider?: string;
    model?: string;
    thought_level?: string;
  },
): Promise<LaunchAcceptedResponse> {
  const response = await fetch(`/api/projects/${encodeURIComponent(repo)}/launch-integration`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error((await extractApiError(response)).message);
  return LaunchAcceptedResponseSchema.parse(await response.json());
}
