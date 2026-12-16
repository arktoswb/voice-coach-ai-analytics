"use client";

import { ChevronDown, ChevronUp, Download, Loader2, X } from "lucide-react";
import { useCallback, useMemo } from "react";

import {
  downloadPost,
  type Cell,
  type Dashboard,
  type EntitySchema,
  type TableResponse,
  type TableView as View,
} from "@/lib/api";
import { formatTime, formatValue } from "@/lib/format";
import { useBackend } from "@/lib/useBackend";
import { useFeed } from "@/lib/useFeed";
import { usePost } from "@/lib/usePost";
import { useViewQuery } from "@/lib/useViewQuery";
import { readTable, writeTable, type TableState } from "@/lib/viewState";

import { Frame } from "../Frame";
import { Chips, FilterHelp, Section, SliceHelp, TimeFilters } from "../Panel";
import { ResetButton } from "../ResetButton";

const SIZE_COLUMNS = ["size/count", "size/distinct"];

export function TableView({ dashboard, view }: { dashboard: Dashboard; view: View }) {
  const read = useCallback((query: URLSearchParams) => readTable(view, query), [view]);
  const write = useCallback((state: TableState) => writeTable(view, state), [view]);
  const { state, setState, reset, customized } = useViewQuery(read, write);
  const { dataVersion } = useFeed();
  const { data: schema } = useBackend<EntitySchema>(`/analytics/${view.entity}/schema`);
  const body = useMemo(
    () => ({
      filters: [...view.filters, ...state.filters],
      slices: state.slices,
      columns: state.columns,
      sort_by: state.sortBy,
      sort_order: state.sortOrder,
      absent_metrics: view.absent_metrics,
    }),
    [view, state],
  );
  const { data, error, loading } = usePost<TableResponse>(`/analytics/${view.entity}/table`, body, dataVersion);

  const sort = (field: string, order: "asc" | "desc") => setState({ ...state, sortBy: field, sortOrder: order });
  const allFields = [
    ...SIZE_COLUMNS.filter((c) => c !== "size/distinct" || schema?.distinct_field),
    ...(schema?.fields.metadata.map((f) => f.field) ?? []),
    ...(schema?.fields.metrics ?? []),
  ];

  const panel = (
    <>
      <Section title="Filters" defaultOpen>
        <Chips
          title="filters"
          items={state.filters}
          locked={view.filters}
          onChange={(filters) => setState({ ...state, filters })}
          placeholder="e.g. theme:in:ocean"
          color="blue"
          help={<FilterHelp />}
        />
        {schema && (
          <TimeFilters timeField={schema.time_field} filters={state.filters} onChange={(filters) => setState({ ...state, filters })} />
        )}
      </Section>
      <Section title="Slices" defaultOpen>
        <Chips
          title="slices"
          items={state.slices}
          onChange={(slices) => setState({ ...state, slices })}
          placeholder="e.g. agent"
          color="green"
          suggestions={(data?.slice_options ?? []).map((o) => ({
            value: o.field,
            hint: o.kind === "number" ? `numbers from ${o.min} to ${o.max}` : `${o.values} values`,
          }))}
          help={<SliceHelp what="row" />}
        />
      </Section>
      <Section title="Columns">
        <Chips
          title="columns"
          items={state.columns}
          onChange={(columns) => setState({ ...state, columns })}
          placeholder="a field"
          color="green"
          ordered
          suggestions={allFields.map((f) => ({ value: f }))}
        />
        <p className="text-gray-300">No columns: every field.</p>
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
      <div className="p-2">
        {error && <p className="py-2 text-center text-xs text-red-600">{error}</p>}
        {!data && loading && <Loading />}
        {data && (
          <>
            <div className="mb-2 flex items-center justify-between text-xs text-gray-600">
              <span className="flex items-center gap-2">
                {data.rows.length} rows of {data.total_entries} entries
                {loading && <Loader2 size={12} className="animate-spin" />}
              </span>
              <button
                onClick={() => void downloadPost(`/analytics/${view.entity}/table/csv`, body, `${view.id}.csv`)}
                className="inline-flex items-center gap-1 rounded bg-green-50 px-2.5 py-1.5 text-gray-700 hover:bg-green-200"
              >
                <Download size={12} />
                Download CSV
              </button>
            </div>
            <div className={`custom-scrollbar overflow-auto rounded bg-white shadow transition-opacity ${loading ? "opacity-60" : ""}`}>
              <table className="min-w-full text-xs">
                <thead>
                  <tr className="bg-gray-200">
                    {data.slices.length > 0 && (
                      <th className="border-r border-b border-gray-300 p-2 text-left font-medium text-green-700">
                        {data.slices.join(", ")}
                      </th>
                    )}
                    {data.columns.map((column) => (
                      <th key={column.field} className="group relative border-b border-gray-300 p-2 text-left align-bottom">
                        <div className="mb-1 flex justify-end gap-0.5 opacity-0 transition-opacity group-hover:opacity-100">
                          <HeaderButton title="Sort descending" onClick={() => sort(column.field, "desc")}>
                            <ChevronDown size={12} />
                          </HeaderButton>
                          <HeaderButton title="Sort ascending" onClick={() => sort(column.field, "asc")}>
                            <ChevronUp size={12} />
                          </HeaderButton>
                          <HeaderButton
                            title="Remove column"
                            onClick={() =>
                              setState({
                                ...state,
                                columns: (state.columns.length ? state.columns : data.columns.map((c) => c.field)).filter(
                                  (c) => c !== column.field,
                                ),
                              })
                            }
                          >
                            <X size={12} className="text-red-500" />
                          </HeaderButton>
                        </div>
                        <button
                          className={`flex items-center gap-1 font-medium break-all whitespace-pre-wrap ${filtered(column.field, state.filters) ? "text-blue-700" : ""}`}
                          onClick={() =>
                            sort(column.field, data.sort_by === column.field && data.sort_order === "desc" ? "asc" : "desc")
                          }
                        >
                          {column.field.replaceAll("/", "/\n")}
                          {data.sort_by === column.field &&
                            (data.sort_order === "desc" ? <ChevronDown size={12} /> : <ChevronUp size={12} />)}
                        </button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row, index) => (
                    <tr key={index} className="border-b border-gray-200 hover:bg-gray-50">
                      {data.slices.length > 0 && (
                        <td className="border-r border-gray-200 bg-gray-100 p-2 text-green-700">
                          {Object.entries(row.key).map(([name, value]) => (
                            <div key={name} title={name}>
                              {value === null ? <i className="text-gray-400">none</i> : formatValue(value)}
                            </div>
                          ))}
                        </td>
                      )}
                      {data.columns.map((column) => (
                        <td key={column.field} className="p-2 text-center tabular-nums">
                          <CellValue cell={row.cells[column.field]} timestamp={column.unit === "timestamp"} />
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
              {data.rows.length === 0 && <p className="p-4 text-center text-gray-500">No entries match.</p>}
            </div>
          </>
        )}
      </div>
    </Frame>
  );
}

function filtered(field: string, filters: string[]): boolean {
  return filters.some((f) => f === field || f.startsWith(`${field}:`));
}

function HeaderButton({ title, onClick, children }: { title: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button title={title} aria-label={title} onClick={onClick} className="rounded p-0.5 hover:bg-gray-300">
      {children}
    </button>
  );
}

export function Loading() {
  return (
    <div className="flex items-center justify-center py-8 text-gray-600">
      <Loader2 size={18} className="mr-2 animate-spin" />
      Loading
    </div>
  );
}

// A cell of a summary: the value, the same in all entries or a metric's
// mean, with the range below when the entries differ.
function CellValue({ cell, timestamp }: { cell: Cell | null | undefined; timestamp: boolean }) {
  if (!cell) {
    return null;
  }
  const show = (value: unknown) => (timestamp && typeof value === "string" ? formatTime(value) : formatValue(value));
  const ranged = cell.min !== undefined && cell.max !== undefined && cell.min !== cell.max;
  const title = cell.sum !== undefined ? `mean ${show(cell.value)}, sum ${show(cell.sum)}, n ${cell.n ?? ""}` : undefined;
  return (
    <div title={title}>
      {cell.value !== undefined && <div className="font-medium">{show(cell.value)}</div>}
      {ranged && (
        <div className="text-[10px] whitespace-nowrap text-gray-600">
          [{show(cell.min)}, {show(cell.max)}]
        </div>
      )}
    </div>
  );
}
