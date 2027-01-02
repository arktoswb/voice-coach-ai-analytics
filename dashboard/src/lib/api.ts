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
export type Granularity = "day" | "week";
export const AGGREGATES = [
  "count",
  "sum",
  "mean",
  "min",
  "max",
  "percentile",
  "share",
  "distinct",
  "returning",
  "retention",
] as const;
export type Aggregate = (typeof AGGREGATES)[number];

// The aggregates that read a numeric field.
export const NUMBER_AGGREGATES: Aggregate[] = ["sum", "mean", "min", "max", "percentile"];
// The aggregates that count distinct values of a field, the entity's
// distinct field when none is given.
export const DISTINCT_AGGREGATES: Aggregate[] = ["distinct", "returning", "retention"];
// The aggregates that are a share of a denominator: a line of one may set
// min_denominator, and its values are shown as percentages.
export const RATIO_AGGREGATES: Aggregate[] = ["share", "retention"];

export type TableView = ViewBase & {
  type: "table";
  slices: string[];
  columns: string[];
  sort_by: string | null;
  sort_order: SortOrder;
  absent_metrics: AbsentMetrics;
};

export type Timeline = {
  // Fields of a group's summary shown in its header.
  header: string[];
  // Fields whose values, in time order, make the group's path, such as the
  // screens of a visit.
  path: string[];
  // Each entry shows its fields that start with one of these.
  inline_prefixes: string[];
  // The group whose value is the session a play button replays, when set.
  replay_session_field: string | null;
};

export type LogsView = ViewBase & {
  type: "logs";
  groups: string[];
  columns: string[];
  // Groups shown as timelines, oldest entry first, when set.
  timeline: Timeline | null;
};

// A value of a metric a viewer may change, such as a latency threshold. The
// line's conditions on that metric use it as {id}.
export type LineParameter = {
  id: string;
  metric: string;
  value: number;
};

export type SeriesLine = {
  label: string;
  aggregate: Aggregate;
  field: string | null;
  filters: string[];
  slice_field: string | null;
  min_denominator: number | null;
  percentile: number | null;
  match: string[];
  parameters: LineParameter[];
};

export type SeriesGraph = {
  id: string;
  title: string;
  description: string;
  granularity: Granularity;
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
  feed_poll_seconds: number;
  // The replay page a session's play button opens.
  replay_page_url: string;
  dashboards: Dashboard[];
};

export function viewPath(dashboard: Dashboard, view: DashboardView): string {
  return `/dashboards/${dashboard.id}/${view.id}`;
}

export type FeedResponse = {
  last_pull_at: string | null;
  last_error: string | null;
  refresh_interval_seconds: number;
  data_version: string;
};

export type PullResponse = {
  error: string | null;
  changed: number;
};

// Where an entity's entries hold a conversation: paths of a detail field,
// then keys into its value.
export type Conversation = {
  system: string | null;
  messages: { role: string; path: string }[];
};

// GET /analytics/<entity>/schema
export type EntitySchema = {
  entity: string;
  time_field: string;
  distinct_field: string | null;
  detail_fields: string[];
  conversation: Conversation | null;
  fields: {
    metadata: { field: string; category: string }[];
    metrics: string[];
  };
  // By field: what it holds. Fields without a description are left out.
  descriptions: Record<string, string>;
  // By number field: its unit, such as ms, where it has one.
  units: Record<string, string>;
};

export type SliceOption = {
  field: string;
  kind: "value" | "number";
  values: number;
  min?: number;
  max?: number;
};

// A cell of a summary: value when the same in all entries (a metric's mean),
// and min, max and n of a time or number that differs.
export type Cell = {
  value?: unknown;
  min?: unknown;
  max?: unknown;
  sum?: number;
  n?: number;
};

export type Summary = {
  metadata: Record<string, Cell>;
  metrics: Record<string, Cell>;
};

export type TableResponse = {
  columns: { field: string; unit: "timestamp" | "number" | "string" }[];
  // key: the row's slices' values. common: the fields with one value in all
  // the row's entries, other than its slices and the table's common fields.
  rows: { key: Record<string, unknown>; common: Record<string, unknown>; cells: Record<string, Cell | null> }[];
  // The fields with one value in every entry, shown once, not in each row.
  common: Record<string, unknown>;
  filters: string[];
  slices: string[];
  slice_options: SliceOption[];
  sort_by: string | null;
  sort_order: SortOrder;
  total_entries: number;
};

export type LogEntry = {
  name: string;
  metadata: Record<string, unknown>;
  metrics: Record<string, number>;
  details?: Record<string, unknown>;
};

export type LogsResponse = {
  filters: string[];
  groups: string[];
  group_options: SliceOption[];
  total_entries: number;
  total_groups?: number;
  offset: number;
  limit: number;
  entries?: LogEntry[];
  entry_groups?: { key: Record<string, unknown>; summary: Summary; entries: LogEntry[] }[];
};

// One message of POST /dashboards/<d>/views/<v>/series, in the order sent.
export type DrawnLine = {
  label: string;
  slice: string | null;
  slice_kind: "value" | "missing" | "other" | null;
  values: (number | null)[];
};

export type SeriesMessage =
  | { kind: "view"; filters: string[]; days: number | null; graphs: string[] }
  | { kind: "line"; graph: string; line: string; buckets: string[]; partial: boolean; lines: DrawnLine[] }
  | { kind: "error"; graph: string; line: string; detail: string }
  | { kind: "graph"; graph: string }
  | { kind: "done" };

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number | null,
  ) {
    super(message);
  }
}

async function call(path: string, init: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { cache: "no-store", ...init });
  } catch (error) {
    if (init.signal?.aborted) {
      throw error;
    }
    throw new ApiError("The backend is not reachable. Start it with uv run dev.", null);
  }
  if (!response.ok) {
    let detail = "";
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body.detail)) {
        // A request the backend's models reject (422): each problem's message.
        detail = body.detail.map((d: { msg?: unknown }) => String(d?.msg ?? JSON.stringify(d))).join("; ");
      } else {
        detail = JSON.stringify(body.detail);
      }
    } catch {
      detail = "";
    }
    throw new ApiError(
      detail || `The backend answered ${response.status} for ${path}.`,
      response.status,
    );
  }
  return response;
}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  return (await (await call(path, { signal })).json()) as T;
}

export async function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const response = await call(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  return (await response.json()) as T;
}

// POST and read the answer as NDJSON, calling onMessage for each message as
// it arrives.
export async function postStream<T>(
  path: string,
  body: unknown,
  onMessage: (message: T) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await call(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!response.body) {
    throw new ApiError(`No answer body for ${path}.`, response.status);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    pending += decoder.decode(value, { stream: true });
    const lines = pending.split("\n");
    pending = lines.pop() ?? "";
    for (const line of lines) {
      if (line.trim()) {
        onMessage(JSON.parse(line) as T);
      }
    }
  }
  if (pending.trim()) {
    onMessage(JSON.parse(pending) as T);
  }
}

// POST and download the answer as a file.
export async function downloadPost(path: string, body: unknown, filename: string): Promise<void> {
  const response = await call(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  // Bytes, not text(): text() would drop a leading BOM.
  const blob = new Blob([await response.arrayBuffer()], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
