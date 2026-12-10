"use client";

import { KeyRound } from "lucide-react";
import type { ProjectEnvironment } from "@dashboard/types";

/**
 * Read-only names and masked values for a project's Local and Staging environments.
 *
 * The Factory Host decrypts only to display; the API never returns a value and the page
 * has no reveal action (ADR 0182).
 */
export function ProjectEnvironmentsPanel({
  environments,
}: {
  environments: ProjectEnvironment[];
}) {
  if (environments.length === 0) return null;

  return (
    <section
      aria-labelledby="project-environments"
      className="space-y-3 rounded-2xl border border-hairline bg-surface-soft p-4 sm:p-5"
    >
      <div>
        <h3 id="project-environments" className="text-sm font-semibold text-ink">
          Project environments
        </h3>
        <p className="mt-1 text-xs text-muted">
          Variable names only. The Factory Host decrypts these files to display them; values never
          reach the browser and cannot be revealed here.
        </p>
      </div>

      <div className="grid gap-3 lg:grid-cols-2">
        {environments.map((environment) => (
          <div
            key={environment.name}
            className="rounded-xl border border-hairline bg-canvas p-3"
          >
            <div className="flex items-center gap-2">
              <KeyRound className="h-3.5 w-3.5 text-primary" />
              <h4 className="font-mono text-xs font-semibold text-ink">{environment.name}</h4>
            </div>
            {environment.error ? (
              <p role="alert" className="mt-2 text-[11px] text-warning">
                {environment.error}
              </p>
            ) : environment.variables.length === 0 ? (
              <p className="mt-2 text-[11px] text-muted">No variables recorded.</p>
            ) : (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full text-left text-[11px]">
                  <thead className="text-[10px] uppercase tracking-wider text-muted">
                    <tr>
                      <th scope="col" className="pb-1 pr-3 font-semibold">Variable</th>
                      <th scope="col" className="pb-1 font-semibold">Value</th>
                    </tr>
                  </thead>
                  <tbody className="font-mono text-body">
                    {environment.variables.map((variable) => (
                      <tr key={variable.name} className="border-t border-hairline/70">
                        <td className="py-1 pr-3 text-ink">{variable.name}</td>
                        <td className="py-1 text-muted" aria-label={`${variable.name} value is hidden`}>
                          {variable.masked_value}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
