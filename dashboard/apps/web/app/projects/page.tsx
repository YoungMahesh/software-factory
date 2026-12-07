"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { ProjectsPage } from "@/components/projects-page";

function ProjectsRouteInner() {
  const searchParams = useSearchParams();
  const initialRepo = searchParams.get("repo");
  return <ProjectsPage initialRepo={initialRepo} />;
}

export default function ProjectsRoute() {
  return (
    <Suspense fallback={<p role="status" className="text-xs text-muted">Loading Projects…</p>}>
      <ProjectsRouteInner />
    </Suspense>
  );
}
