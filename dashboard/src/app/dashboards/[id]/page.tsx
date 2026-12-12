"use client";

import { useParams } from "next/navigation";

import type { Dashboard } from "@/lib/api";
import { useBackend } from "@/lib/useBackend";

export default function DashboardPage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading } = useBackend<Dashboard>(`/dashboards/${encodeURIComponent(id)}`);

  if (loading) {
    return null;
  }
  if (!data) {
    return <p className="text-sm text-rose-700">{error}</p>;
  }
  return (
    <div className="space-y-2">
      <h1 className="text-xl font-semibold">{data.title}</h1>
      <p className="text-slate-600">{data.description}</p>
      <p className="text-sm text-slate-500">
        Reads: {data.entities.join(", ")}. No views yet: they come with the change feed reader.
      </p>
    </div>
  );
}
