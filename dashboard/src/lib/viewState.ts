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
  LogsView,
  SeriesGraph,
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
  try {
    const items = JSON.parse(raw) as (string | SeriesGraph)[];
    return items
      .map((item) => (typeof item === "string" ? view.graphs.find((g) => g.id === item) : item))
      .filter((graph): graph is SeriesGraph => graph !== undefined);
  } catch {
    return view.graphs;
  }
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
