// A viewer's choices in a view live in the URL's query, so a refresh, the
// back button and a pasted link show the same view. A parameter left out
// takes the view's default from GET /dashboards, so a view as configured has
// a bare URL, and resetting a view is dropping its query.
//
// - filter: the viewer's filters, added to the view's own, which always apply.
// - days: how many days back a timeseries view starts, or "all".
// - graphs: a timeseries view's graphs, when the viewer changed them: JSON of
//   a list whose items are the id of a graph as configured, or a whole graph.
// - slice, group, column: a table's slices, a logs view's groups, and the
//   columns of either. One empty value stands for an empty list, to tell it
//   from the default.
// - sort, order: the column a table is sorted by, and asc or desc.
//
// The last query of each view is also kept in this browser, so the menu
// opens a view as the viewer left it. Reset drops it too.

import type {
  Aggregate,
  Granularity,
  LineParameter,
  LogsView,
  SeriesGraph,
  SeriesLine,
  SortOrder,
  TableView,
  TimeseriesView,
} from "./api";

export type TimeseriesState = {
  filters: string[];
  days: number | null;
  graphs: SeriesGraph[];
};

export type TableState = {
  filters: string[];
  slices: string[];
  columns: string[];
  sortBy: string | null;
  sortOrder: SortOrder;
};

export type LogsState = {
  filters: string[];
  groups: string[];
  columns: string[];
};

function list(query: URLSearchParams, key: string, fallback: string[]): string[] {
  if (!query.has(key)) {
    return fallback;
  }
  return query.getAll(key).filter((value) => value !== "");
}

function setList(query: URLSearchParams, key: string, values: string[], fallback: string[]) {
  query.delete(key);
  if (same(values, fallback)) {
    return;
  }
  if (values.length === 0) {
    query.append(key, "");
  }
  for (const value of values) {
    query.append(key, value);
  }
}

