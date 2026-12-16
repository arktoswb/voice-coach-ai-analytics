"use client";

import { ChevronDown, ChevronUp, Download, Loader2, X } from "lucide-react";
import { useCallback, useMemo, useState } from "react";

import {
  downloadPost,
  type Cell,
  type Dashboard,
  type EntitySchema,
  type TableResponse,
  type TableView as View,
} from "@/lib/api";
import { formatMilliseconds, formatTime, formatValue } from "@/lib/format";
import { useBackend } from "@/lib/useBackend";
import { useFeed } from "@/lib/useFeed";
import { usePost } from "@/lib/usePost";
import { useViewQuery } from "@/lib/useViewQuery";
import { readTable, writeTable, type TableState } from "@/lib/viewState";

import { Frame } from "../Frame";
import { JsonPopup } from "../logs/JsonPopup";
import { Chips, FilterHelp, Section, SliceHelp, TimeFilters } from "../Panel";
import { ResetButton } from "../ResetButton";
import { ColumnTree, type TreeField } from "./ColumnTree";

// Every summary has these: its number of entries, and of distinct values of
// the entity's distinct field, such as users.
const SIZE_COLUMNS = ["size/count", "size/distinct"];

type Details = { title: string; value: unknown };

// The parts of a field a table may show as columns, as the backend names
// them after the field: SUBMETRICS in app/services/metrics/aggregate.py.
type Part = { name: string; description: string };
const METRIC_PARTS: Part[] = [
  { name: "mean", description: "The mean in the row." },
  { name: "min", description: "The least in the row." },
  { name: "max", description: "The greatest in the row." },
  { name: "sum", description: "The sum in the row." },
  { name: "n", description: "How many of the row's entries have a value." },
  { name: "median", description: "The median in the row: half the values are below it." },
  { name: "p95", description: "The 95th percentile in the row: 95% of the values are below it." },
];
// A "since" condition on a time, as the time filters write it:
// created_at:range:(2026-12-09T15:40): has the time 2026-12-09T15:40.
const SINCE = /^(.+):range:\(([^)]+)\):$/;

function since(condition: string, timeField: string): Date | null {
  const found = SINCE.exec(condition);
  if (!found || found[1] !== timeField) {
    return null;
  }
  // The time filters write UTC without a zone: read it as UTC.
  const text = /([zZ]|[+-]\d\d:\d\d)$/.test(found[2]) ? found[2] : `${found[2]}Z`;
  const time = new Date(text);
  return Number.isNaN(time.getTime()) ? null : time;
}

// Another time slice of the same length, before those the table has: the
// one "since" time filter becomes a slice, and the filter moves back by the
// span between it and the earliest time slice, or now. Rows then split the
// entries by period, such as this week and the week before. null when the
// filters do not have exactly one "since" filter on the time field.
function addTimeSlice(filters: string[], slices: string[], timeField: string): { filters: string[]; slices: string[] } | null {
  const found = filters.filter((f) => since(f, timeField) !== null);
  if (found.length !== 1) {
    return null;
  }
  const filter = found[0];
  const start = since(filter, timeField)!.getTime();
  const earliest = Math.min(Date.now(), ...slices.map((s) => since(s, timeField)?.getTime() ?? Infinity));
  const before = new Date(start - (earliest - start)).toISOString().slice(0, 16);
  return {
    filters: [...filters.filter((f) => f !== filter), `${timeField}:range:(${before}):`],
    slices: [...slices, filter],
  };
}

const TIME_PARTS: Part[] = [
  { name: "min", description: "The earliest in the row." },
  { name: "max", description: "The latest in the row." },
  { name: "n", description: "How many of the row's entries have one." },
];

