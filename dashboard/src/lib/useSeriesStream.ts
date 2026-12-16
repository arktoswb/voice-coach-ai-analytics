"use client";

import { useEffect, useRef, useState } from "react";

import { ApiError, postStream, type DrawnLine, type SeriesGraph, type SeriesMessage } from "./api";
import { graphProblems } from "./graphRules";

export type GraphLine = DrawnLine & {
  // Unique in the graph: the line's label and its slice.
  key: string;
};

export type GraphData = {
  // waiting: asked, no line yet. loading: some lines drawn. done: all.
  status: "waiting" | "loading" | "done";
  buckets: string[];
  // The last bucket is not over yet, such as today or this week.
  partial: boolean;
  lines: GraphLine[];
  errors: { line: string; detail: string }[];
};

const WAITING: GraphData = { status: "waiting", buckets: [], partial: false, lines: [], errors: [] };

function lineKey(label: string, line: DrawnLine): string {
  return JSON.stringify([label, line.slice_kind, line.slice]);
}

// The lines of a timeseries view's graphs, streamed from the backend as each
// is computed, so each graph fills in line by line.
//
// Only the graphs that need it are asked for: all of them when the filters,
// the days or the data change, and otherwise only those a viewer changed or
// added. A changed graph drops its lines and waits for the new ones. When
// only the data changed, a graph keeps its lines until its new ones are all
// in, so a refresh does not blank the view. A newer request for a graph wins
// over an older one still streaming.
export function useSeriesStream(
  path: string,
  filters: string[],
  days: number | null,
  graphs: SeriesGraph[],
  dataVersion: string | null,
): Record<string, GraphData> {
  const [data, setData] = useState<Record<string, GraphData>>({});
  // What each graph was last asked for, and by which request.
  const asked = useRef<Record<string, { key: string; request: number }>>({});
  const context = useRef<string | null>(null);
  const version = useRef<string | null>(null);
  const requests = useRef(0);
  const controllers = useRef(new Map<number, AbortController>());

  const contextKey = JSON.stringify([path, filters, days]);
  const graphsKey = JSON.stringify(graphs);

  useEffect(() => {
    if (dataVersion === null) {
      return;
    }
    const contextChanged = context.current !== contextKey;
    const dataChanged = !contextChanged && version.current !== dataVersion;
    context.current = contextKey;
    version.current = dataVersion;

    const ids = new Set(graphs.map((g) => g.id));
    for (const id of Object.keys(asked.current)) {
      if (!ids.has(id)) {
        delete asked.current[id];
      }
    }
    const wanted = graphs.filter(
      (g) => contextChanged || dataChanged || asked.current[g.id]?.key !== JSON.stringify(g),
    );
    // A graph that breaks the backend's rules would fail the whole request:
    // it shows its problems, and the others are asked for.
    const broken = new Map(
      wanted.map((g) => [g.id, graphProblems(g)] as const).filter(([, problems]) => problems.length > 0),
    );
    const due = wanted.filter((g) => !broken.has(g.id));
    for (const [id] of broken) {
      delete asked.current[id];
    }
    setData((previous) => {
      const next: Record<string, GraphData> = {};
      for (const graph of graphs) {
        const kept = previous[graph.id];
        const soft = dataChanged && kept !== undefined;
        const problems = broken.get(graph.id);
        if (problems) {
          next[graph.id] = { ...WAITING, status: "done", errors: problems.map((detail) => ({ line: "", detail })) };
          continue;
        }
        next[graph.id] = due.includes(graph) && !soft ? WAITING : (kept ?? WAITING);
      }
      return next;
    });
    if (due.length === 0) {
      return;
    }

    const request = ++requests.current;
    if (due.length + broken.size === graphs.length) {
      for (const controller of controllers.current.values()) {
        controller.abort();
      }
      controllers.current.clear();
    }
    const controller = new AbortController();
    controllers.current.set(request, controller);
    for (const graph of due) {
      asked.current[graph.id] = { key: JSON.stringify(graph), request };
    }
    const current = (id: string) => asked.current[id]?.request === request;
    // A soft reload collects a graph's new lines, and shows them once all
    // are in.
    const pending: Record<string, GraphData> = {};

    const apply = (id: string, update: (graph: GraphData) => GraphData) => {
      if (!current(id)) {
        return;
      }
      if (dataChanged) {
        pending[id] = update(pending[id] ?? WAITING);
        return;
      }
      setData((previous) => ({ ...previous, [id]: update(previous[id] ?? WAITING) }));
    };

    const onMessage = (message: SeriesMessage) => {
      if (message.kind === "line") {
        apply(message.graph, (graph) => ({
          ...graph,
          status: "loading",
          buckets: message.buckets,
          partial: message.partial,
          lines: [
            ...graph.lines,
            ...message.lines.map((line) => ({ ...line, key: lineKey(message.line, line) })),
          ],
        }));
      } else if (message.kind === "error") {
        apply(message.graph, (graph) => ({
          ...graph,
          status: "loading",
          errors: [...graph.errors, { line: message.line, detail: message.detail }],
        }));
      } else if (message.kind === "graph") {
        apply(message.graph, (graph) => ({ ...graph, status: "done" }));
        const done = pending[message.graph];
        if (dataChanged && done && current(message.graph)) {
          setData((previous) => ({ ...previous, [message.graph]: done }));
        }
      }
    };

    // Ask for graphs together. When the backend rejects the request (422),
    // a graph broke a rule graphRules.ts missed: ask for each on its own,
    // so only that graph shows the error and the others still load.
    const ask = async (graphs: SeriesGraph[]): Promise<void> => {
      try {
        await postStream<SeriesMessage>(
          `${path}/series`,
          { filters, days, graphs },
          onMessage,
          controller.signal,
        );
      } catch (error: unknown) {
        if (controller.signal.aborted) {
          return;
        }
        if (error instanceof ApiError && error.status === 422 && graphs.length > 1) {
          for (const graph of graphs) {
            await ask([graph]);
          }
          return;
        }
        const detail = error instanceof Error ? error.message : String(error);
        setData((previous) => {
          const next = { ...previous };
          for (const graph of graphs) {
            if (current(graph.id)) {
              next[graph.id] = { ...WAITING, status: "done", errors: [{ line: "", detail }] };
            }
          }
          return next;
        });
      }
    };
    void ask(due).finally(() => controllers.current.delete(request));
    // graphsKey stands for graphs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contextKey, graphsKey, dataVersion]);

  useEffect(() => {
    const all = controllers.current;
    return () => {
      for (const controller of all.values()) {
        controller.abort();
      }
      all.clear();
      // Mounted again, as React's strict mode does in dev: ask again.
      asked.current = {};
      context.current = null;
    };
  }, []);

  return data;
}
