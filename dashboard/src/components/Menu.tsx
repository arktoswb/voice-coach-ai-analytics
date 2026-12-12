"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import type { DashboardsResponse } from "@/lib/api";
import { useBackend } from "@/lib/useBackend";

// The dashboards from configs/dashboards.json, in order, as the backend lists them.
export function Menu() {
  const pathname = usePathname();
  const { data, error } = useBackend<DashboardsResponse>("/dashboards");

  return (
    <nav className="flex w-56 shrink-0 flex-col border-r border-slate-200 bg-white">
      <div className="px-4 py-4 text-sm font-semibold">{data?.title ?? "Analytics"}</div>
      {error && !data && <p className="px-4 text-xs text-rose-700">{error}</p>}
      <ul className="space-y-0.5 px-2">
        {data?.dashboards.map((dashboard) => {
          const href = `/dashboards/${dashboard.id}`;
          const active = pathname === href;
          return (
            <li key={dashboard.id}>
              <Link
                href={href}
                title={dashboard.description}
                className={`block rounded-md px-3 py-1.5 text-sm ${
                  active ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"
                }`}
              >
                {dashboard.title}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
