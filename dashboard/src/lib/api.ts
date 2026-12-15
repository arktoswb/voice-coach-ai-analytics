// Calls to the backend, through the /api/ rewrite in next.config.ts. The
// shapes match the backend's response models in app/routers/.

export type ViewType = "timeseries" | "table" | "logs";

export type DashboardView = {
  id: string;
  title: string;
  description: string;
  type: ViewType;
  entities: string[];
};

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
