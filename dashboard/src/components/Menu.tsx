"use client";

import { BarChart3, FileText, Home, Table } from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { viewPath, type ViewType } from "@/lib/api";
import { useDashboards } from "@/lib/useDashboards";
import { rememberedQuery } from "@/lib/viewState";

const ICONS: Record<ViewType, typeof BarChart3> = {
  timeseries: BarChart3,
  table: Table,
  logs: FileText,
};

// Every dashboard with its views. A view opens as this browser last left it.
export function Menu() {
  const pathname = usePathname();
  const search = useSearchParams();
  const { data, error } = useDashboards();
  const [queries, setQueries] = useState<Record<string, string>>({});

  // Read after mounting: the server has no storage, and the first render
  // must match its HTML.
  useEffect(() => {
    if (!data) {
      return;
    }
    const found: Record<string, string> = {};
    for (const dashboard of data.dashboards) {
      for (const view of dashboard.views) {
        const path = viewPath(dashboard, view);
        found[path] = rememberedQuery(path);
      }
    }
    setQueries(found);
  }, [data, pathname, search]);

  return (
    <div className="space-y-3">
      <Link
        href="/"
        className={`flex items-center gap-2 rounded-md p-2 text-sm ${
          pathname === "/" ? "bg-gray-600" : "bg-gray-800 hover:bg-gray-900"
        }`}
      >
        <Home size={14} />
        All dashboards
      </Link>
      {error && !data && <p className="text-red-300">{error}</p>}
      {data?.dashboards.map((dashboard) => (
        <div key={dashboard.id}>
          <div
            title={dashboard.description}
            className="mb-1 px-1 font-semibold tracking-wide text-gray-300 uppercase"
          >
            {dashboard.title}
          </div>
          <div className="space-y-1">
            {dashboard.views.map((view) => {
              const path = viewPath(dashboard, view);
              const active = pathname === path;
              const Icon = ICONS[view.type];
              const query = queries[path];
              return (
                <Link
                  key={view.id}
                  href={query ? `${path}?${query}` : path}
                  title={view.description}
                  className={`flex items-center gap-2 rounded-md px-3 py-1.5 text-sm ${
                    active ? "cursor-default bg-gray-600 text-gray-100" : "bg-gray-800 hover:bg-gray-900"
                  }`}
                >
                  <Icon size={14} className="shrink-0" />
                  <span className="truncate">{view.title}</span>
                </Link>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