export function same(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

// Timeseries

export function readTimeseries(view: TimeseriesView, query: URLSearchParams): TimeseriesState {
  const days = query.get("days");
  return {
    filters: list(query, "filter", []),
    days: days === null ? view.days : days === "all" ? null : Math.max(1, Number(days) || 1),
    graphs: readGraphs(view, query.get("graphs")),
  };
}

function readGraphs(view: TimeseriesView, raw: string | null): SeriesGraph[] {
  if (raw === null) {
    return view.graphs;
  }
  let items: unknown;
  try {
    items = JSON.parse(raw);
  } catch {
    return view.graphs;
  }
  if (!Array.isArray(items)) {
    return view.graphs;
  }
  const graphs: SeriesGraph[] = [];
  for (const item of items) {
    const graph = typeof item === "string" ? view.graphs.find((g) => g.id === item) : asGraph(item);
    // A graph's id names it in the stream and on the page: the first wins.
    if (graph && !graphs.some((g) => g.id === graph.id)) {
      graphs.push(graph);
    }
  }
  return graphs;
}

// A link edited by hand may hold anything. What is not shaped as a graph is
// left out, so graphRules.ts and the page can read every field; whether the
// values keep the backend's rules is graphRules.ts's job, which shows the
// problems on the graph's card.

type Json = Record<string, unknown>;

function isObject(value: unknown): value is Json {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStrings(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

function isText(value: unknown): value is string | null | undefined {
  return value === undefined || value === null || typeof value === "string";
}

function isNumber(value: unknown): value is number | null | undefined {
  return value === undefined || value === null || typeof value === "number";
}

function asParameter(value: unknown): LineParameter | null {
  if (!isObject(value) || typeof value.id !== "string" || typeof value.metric !== "string") {
    return null;
  }
  return { id: value.id, metric: value.metric, value: typeof value.value === "number" ? value.value : NaN };
}

function asLine(value: unknown): SeriesLine | null {
  if (
    !isObject(value) ||
    typeof value.label !== "string" ||
    typeof value.aggregate !== "string" ||
    !isText(value.field) ||
    !isText(value.slice_field) ||
    !isNumber(value.percentile) ||
    !isNumber(value.min_denominator) ||
    !isStrings(value.filters ?? []) ||
    !isStrings(value.match ?? []) ||
    !Array.isArray(value.parameters ?? [])
  ) {
    return null;
  }
  const parameters = ((value.parameters as unknown[] | undefined) ?? []).map(asParameter);
  if (parameters.some((p) => p === null)) {
    return null;
  }
  return {
    label: value.label,
    aggregate: value.aggregate as Aggregate,
    field: value.field ?? null,
    filters: (value.filters as string[] | undefined) ?? [],
    slice_field: value.slice_field ?? null,
    min_denominator: value.min_denominator ?? null,
    percentile: value.percentile ?? null,
    match: (value.match as string[] | undefined) ?? [],
    parameters: parameters as LineParameter[],
  };
}

function asGraph(value: unknown): SeriesGraph | null {
  if (
    !isObject(value) ||
    typeof value.id !== "string" ||
    typeof value.title !== "string" ||
    !isText(value.description) ||
    typeof value.granularity !== "string" ||
    !Array.isArray(value.lines)
  ) {
    return null;
  }
  const lines = value.lines.map(asLine);
  if (lines.some((line) => line === null)) {
    return null;
  }
  return {
    id: value.id,
    title: value.title,
    description: value.description ?? "",
    granularity: value.granularity as Granularity,
    lines: lines as SeriesLine[],
  };
}

export function writeTimeseries(view: TimeseriesView, state: TimeseriesState): URLSearchParams {
  const query = new URLSearchParams();
  setList(query, "filter", state.filters, []);
  if (state.days !== view.days) {
    query.set("days", state.days === null ? "all" : String(state.days));
  }
  if (!same(state.graphs, view.graphs)) {
    const items = state.graphs.map((graph) => {
      const configured = view.graphs.find((g) => g.id === graph.id);
      return configured && same(configured, graph) ? graph.id : graph;
    });
    query.set("graphs", JSON.stringify(items));
  }
  return query;
}

// Table

export function readTable(view: TableView, query: URLSearchParams): TableState {
  const order = query.get("order");
  return {
    filters: list(query, "filter", []),
    slices: list(query, "slice", view.slices),
    columns: list(query, "column", view.columns),
    sortBy: query.has("sort") ? query.get("sort") || null : view.sort_by,
    sortOrder: order === "asc" || order === "desc" ? order : view.sort_order,
  };
}

export function writeTable(view: TableView, state: TableState): URLSearchParams {
  const query = new URLSearchParams();
  setList(query, "filter", state.filters, []);
  setList(query, "slice", state.slices, view.slices);
  setList(query, "column", state.columns, view.columns);
  if (state.sortBy !== view.sort_by) {
    query.set("sort", state.sortBy ?? "");
  }
  if (state.sortOrder !== view.sort_order) {
    query.set("order", state.sortOrder);
  }
  return query;
}

// Logs

export function readLogs(view: LogsView, query: URLSearchParams): LogsState {
  return {
    filters: list(query, "filter", []),
    groups: list(query, "group", view.groups),
    columns: list(query, "column", view.columns),
  };
}

export function writeLogs(view: LogsView, state: LogsState): URLSearchParams {
  const query = new URLSearchParams();
  setList(query, "filter", state.filters, []);
  setList(query, "group", state.groups, view.groups);
  setList(query, "column", state.columns, view.columns);
  return query;
}

// The last query of each view, in this browser.

const STORAGE_PREFIX = "view-query:";

export function rememberQuery(path: string, query: string) {
  try {
    if (query) {
      localStorage.setItem(STORAGE_PREFIX + path, query);
    } else {
      localStorage.removeItem(STORAGE_PREFIX + path);
    }
  } catch {
    // Storage may be off; the URL still holds the state.
  }
}

export function rememberedQuery(path: string): string {
  try {
    return localStorage.getItem(STORAGE_PREFIX + path) ?? "";
  } catch {
    return "";
  }
}
