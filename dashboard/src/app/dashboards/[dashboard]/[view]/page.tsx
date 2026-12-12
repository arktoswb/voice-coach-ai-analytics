"use client";

import { useParams } from "next/navigation";

import { useDashboards } from "@/lib/useDashboards";

export default function ViewPage() {
  const params = useParams<{ dashboard: string; view: string }>();
  const { data, error } = useDashboards();

  if (!data) {
    return error ? <p className="text-sm text-rose-700">{error}</p> : null;
  }
  const dashboard = data.dashboards.find((d) => d.id === params.dashboard);
  const view = dashboard?.views.find((v) => v.id === params.view);
  if (!dashboard || !view) {
    return <p className="text-sm text-rose-700">No view {params.dashboard}/{params.view}.</p>;
  }
  return (
    <div className="space-y-2">
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{dashboard.title}</p>
      <h1 className="text-xl font-semibold">{view.title}</h1>
      <p className="text-slate-600">{view.description}</p>
      <p className="text-sm text-slate-500">
        A {view.type} view of {view.entities.join(", ")}. No data yet: it comes with the change feed reader.
      </p>
    </div>
  );
}
