// Calls to the backend, through the /api/ rewrite in next.config.ts. The
// shapes match the backend's response models in app/routers/.

export type Dashboard = {
  id: string;
  title: string;
  description: string;
  entities: string[];
};

export type DashboardsResponse = {
  title: string;
  refresh_interval_seconds: number;
  dashboards: Dashboard[];
};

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

export async function getJson<T>(path: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { cache: "no-store" });
  } catch {
    throw new ApiError("The backend is not reachable. Start it with uv run dev.", null);
  }
  if (!response.ok) {
    throw new ApiError(`The backend answered ${response.status} for ${path}.`, response.status);
  }
  return (await response.json()) as T;
}
