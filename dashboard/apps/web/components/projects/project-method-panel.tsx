"use client";

import { useEffect, useId, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ChevronDown, Loader2 } from "lucide-react";
import type { ConnectProjectSkill, ProjectWorkflow } from "@dashboard/types";
import { fetchConnectProjectSkill, fetchProjectWorkflow } from "@/lib/projects";

function WorkflowDiagram({ diagram }: { diagram: string }) {
  const host = useRef<HTMLDivElement | null>(null);
  const rawId = useId();
  const id = `project-workflow-${rawId.replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const mermaid = (await import("mermaid")).default;
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: "loose",
          htmlLabels: true,
          flowchart: { useMaxWidth: true, curve: "basis" },
        });
        const { svg } = await mermaid.render(id, diagram);
        if (!cancelled && host.current) {
          host.current.innerHTML = svg;
          setError("");
        }
      } catch {
        if (!cancelled) setError("The workflow diagram could not be rendered.");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [diagram, id]);

  if (error) return <p className="text-xs text-muted">{error}</p>;
  return (
    <div
      ref={host}
      aria-label="Connection workflow diagram"
      className="overflow-x-auto rounded-xl border border-hairline bg-canvas p-3 [&_svg]:mx-auto [&_svg]:max-w-full"
    />
  );
}

function SkillExpander({ skill }: { skill: ConnectProjectSkill }) {
  return (
    <details className="group rounded-xl border border-hairline bg-canvas">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-xs font-semibold text-ink">
        <span>
          Read the connect-project skill
          <span className="ml-2 font-mono text-[10px] font-normal text-muted">
            sha256 {skill.sha256.slice(0, 12)}…
          </span>
        </span>
        <ChevronDown className="h-4 w-4 text-muted transition-transform group-open:rotate-180" />
      </summary>
      <div className="space-y-3 border-t border-hairline px-4 py-3">
        <p className="text-[11px] text-muted">
          The same Markdown a Development Sandbox receives. A sandbox resumed from an older Filesystem
          Snapshot may carry an older copy.{" "}
          <a
            href={skill.source_url}
            target="_blank"
            rel="noreferrer"
            className="underline text-primary-active"
          >
            Open the public source
          </a>
        </p>
        <div className="max-h-[32rem] overflow-y-auto rounded-lg border border-hairline bg-surface-soft p-4 text-xs text-body">
          <Markdown remarkPlugins={[remarkGfm]} skipHtml>
            {skill.markdown.replace(/^---\n[\s\S]*?\n---\n?/, "")}
          </Markdown>
        </div>
      </div>
    </details>
  );
}

export function ProjectMethodPanel({
  initialWorkflow = null,
  initialSkill = null,
}: {
  initialWorkflow?: ProjectWorkflow | null;
  initialSkill?: ConnectProjectSkill | null;
}) {
  const [workflow, setWorkflow] = useState<ProjectWorkflow | null>(initialWorkflow);
  const [skill, setSkill] = useState<ConnectProjectSkill | null>(initialSkill);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (workflow && skill) return;
    const controller = new AbortController();
    void Promise.all([
      workflow ? Promise.resolve(workflow) : fetchProjectWorkflow(controller.signal),
      skill ? Promise.resolve(skill) : fetchConnectProjectSkill(controller.signal),
    ]).then(
      ([nextWorkflow, nextSkill]) => {
        if (controller.signal.aborted) return;
        setWorkflow(nextWorkflow);
        setSkill(nextSkill);
        setError(null);
      },
      (err: unknown) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : String(err));
        }
      },
    );
    return () => controller.abort();
  }, [skill, workflow]);

  return (
    <section
      aria-labelledby="how-connecting-works"
      className="space-y-4 rounded-2xl border border-hairline bg-surface-soft p-4 sm:p-5"
    >
      <div>
        <h2 id="how-connecting-works" className="text-sm font-semibold text-ink">
          How connecting works
        </h2>
        <p className="mt-1 text-xs text-muted">
          The seven steps below are the same for this page and the <code className="font-mono">connect-project</code>{" "}
          skill in a Development Sandbox. The Project API owns the rules; the page and the skill only collect your
          input and show the result.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-warning/40 bg-warning/10 px-3.5 py-2.5 text-xs text-ink">
          The workflow reference could not be loaded: {error}
        </div>
      )}

      {!workflow ? (
        <p className="flex items-center gap-2 text-xs text-muted" role="status">
          <Loader2 className="h-3.5 w-3.5 animate-spin" /> Loading the connection workflow…
        </p>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[44rem] text-left text-xs">
              <caption className="sr-only">The seven steps for connecting a Factory Project</caption>
              <thead className="text-[10px] uppercase tracking-wider text-muted">
                <tr>
                  <th scope="col" className="pb-2 pr-3 font-semibold">#</th>
                  <th scope="col" className="pb-2 pr-3 font-semibold">Step</th>
                  <th scope="col" className="pb-2 pr-3 font-semibold">What happens</th>
                  <th scope="col" className="pb-2 pr-3 font-semibold">Writes / does not write</th>
                  <th scope="col" className="pb-2 font-semibold">Runs in</th>
                </tr>
              </thead>
              <tbody className="text-body">
                {workflow.steps.map((step) => (
                  <tr key={step.id} className="border-t border-hairline/70 align-top">
                    <td className="py-2 pr-3 font-mono text-muted">{step.number}</td>
                    <th scope="row" className="py-2 pr-3 font-semibold text-ink">{step.title}</th>
                    <td className="py-2 pr-3">{step.summary}</td>
                    <td className="py-2 pr-3 text-muted">{step.writes}</td>
                    <td className="py-2 text-muted">{step.runs_in}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <WorkflowDiagram diagram={workflow.diagram} />
        </>
      )}

      {skill ? (
        <SkillExpander skill={skill} />
      ) : (
        !error && (
          <p className="text-xs text-muted" role="status">
            Loading the connect-project skill…
          </p>
        )
      )}
    </section>
  );
}
