"use client";

import type { DashboardsResponse } from "./api";
import { useBackend } from "./useBackend";

// The menu from configs/dashboards.json, as the backend lists it.
export function useDashboards() {
  return useBackend<DashboardsResponse>("/dashboards");
}
