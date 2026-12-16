"use client";

import { createContext, useContext } from "react";

import type { DashboardsResponse } from "./api";
import { useBackend, type Loaded } from "./useBackend";

const DashboardsContext = createContext<Loaded<DashboardsResponse> | null>(null);

// The menu from configs/dashboards/, as the backend lists it, read once for
// the whole page.
export function DashboardsProvider({ children }: { children: React.ReactNode }) {
  const loaded = useBackend<DashboardsResponse>("/dashboards");
  return <DashboardsContext.Provider value={loaded}>{children}</DashboardsContext.Provider>;
}

export function useDashboards(): Loaded<DashboardsResponse> {
  const found = useContext(DashboardsContext);
  if (!found) {
    throw new Error("useDashboards needs a DashboardsProvider");
  }
  return found;
}
