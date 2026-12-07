/** Stable internal destinations for Issue pages and the graph that links to them. */

export function issueWorkspaceHref(repo: string, number: number): string {
  return `/automations/issues/${number}?repo=${encodeURIComponent(repo)}`;
}

export function automationGraphHref(repo: string): string {
  return repo
    ? `/automations?repo=${encodeURIComponent(repo)}`
    : "/automations";
}
