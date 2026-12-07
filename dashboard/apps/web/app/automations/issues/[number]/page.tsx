"use client";

import { Suspense } from "react";
import { useParams, useSearchParams } from "next/navigation";
import IssueWorkspacePage from "@/components/issue-workspace-page";

function IssueWorkspaceRouteInner() {
  const params = useParams<{ number: string }>();
  const searchParams = useSearchParams();
  const rawNumber = Array.isArray(params?.number)
    ? params.number[0]
    : params?.number;
  const number = Number(rawNumber);
  const repo = searchParams.get("repo") ?? "";
  return <IssueWorkspacePage repo={repo} number={number} />;
}

export default function IssueWorkspaceRoute() {
  return (
    <Suspense
      fallback={
        <p role="status" className="p-6 text-sm text-muted">
          Loading the issue page…
        </p>
      }
    >
      <IssueWorkspaceRouteInner />
    </Suspense>
  );
}
