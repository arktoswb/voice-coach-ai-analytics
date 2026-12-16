"use client";

import { Plus } from "lucide-react";
import { useCallback, useState } from "react";

import type { Dashboard, EntitySchema, SeriesGraph, TimeseriesView as View } from "@/lib/api";
import { useBackend } from "@/lib/useBackend";
import { useFeed } from "@/lib/useFeed";
import { useSeriesStream } from "@/lib/useSeriesStream";
import { useViewQuery } from "@/lib/useViewQuery";
import { readTimeseries, same, writeTimeseries, type TimeseriesState } from "@/lib/viewState";

import { Frame } from "../Frame";
import { Chips, FilterHelp, Section } from "../Panel";
import { ResetButton } from "../ResetButton";
import { GraphCard } from "./GraphCard";
import { GraphEditor, newLine } from "./GraphEditor";

const DAY_CHOICES = [7, 30, 90, 182, 364];

export function TimeseriesView({ dashboard, view }: { dashboard: Dashboard; view: View }) {
  const read = useCallback((query: URLSearchParams) => readTimeseries(view, query), [view]);
  const write = useCallback((state: TimeseriesState) => writeTimeseries(view, state), [view]);
  const { state, setState, reset, customized } = useViewQuery(read, write);
  const { dataVersion } = useFeed();
  const { data: schema } = useBackend<EntitySchema>(`/analytics/${view.entity}/schema`, dataVersion);
  const series = useSeriesStream(
    `/dashboards/${dashboard.id}/views/${view.id}`,
    state.filters,
    state.days,
    state.graphs,
    dataVersion,
  );
  // The graph being edited: an existing one, or a new one at the end.
  const [editing, setEditing] = useState<SeriesGraph | null>(null);

  const setGraphs = (graphs: SeriesGraph[]) => setState({ ...state, graphs });
  const replace = (graph: SeriesGraph) =>
    setGraphs(
      state.graphs.some((g) => g.id === graph.id)
        ? state.graphs.map((g) => (g.id === graph.id ? graph : g))
        : [...state.graphs, graph],
    );
  const addGraph = () =>
    setEditing({
      id: `graph-${Date.now().toString(36)}`,
      title: "New graph",
      description: "",
      granularity: view.graphs[0]?.granularity ?? "day",
      lines: [newLine("Line 1")],
    });

  const panel = (
    <>
      <Section title="Time" defaultOpen>
        <div className="flex flex-wrap gap-1">
          {DAY_CHOICES.map((days) => (
            <DayButton key={days} active={state.days === days} onClick={() => setState({ ...state, days })}>
              {days} days
            </DayButton>
          ))}
          <DayButton active={state.days === null} onClick={() => setState({ ...state, days: null })}>
            all
          </DayButton>
        </div>
        <label className="flex items-center gap-2">
          Days back
          <input
            type="number"
            min={1}
            defaultValue={state.days ?? ""}
            key={state.days ?? "all"}
            onKeyDown={(e) => {
              const value = Number(e.currentTarget.value);
              if (e.key === "Enter" && value >= 1) {
                setState({ ...state, days: Math.round(value) });
              }
            }}
            className="w-20 rounded border border-gray-600 bg-gray-800 p-1 text-white"
          />
        </label>
      </Section>
      <Section title="Filters" defaultOpen={state.filters.length > 0}>
        <Chips
          title="filters"
          items={state.filters}
          locked={view.filters}
          onChange={(filters) => setState({ ...state, filters })}
          placeholder="e.g. agent:in:create"
          color="blue"
          suggestions={schema?.fields.metadata.map((f) => ({ value: f.field })) ?? []}
          help={<FilterHelp />}
        />
      </Section>
    </>
  );

  return (
    <Frame
      heading={dashboard.title}
      title={view.title}
      description={view.description}
      actions={customized && <ResetButton onReset={reset} />}
      panel={panel}
    >
      <div className="grid grid-cols-1 gap-4 p-4 xl:grid-cols-2">
        {state.graphs.map((graph) => {
          const configured = view.graphs.find((g) => g.id === graph.id);
          return (
            <GraphCard
              key={graph.id}
              graph={graph}
              data={series[graph.id]}
              changed={configured !== undefined && !same(configured, graph)}
              units={schema?.units ?? {}}
              onEdit={() => setEditing(graph)}
              onRemove={() => setGraphs(state.graphs.filter((g) => g.id !== graph.id))}
              onReset={() => configured && replace(configured)}
            />
          );
        })}
        <button
          onClick={addGraph}
          className="flex min-h-80 items-center justify-center rounded-lg border-2 border-dashed border-gray-300 bg-gray-50 text-gray-500 transition-colors hover:bg-gray-100"
        >
          <span className="text-center">
            <Plus size={48} className="mx-auto mb-2 text-gray-400" />
            Add graph
          </span>
        </button>
      </div>
      {editing && (
        <GraphEditor
          graph={editing}
          schema={schema}
          onClose={() => setEditing(null)}
          onSave={(graph) => {
            replace(graph);
            setEditing(null);
          }}
        />
      )}
    </Frame>
  );
}

function DayButton({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={`rounded-full px-2 py-1 ${active ? "bg-blue-600 text-white" : "bg-blue-950 hover:bg-blue-800"}`}
    >
      {children}
    </button>
  );
}
