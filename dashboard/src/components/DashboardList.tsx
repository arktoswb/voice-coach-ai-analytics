"use client";

import { BarChart3, FileText, Table } from "lucide-react";
import Link from "next/link";

import { viewPath, type ViewType } from "@/lib/api";
import { useDashboards } from "@/lib/useDashboards";

import { Frame } from "./Frame";

const ICONS: Record<ViewType, typeof BarChart3> = {
  timeseries: BarChart3,
  table: Table,
  logs: FileText,
};

// The front page: every dashboard with its views.
export function DashboardList() {
  const { data, error } = useDashboards();
  return (
    <Frame title={data?.title ?? "Analytics"} description="Dashboards and their views.">
      <div className="grid grid-cols-1 gap-4 p-4 lg:grid-cols-2 2xl:grid-cols-3">
        {error && !data && <p className="text-sm text-red-600">{error}</p>}
        {data?.dashboards.map((dashboard) => (
          <section key={dashboard.id} className="rounded-lg border border-gray-300 bg-white p-4">
            <h2 className="font-semibold">{dashboard.title}</h2>
            <p className="mb-3 text-sm text-gray-600">{dashboard.description}</p>
            <ul className="space-y-1">
              {dashboard.views.map((view) => {
                const Icon = ICONS[view.type];
                return (
                  <li key={view.id}>
                    <Link
                      href={viewPath(dashboard, view)}
                      className="flex items-start gap-2 rounded-md p-2 hover:bg-gray-100"
                    >
                      <Icon size={16} className="mt-0.5 shrink-0 text-blue-600" />
                      <span>
                        <span className="block text-sm font-medium">{view.title}</span>
                        <span className="block text-xs text-gray-500">{view.description}</span>
                      </span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>
    </Frame>
  );
}
