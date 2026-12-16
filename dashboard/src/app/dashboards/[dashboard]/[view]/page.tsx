"use client";

import { useParams } from "next/navigation";

import { Frame } from "@/components/Frame";
import { LogsView } from "@/components/logs/LogsView";
import { TableView } from "@/components/table/TableView";
import { TimeseriesView } from "@/components/timeseries/TimeseriesView";
import { useDashboards } from "@/lib/useDashboards";

export default function ViewPage() {
  const params = useParams<{ dashboard: string; view: string }>();
  const { data, error } = useDashboards();

  if (!data) {
    return (
      <Frame title="Loading">{error && <p className="p-4 text-sm text-red-600">{error}</p>}</Frame>
    );
  }
  const dashboard = data.dashboards.find((d) => d.id === params.dashboard);
  const view = dashboard?.views.find((v) => v.id === params.view);
  if (!dashboard || !view) {
    return (
      <Frame title="Not found">
        <p className="p-4 text-sm text-red-600">
          No view {params.dashboard}/{params.view}.
        </p>
      </Frame>
    );
  }
  // Keyed by view, so nothing of one view's state carries into another.
  const key = `${dashboard.id}/${view.id}`;
  if (view.type === "timeseries") {
    return <TimeseriesView key={key} dashboard={dashboard} view={view} />;
  }
  if (view.type === "table") {
    return <TableView key={key} dashboard={dashboard} view={view} />;
  }
  return <LogsView key={key} dashboard={dashboard} view={view} />;
}
