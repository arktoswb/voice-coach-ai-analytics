// Calls to the backend, through the /api/ rewrite in next.config.ts. The
// shapes match the backend's response models in app/routers/.

export type ViewType = "timeseries" | "table" | "logs";

type ViewBase = {
  id: string;
  title: string;
  description: string;
  // The metrics entity the view reads, as /analytics/<entity>/ serves it.
  entity: string;
  // Conditions always applied.
  filters: string[];
};

export type SortOrder = "asc" | "desc";
export type AbsentMetrics = "nullify" | "accept_subset" | "all_or_nothing";
export type Aggregate =
  | "count"
  | "sum"
  | "mean"
  | "min"
  | "max"
  | "percentile"
  | "share"
  | "distinct"
  | "returning"
  | "retention";

export type TableView = ViewBase & {
  type: "table";
  slices: string[];
  columns: string[];
  sort_by: string | null;
  sort_order: SortOrder;
  absent_metrics: AbsentMetrics;
};

export type LogsView = ViewBase & {
  type: "logs";
  groups: string[];
  columns: string[];
};

export type SeriesLine = {
  label: string;
  aggregate: Aggregate;
  field: string | null;
  filters: string[];
  slice_field: string | null;
  min_previous: number | null;
  percentile: number | null;
  match: string[];
  parameters: LineParameter[];
};

// A value of a metric a viewer may change, such as a latency threshold. The
// line's conditions on that metric use it as {id}; POST .../series takes its
// value in parameters, by graph id, then line label, then parameter id.
export type LineParameter = {
  id: string;
  metric: string;
  value: number;
};

export type SeriesGraph = {
  id: string;
  title: string;
  description: string;
  granularity: string;
  lines: SeriesLine[];
};

export type TimeseriesView = ViewBase & {
  type: "timeseries";
  days: number | null;
  graphs: SeriesGraph[];
};

export type DashboardView = TableView | LogsView | TimeseriesView;

export type Dashboard = {
  id: string;
  title: string;
  description: string;
  views: DashboardView[];
};

export type DashboardsResponse = {
  title: string;
  refresh_interval_seconds: number;
  dashboards: Dashboard[];
};

export function viewPath(dashboard: Dashboard, view: DashboardView): string {
  return `/dashboards/${dashboard.id}/${view.id}`;
}

export type StatusResponse = {
  source: {
    url: string;
    api_version: string;
    reachable: boolean;
    service_api_version: string | null;
    error: string | null;
    analytics_key_set: boolean;
  };
  feed: {
    refresh_interval_seconds: number;
    last_sequence: number | null;
    updated_at: string | null;
    last_pull_at: string | null;
    rebuilt_at: string | null;
    last_error: string | null;
  };
};

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number | null,
  ) {
    super(message);
  }
}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { cache: "no-store", signal });
  } catch {
    throw new ApiError("The backend is not reachable. Start it with uv run dev.", null);
  }
  if (!response.ok) {
    throw new ApiError(`The backend answered ${response.status} for ${path}.`, response.status);
  }
  return (await response.json()) as T;
}