// A table: rows of the entries sliced, each with what its entries have in
// common on the left, and a cell per column. Columns are picked in the
// column selection tree above it; a column header or a cell opens its
// details.
export function TableView({ dashboard, view }: { dashboard: Dashboard; view: View }) {
  const read = useCallback((query: URLSearchParams) => readTable(view, query), [view]);
  const write = useCallback((state: TableState) => writeTable(view, state), [view]);
  const { state, setState, reset, customized } = useViewQuery(read, write);
  const { dataVersion } = useFeed();
  const { data: schema } = useBackend<EntitySchema>(`/analytics/${view.entity}/schema`, dataVersion);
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
  const [treeOpen, setTreeOpen] = useState(true);
  const [details, setDetails] = useState<Details | null>(null);

  const sort = (field: string, order: "asc" | "desc") => setState({ ...state, sortBy: field, sortOrder: order });
  // No columns asks for every field: the columns the answer shows.
  const shown = state.columns.length ? state.columns : (data?.columns.map((c) => c.field) ?? []);
  // The table API reads no columns as every field: a table keeps at least
  // one, so clearing the last does not bring back all of them.
  const [columnsNote, setColumnsNote] = useState(false);
  const setColumns = (columns: string[]) => {
    setColumnsNote(columns.length === 0);
    if (columns.length > 0) {
      setState({ ...state, columns });
    }
  };
  const timeSlice = schema ? addTimeSlice(state.filters, state.slices, schema.time_field) : null;
  const descriptions = schema?.descriptions ?? {};
  // A field and its description, with its parts as columns: a metric's
  // mean, min, max, sum and n; a time's earliest, latest and n.
  const treeField = (field: string, parts: Part[]): TreeField => ({
    field,
    description: descriptions[field],
    parts: parts.map((part) => ({ field: `${field}/${part.name}`, name: part.name, description: part.description })),
  });
  const groups = [
    {
      name: "metadata",
      fields: (schema?.fields.metadata ?? []).map((f) => treeField(f.field, f.category === "timestamp" ? TIME_PARTS : [])),
    },
    {
      name: "metrics",
      fields: [
        ...SIZE_COLUMNS.filter((c) => c !== "size/distinct" || schema?.distinct_field).map((f) => treeField(f, [])),
        ...(schema?.fields.metrics ?? []).map((f) => treeField(f, METRIC_PARTS)),
      ],
    },
  ];
  // A column's description: its field's, or, for a part, the part's of its
  // field's.
  const describeColumn = (field: string): string | undefined => {
    if (descriptions[field]) {
      return descriptions[field];
    }
    const base = field.slice(0, field.lastIndexOf("/"));
    const name = field.slice(field.lastIndexOf("/") + 1);
    const part = [...METRIC_PARTS, ...TIME_PARTS].find((p) => p.name === name);
    return part ? [descriptions[base], part.description].filter(Boolean).join(" ") : undefined;
  };
  // A column of a field in milliseconds, or of its mean, min, max or sum,
  // shows seconds. Its n counts entries.
  const splitPart = (field: string) => {
    const slash = field.lastIndexOf("/");
    const part = METRIC_PARTS.find((p) => p.name === field.slice(slash + 1));
    return part && slash > 0 ? { base: field.slice(0, slash), part: part.name } : { base: field, part: null };
  };
  const inMilliseconds = (field: string) => {
    const { base, part } = splitPart(field);
    return schema?.units[base] === "ms" && part !== "n";
  };
  // The header of a column: the field, named in seconds when its cells
  // show seconds, such as latency_s for latency_ms. Only the header: the
  // field keeps its name everywhere else, such as in the URL and the CSV.
  const headerOf = (field: string) => {
    if (!inMilliseconds(field)) {
      return field;
    }
    const { base, part } = splitPart(field);
    const named = base.endsWith("_ms") ? `${base.slice(0, -"_ms".length)}_s` : `${base}/s`;
    return part ? `${named}/${part}` : named;
  };
  const describe = (field: string) => {
    const metadata = schema?.fields.metadata.find((f) => f.field === field);
    const column = data?.columns.find((c) => c.field === field);
    return {
      field,
      description: describeColumn(field),
      kind: metadata ? "metadata" : "metric",
      ...(metadata ? { category: metadata.category } : {}),
      unit: column?.unit,
      ...(data?.sort_by === field ? { sorted: data.sort_order } : {}),
    };
  };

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
          placeholder="e.g. theme"
          color="green"
          suggestions={(data?.slice_options ?? []).map((o) => ({
            value: o.field,
            hint: o.kind === "number" ? `numbers from ${o.min} to ${o.max}` : `${o.values} values`,
          }))}
          help={<SliceHelp what="row" />}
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
      <div className="sticky top-0 z-10 bg-white shadow-sm">
        <button
          onClick={() => setTreeOpen(!treeOpen)}
          className="flex w-full items-center justify-between p-2 hover:bg-gray-50"
          aria-expanded={treeOpen}
        >
          <span className="text-sm font-medium">Column selection</span>
          {treeOpen ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
        {treeOpen && schema && (
          <div className="custom-scrollbar max-h-48 overflow-y-auto border-t border-gray-200 p-2">
            <ColumnTree groups={groups} columns={shown} onChange={setColumns} />
            {columnsNote && (
              <p className="mt-1 text-xs text-gray-600" role="status">
                A table keeps at least one column: check another before unchecking the last.
              </p>
            )}
          </div>
        )}
      </div>
      <div className="p-2">
        {error && <p className="py-2 text-center text-xs text-red-600">{error}</p>}
        {!data && loading && <Loading />}
        {data && (
          <>
            {Object.keys(data.common).length > 0 && (
              <div className="mb-2 rounded bg-white px-3 py-2 text-xs text-gray-700 shadow-sm">
                <span className="font-medium">Same in every entry: </span>
                {Object.entries(data.common).map(([name, value], index) => (
                  <span key={name} title={describeColumn(name)}>
                    {index > 0 && ", "}
                    {name}: {formatValue(value)}
                  </span>
                ))}
              </div>
            )}
            <div className="mb-2 flex items-center justify-between text-xs text-gray-600">
              <span className="flex items-center gap-2">
                {data.rows.length} row{data.rows.length === 1 ? "" : "s"} of {data.total_entries} entries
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
              <table className="min-w-full">
                <thead>
                  <tr className="bg-gray-200">
                    <th className="border-r border-b border-gray-300 p-2 text-left align-bottom text-[11px] font-medium text-green-700">
                      {[
                        ...data.slices.filter((name) => !schema || !since(name, schema.time_field)),
                        ...(schema && data.slices.some((name) => since(name, schema.time_field)) ? [`${schema.time_field} period`] : []),
                      ].join(", ")}
                    </th>
                    {data.columns.map((column) => (
                      <th key={column.field} className="group relative border-b border-gray-300 p-2 text-left align-bottom">
                        <div className="mb-1 flex justify-end gap-0.5 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100">
                          <HeaderButton title="Sort descending" onClick={() => sort(column.field, "desc")}>
                            <ChevronDown size={12} />
                          </HeaderButton>
                          <HeaderButton title="Sort ascending" onClick={() => sort(column.field, "asc")}>
                            <ChevronUp size={12} />
                          </HeaderButton>
                          {shown.length > 1 && (
                            <HeaderButton title="Remove column" onClick={() => setColumns(shown.filter((c) => c !== column.field))}>
                              <X size={12} className="text-red-500" />
                            </HeaderButton>
                          )}
                        </div>
                        <button
                          onClick={() => setDetails({ title: column.field, value: describe(column.field) })}
                          title={describeColumn(column.field) ?? "Details"}
                          className={`flex items-end gap-1 rounded px-0.5 text-left text-[11px] leading-tight font-medium whitespace-pre-wrap hover:bg-blue-100 ${filtered(column.field, state.filters) ? "text-blue-700" : ""}`}
                        >
                          {headerOf(column.field).replaceAll("/", "/\n")}
                          {data.sort_by === column.field &&
                            (data.sort_order === "desc" ? <ChevronDown size={12} /> : <ChevronUp size={12} />)}
                        </button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row, index) => {
                    const rowName = { ...row.key, ...row.common };
                    return (
                      <tr key={index} className="border-b border-gray-200 hover:bg-gray-50">
                        <td className="border-r border-gray-200 bg-gray-100 p-2 align-top text-xs">
                          <button
                            onClick={() => setDetails({ title: "Row", value: { slices: row.key, common: row.common } })}
                            className="w-full rounded text-left hover:bg-blue-100"
                            title="Details"
                          >
                            <RowName slices={row.key} common={row.common} filters={state.filters} timeField={schema?.time_field} />
                          </button>
                        </td>
                        {data.columns.map((column) => {
                          const cell = row.cells[column.field];
                          return (
                            <td key={column.field} className="p-0 text-center tabular-nums">
                              {cell ? (
                                <button
                                  onClick={() => setDetails({ title: column.field, value: { row: rowName, column: column.field, ...cell } })}
                                  className="h-full w-full p-2 hover:bg-blue-50"
                                  title="Details"
                                >
                                  <CellValue cell={cell} timestamp={column.unit === "timestamp"} milliseconds={inMilliseconds(column.field)} />
                                </button>
                              ) : null}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {data.rows.length === 0 && <p className="p-4 text-center text-gray-500">No entries match.</p>}
            </div>
            {timeSlice && (
              <div className="mt-2">
                <button
                  onClick={() => setState({ ...state, ...timeSlice })}
                  title="Split the rows by period: the time filter becomes a row slice, and an earlier period of the same length joins the table"
                  className="inline-flex items-center rounded border-b border-gray-300 bg-blue-50 px-2.5 py-1.5 text-xs text-gray-700 transition-colors hover:bg-blue-200"
                >
                  + Add time slice
                </button>
              </div>
            )}
          </>
        )}
      </div>
      {details && <JsonPopup title={details.title} value={details.value} onClose={() => setDetails(null)} />}
    </Frame>
  );
}

function filtered(field: string, filters: string[]): boolean {
  return filters.some((f) => f === field || f.startsWith(`${field}:`));
}

// What a row's entries share: its slices' values in green, then the other
// fields with one value in all of them.
function RowName({
  slices,
  common,
  filters,
  timeField,
}: {
  slices: Record<string, unknown>;
  common: Record<string, unknown>;
  filters: string[];
  timeField: string | undefined;
}) {
  const times = Object.entries(slices).filter(([name, value]) => timeField && typeof value === "boolean" && since(name, timeField));
  const timeNames = new Set(times.map(([name]) => name));
  const sliced = Object.entries(slices).filter(([name]) => !timeNames.has(name));
  const shared = Object.entries(common);
  if (sliced.length === 0 && shared.length === 0 && times.length === 0) {
    return <span className="text-gray-500">all</span>;
  }
  return (
    <div className="space-y-0.5">
      {timeField && times.length > 0 && (
        <div className="text-green-700" title={times.map(([name, value]) => `${name} ${value}`).join("\n")}>
          {timeField}: {period(times, filters, timeField)}
        </div>
      )}
      {sliced.map(([name, value]) => (
        <div key={name} className="text-green-700">
          {name}: {value === null ? <i>none</i> : formatValue(value)}
        </div>
      ))}
      {shared.map(([name, value]) => (
        <div key={name} className={filtered(name, filters) ? "text-blue-700" : "text-gray-700"}>
          {name}: {formatValue(value)}
        </div>
      ))}
    </div>
  );
}

// The period a row of time slices covers: from the latest "since" it is in,
// or the time filter's, to the earliest it is before.
function period(times: [string, unknown][], filters: string[], timeField: string): string {
  const starts = [
    ...times.filter(([, inside]) => inside).map(([name]) => since(name, timeField)!),
    ...filters.map((f) => since(f, timeField)).filter((t): t is Date => t !== null),
  ];
  const ends = times.filter(([, inside]) => !inside).map(([name]) => since(name, timeField)!);
  const start = starts.length ? new Date(Math.max(...starts.map((t) => t.getTime()))) : null;
  const end = ends.length ? new Date(Math.min(...ends.map((t) => t.getTime()))) : null;
  const show = (time: Date) => formatTime(time.toISOString());
  if (start && end) {
    return `${show(start)} to ${show(end)}`;
  }
  return start ? `since ${show(start)}` : end ? `before ${show(end)}` : "all";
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
function CellValue({ cell, timestamp, milliseconds }: { cell: Cell; timestamp: boolean; milliseconds: boolean }) {
  const show = (value: unknown) =>
    timestamp && typeof value === "string"
      ? formatTime(value)
      : milliseconds && typeof value === "number"
        ? formatMilliseconds(value)
        : formatValue(value);
  const ranged = cell.min !== undefined && cell.max !== undefined && cell.min !== cell.max;
  return (
    <div className="flex flex-col items-center">
      {cell.value !== undefined && <div className="text-xs font-medium">{show(cell.value)}</div>}
      {ranged && (
        <div className="text-[10px] whitespace-nowrap text-gray-600">
          [{show(cell.min)}, {show(cell.max)}]
        </div>
      )}
    </div>
  );
}
