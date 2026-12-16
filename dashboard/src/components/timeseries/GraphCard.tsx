"use client";

import { Info, Loader2, RotateCcw, Settings, Table2, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";
import type { NameType, ValueType } from "recharts/types/component/DefaultTooltipContent";

import { NUMBER_AGGREGATES, RATIO_AGGREGATES, type Aggregate, type SeriesGraph } from "@/lib/api";
import { ColorSlots } from "@/lib/colors";
import { formatDay, formatNumber, formatPercent } from "@/lib/format";
import type { GraphData, GraphLine } from "@/lib/useSeriesStream";

const MILLISECONDS_PER_SECOND = 1000;

const WHOLE_AGGREGATES: Aggregate[] = ["count", "distinct", "returning"];

const INK = { secondary: "#666666", grid: "#e7e7e7", axis: "#c2c2c2" };

type Series = { id: string; name: string; color: string; line: GraphLine };

function seriesName(graph: SeriesGraph, line: GraphLine): string {
  if (line.slice === null) {
    return line.label;
  }
  return graph.lines.length === 1 ? line.slice : `${line.label}: ${line.slice}`;
}

// One graph of a timeseries view: its lines drawn as they come, a legend,
// a crosshair tooltip with every series, and a table view. Its settings,
// parameters and ratio thresholds included, are changed in the graph
// editor.
export function GraphCard({
  graph,
  data,
  changed,
  units,
  onEdit,
  onRemove,
  onReset,
}: {
  graph: SeriesGraph;
  data: GraphData | undefined;
  // The viewer changed this configured graph: it can be reset.
  changed: boolean;
  // By number field: its unit, from the entity's schema.
  units: Record<string, string>;
  onEdit: () => void;
  onRemove: () => void;
  onReset: () => void;
}) {
  const [showTable, setShowTable] = useState(false);
  // Kept across reloads, so a series keeps its color.
  const slots = useRef(new ColorSlots());
  const status = data?.status ?? "waiting";
  const ratio = graph.lines.every((line) => RATIO_AGGREGATES.includes(line.aggregate));
  // Every line a value of a field in milliseconds, such as a latency: drawn
  // in seconds, so the axis picks round seconds for its ticks.
  const seconds = graph.lines.every(
    (line) => NUMBER_AGGREGATES.includes(line.aggregate) && line.field !== null && units[line.field] === "ms",
  );
  const scale = seconds ? MILLISECONDS_PER_SECOND : 1;
  const format = ratio ? formatPercent : seconds ? (value: number) => `${formatNumber(value)} s` : formatNumber;
  // Counts of entries or values: whole numbers on the axis.
  const whole = graph.lines.every((line) => WHOLE_AGGREGATES.includes(line.aggregate));

  const series: Series[] = useMemo(
    () =>
      (data?.lines ?? []).map((line, index) => ({
        id: `s${index}`,
        name: seriesName(graph, line),
        color: slots.current.color(line.key, line.slice_kind === "other" || line.slice_kind === "missing"),
        line,
      })),
    [data?.lines, graph],
  );
  const rows = useMemo(
    () =>
      (data?.buckets ?? []).map((bucket, index) => {
        const row: Record<string, string | number | null> = { bucket };
        for (const s of series) {
          const value = s.line.values[index] ?? null;
          row[s.id] = value === null ? null : value / scale;
        }
        return row;
      }),
    [data?.buckets, series, scale],
  );
  // The last bucket, when not over yet, counts only part of its day or week:
  // drawn, it would read as a drop. The chart leaves it out; the table shows
  // it, as so far.
  const partial = (data?.partial ?? false) && rows.length > 0;
  const chartRows = partial ? rows.slice(0, -1) : rows;
  const lastBucket = partial ? String(rows[rows.length - 1].bucket) : null;
  // By series, the index of its only drawn value, or null: worked out once
  // here, not for each point.
  const lone = useMemo(
    () =>
      new Map(
        series.map((s) => {
          const drawn = partial ? s.line.values.length - 1 : s.line.values.length;
          const found = s.line.values.slice(0, drawn).flatMap((value, index) => ((value ?? null) === null ? [] : [index]));
          return [s.id, found.length === 1 ? found[0] : null];
        }),
      ),
    [series, partial],
  );
  const drawn = new Set(data?.lines.map((line) => line.label));
  const failed = new Set(data?.errors.map((error) => error.line));
  const done = drawn.size + [...failed].filter((label) => !drawn.has(label)).length;
  const withYear = (data?.buckets.length ?? 0) > 0 && graph.granularity === "week";

  return (
    <div className="flex flex-col rounded-lg border border-gray-300 bg-white p-4">
      <div className="mb-2 flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="flex items-center gap-1.5 font-semibold">
            {graph.title}
            {graph.description && (
              <span title={graph.description} className="text-gray-400">
                <Info size={14} />
              </span>
            )}
          </h3>
          <p className="text-xs text-gray-500">
            per {graph.granularity}
            {status !== "done" && (
              <span className="ml-2 inline-flex items-center gap-1 text-blue-700">
                <Loader2 size={12} className="animate-spin" />
                {status === "waiting" ? "waiting for lines" : `${done} of ${graph.lines.length} lines`}
              </span>
            )}
          </p>
        </div>
        <div className="flex shrink-0 gap-1">
          <IconButton title={showTable ? "Show the chart" : "Show as a table"} onClick={() => setShowTable(!showTable)}>
            <Table2 size={16} />
          </IconButton>
          {changed && (
            <IconButton title="Reset this graph to its configured lines" onClick={onReset}>
              <RotateCcw size={16} />
            </IconButton>
          )}
          <IconButton title="Edit graph" onClick={onEdit}>
            <Settings size={16} />
          </IconButton>
          <IconButton title="Remove graph" onClick={onRemove} danger>
            <X size={16} />
          </IconButton>
        </div>
      </div>

      {series.length > 1 && (
        <ul className="mb-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-700">
          {series.map((s) => (
            <li key={s.id} className="flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-3 rounded" style={{ backgroundColor: s.color }} />
              {s.name}
            </li>
          ))}
        </ul>
      )}

      {data?.errors.map((error) => (
        <p key={`${error.line}-${error.detail}`} className="mb-1 text-xs text-red-600">
          {error.line ? `${error.line}: ` : ""}
          {error.detail}
        </p>
      ))}

      <div className="relative h-64">
        {status === "waiting" && <Waiting />}
        {showTable ? (
          <DataTable rows={rows} series={series} format={format} withYear={withYear} lastBucket={lastBucket} />
        ) : (
          chartRows.length > 0 && (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartRows} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke={INK.grid} />
                <XAxis
                  dataKey="bucket"
                  tickFormatter={(value: string) => formatDay(value)}
                  stroke={INK.axis}
                  tick={{ fill: INK.secondary, fontSize: 11 }}
                  minTickGap={24}
                  tickLine={false}
                />
                <YAxis
                  tickFormatter={(value: number) => format(value)}
                  stroke={INK.axis}
                  tick={{ fill: INK.secondary, fontSize: 11 }}
                  width={52}
                  axisLine={false}
                  tickLine={false}
                  domain={ratio ? [0, "auto"] : ["auto", "auto"]}
                  allowDecimals={!whole}
                />
                <Tooltip
                  cursor={{ stroke: INK.axis, strokeWidth: 1 }}
                  content={(props) => <SeriesTooltip {...props} series={series} format={format} withYear={withYear} />}
                />
                {series.map((s) => (
                  <Line
                    key={s.line.key}
                    dataKey={s.id}
                    name={s.name}
                    type="monotone"
                    stroke={s.color}
                    strokeWidth={2}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    connectNulls
                    dot={({ cx, cy, index }: DotProps) => (
                      <LoneDot key={`dot-${index}`} cx={cx} cy={cy} index={index} color={s.color} lone={lone.get(s.id) ?? null} />
                    )}
                    activeDot={{ r: 4, stroke: "#ffffff", strokeWidth: 2 }}
                    isAnimationActive
                    animationDuration={700}
                  />
                ))}
              </LineChart>
            </ResponsiveContainer>
          )
        )}
        {status === "done" && rows.length === 0 && data?.errors.length === 0 && (
          <div className="flex h-full items-center justify-center text-sm text-gray-500">No data</div>
        )}
        {!showTable && rows.length > 0 && chartRows.length === 0 && (
          <div className="flex h-full items-center justify-center text-sm text-gray-500">
            Only this {graph.granularity} so far: see the table
          </div>
        )}
      </div>
    </div>
  );
}

