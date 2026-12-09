"use client";

import { useMemo, useState } from "react";
import type { CachedGitHubRepo, Project } from "@dashboard/types";
import { Plus, RefreshCw } from "lucide-react";

export function ConnectRepoPanel({
  connectedProjects,
  catalogRepos,
  refreshingCatalog,
  connecting,
  onRefreshCatalog,
  onConnect,
}: {
  connectedProjects: Project[];
  catalogRepos: CachedGitHubRepo[];
  refreshingCatalog: boolean;
  connecting: boolean;
  onRefreshCatalog?: () => void | Promise<unknown>;
  onConnect: (repo: string) => void | Promise<unknown>;
}) {
  const [selectedCatalogRepo, setSelectedCatalogRepo] = useState("");
  const [customRepo, setCustomRepo] = useState("");

  const connectedNames = useMemo(
    () => new Set(connectedProjects.map((p) => p.repo.toLowerCase())),
    [connectedProjects],
  );

  const availableRepos = useMemo(
    () => catalogRepos.filter((r) => !connectedNames.has(r.name.toLowerCase())),
    [catalogRepos, connectedNames],
  );

  const targetRepo = (customRepo.trim() || selectedCatalogRepo.trim());

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!targetRepo || connecting) return;
    await onConnect(targetRepo);
    setCustomRepo("");
    setSelectedCatalogRepo("");
  }

  return (
    <form
      onSubmit={(e) => void handleSubmit(e)}
      className="rounded-2xl border border-hairline bg-surface-soft p-4 space-y-3"
    >
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-ink">Step 1 — Connect an existing repository</h3>
          <p className="text-xs text-muted">
            Registers the repository in the Central Config Store (<code className="font-mono">projects/&lt;repo&gt;/features.yml</code>) without editing its code.
          </p>
        </div>
        {onRefreshCatalog && (
          <button
            type="button"
            disabled={refreshingCatalog}
            onClick={() => void onRefreshCatalog()}
            className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg border border-hairline bg-canvas hover:bg-surface-card text-xs font-medium text-ink disabled:opacity-45 self-start sm:self-auto"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshingCatalog ? "animate-spin" : ""}`} />
            <span>Refresh catalog</span>
          </button>
        )}
      </div>

      <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] items-end">
        <label className="block text-xs font-medium text-body min-w-0">
          <span>From Repository Catalog</span>
          <select
            aria-label="Catalog repository"
            value={selectedCatalogRepo}
            onChange={(e) => {
              setSelectedCatalogRepo(e.target.value);
              if (e.target.value) setCustomRepo("");
            }}
            className="mt-1 w-full rounded-lg border border-hairline bg-canvas px-3 py-2 text-base sm:text-xs text-ink focus:outline-none focus:border-primary"
          >
            <option value="">Choose an unconnected repository…</option>
            {availableRepos.map((repo) => (
              <option key={repo.full_name} value={repo.name}>
                {repo.full_name}
              </option>
            ))}
          </select>
        </label>

        <label className="block text-xs font-medium text-body min-w-0">
          <span>Or enter repository name</span>
          <input
            type="text"
            aria-label="Repository name"
            value={customRepo}
            onChange={(e) => {
              setCustomRepo(e.target.value);
              if (e.target.value.trim()) setSelectedCatalogRepo("");
            }}
            placeholder="my-service or org/my-service"
            className="mt-1 w-full rounded-lg border border-hairline bg-canvas px-3 py-2 font-mono text-base sm:text-xs text-ink placeholder:text-muted-soft focus:outline-none focus:border-primary"
          />
        </label>

        <button
          type="submit"
          disabled={!targetRepo || connecting}
          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-primary hover:bg-primary-active text-on-primary text-xs font-semibold disabled:opacity-45 disabled:cursor-not-allowed whitespace-nowrap"
        >
          <Plus className="w-3.5 h-3.5" />
          <span>{connecting ? "Connecting…" : "Connect project"}</span>
        </button>
      </div>
    </form>
  );
}
