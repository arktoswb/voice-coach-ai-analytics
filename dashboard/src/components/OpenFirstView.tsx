"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { viewPath } from "@/lib/api";
import { useDashboards } from "@/lib/useDashboards";

// Opens the first view of a dashboard, or of the first dashboard when none is given.
export function OpenFirstView({ dashboardId }: { dashboardId?: string }) {
  const router = useRouter();
  const { data, error } = useDashboards();
  const dashboard = dashboardId
    ? data?.dashboards.find((d) => d.id === dashboardId)
    : data?.dashboards[0];
  const target = dashboard ? viewPath(dashboard, dashboard.views[0]) : null;

  useEffect(() => {
    if (target) {
      router.replace(target);
    }
  }, [target, router]);

  if (error) {
    return <p className="text-sm text-rose-700">{error}</p>;
  }
  if (data && !dashboard) {
    return <p className="text-sm text-rose-700">No dashboard {dashboardId}.</p>;
  }
  return null;
}