type DotProps = { cx?: number; cy?: number | null; index?: number };

// A line runs across the buckets without a value, such as a ratio's days
// under its min_denominator, so a sparse line still reads as one. A line's
// only value draws no line: show it as a dot, so it is not lost.
function LoneDot({ cx, cy, index, color, lone }: DotProps & { color: string; lone: number | null }) {
  if (index === undefined || index !== lone || cx === undefined || cy === undefined || cy === null) {
    return <g key={`dot-${index}`} />;
  }
  return <circle key={`dot-${index}`} cx={cx} cy={cy} r={2.5} fill={color} />;
}

function IconButton({
  title,
  onClick,
  danger = false,
  children,
}: {
  title: string;
  onClick: () => void;
  danger?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      title={title}
      aria-label={title}
      onClick={onClick}
      className={`rounded p-1 ${danger ? "text-red-500 hover:text-red-700" : "text-gray-500 hover:text-gray-700"} hover:bg-gray-100`}
    >
      {children}
    </button>
  );
}

// Waiting for a graph's first line.
function Waiting() {
  return (
    <div className="absolute inset-0 flex flex-col justify-end gap-3 overflow-hidden rounded bg-gray-50 p-4">
      {[0.7, 0.45, 0.6].map((width, index) => (
        <div
          key={index}
          className="h-2 animate-pulse rounded bg-gray-200"
          style={{ width: `${width * 100}%`, animationDelay: `${index * 150}ms` }}
        />
      ))}
      <div className="absolute inset-0 flex items-center justify-center text-sm text-gray-500">
        <Loader2 size={18} className="mr-2 animate-spin" />
        Computing lines
      </div>
    </div>
  );
}

