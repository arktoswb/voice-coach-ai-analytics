"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { viewPath } from "@/lib/api";
import { useDashboards } from "@/lib/useDashboards";

// Each dashboard as a heading, with its views under it.
export function Menu() {
  const pathname = usePathname();
  const { data, error } = useDashboards();

  return (
    <nav className="w-60 shrink-0 overflow-y-auto border-r border-slate-200 bg-white pb-6">
      <div className="px-4 py-4 text-sm font-semibold">{data?.title ?? "Analytics"}</div>
      {error && !data && <p className="px-4 text-xs text-rose-700">{error}</p>}
      {data?.dashboards.map((dashboard) => (
        <section key={dashboard.id} className="mb-4">
          <h2
            title={dashboard.description}
            className="px-4 pb-1 text-xs font-semibold uppercase tracking-wide text-slate-500"
          >
            {dashboard.title}
          </h2>
          <ul className="space-y-0.5 px-2">
            {dashboard.views.map((view) => {
              const href = viewPath(dashboard, view);
              const active = pathname === href;
              return (
                <li key={view.id}>
                  <Link
                    href={href}
                    title={view.description}
                    className={`block rounded-md px-3 py-1.5 text-sm ${
                      active ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"
                    }`}
                  >
                    {view.title}
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </nav>
  );
}
