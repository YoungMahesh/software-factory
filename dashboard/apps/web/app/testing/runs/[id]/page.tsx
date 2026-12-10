import TestingRunDetail from "@/components/testing-run-detail";

export default async function TestingRunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <TestingRunDetail id={id} />;
}