function SeriesTooltip({
  active,
  label,
  payload,
  series,
  format,
  withYear,
}: TooltipContentProps<ValueType, NameType> & {
  series: Series[];
  format: (value: number) => string;
  withYear: boolean;
}) {
  if (!active || !payload?.length || typeof label !== "string") {
    return null;
  }
  const row = payload[0].payload as Record<string, number | null>;
  const shown = series
    .map((s) => ({ s, value: row[s.id] }))
    .sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity));
  return (
    <div className="rounded-md border border-gray-200 bg-white px-3 py-2 text-xs shadow-md">
      <div className="mb-1 text-gray-500">{formatDay(label, withYear)}</div>
      {shown.map(({ s, value }) => (
        <div key={s.id} className="flex items-center gap-2">
          <span className="inline-block h-0.5 w-3 rounded" style={{ backgroundColor: s.color }} />
          <span className="font-semibold text-gray-900 tabular-nums">
            {value === null || value === undefined ? "no value" : format(value)}
          </span>
          <span className="text-gray-600">{s.name}</span>
        </div>
      ))}
    </div>
  );
}

function DataTable({
  rows,
  series,
  format,
  withYear,
  lastBucket,
}: {
  rows: Record<string, string | number | null>[];
  series: Series[];
  format: (value: number) => string;
  withYear: boolean;
  lastBucket: string | null;
}) {
  return (
    <div className="custom-scrollbar h-full overflow-auto">
      <table className="min-w-full text-xs">
        <thead className="sticky top-0 bg-gray-100">
          <tr>
            <th className="p-1.5 text-left font-medium">Date</th>
            {series.map((s) => (
              <th key={s.id} className="p-1.5 text-right font-medium">
                {s.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[...rows].reverse().map((row) => (
            <tr key={String(row.bucket)} className="border-b border-gray-100">
              <td className="p-1.5 whitespace-nowrap">
                {formatDay(String(row.bucket), withYear)}
                {row.bucket === lastBucket && ", so far"}
              </td>
              {series.map((s) => {
                const value = row[s.id];
                return (
                  <td key={s.id} className="p-1.5 text-right tabular-nums">
                    {typeof value === "number" ? format(value) : ""}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
