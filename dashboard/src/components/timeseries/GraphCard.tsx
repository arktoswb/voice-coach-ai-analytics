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

import { RATIO_AGGREGATES, type Aggregate, type SeriesGraph, type SeriesLine } from "@/lib/api";
import { ColorSlots } from "@/lib/colors";
import { formatDay, formatNumber, formatPercent } from "@/lib/format";
import type { GraphData, GraphLine } from "@/lib/useSeriesStream";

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
// a crosshair tooltip with every series, a table view, and quick inputs for
// its lines' parameters and ratio thresholds.
export function GraphCard({
  graph,
  data,
  changed,
  onChange,
  onEdit,
  onRemove,
  onReset,
}: {
  graph: SeriesGraph;
  data: GraphData | undefined;
  // The viewer changed this configured graph: it can be reset.
  changed: boolean;
  onChange: (graph: SeriesGraph) => void;
  onEdit: () => void;
  onRemove: () => void;
  onReset: () => void;
}) {
  const [showTable, setShowTable] = useState(false);
  // Kept across reloads, so a series keeps its color.
  const slots = useRef(new ColorSlots());
  const status = data?.status ?? "waiting";
  const ratio = graph.lines.every((line) => RATIO_AGGREGATES.includes(line.aggregate));
  const format = ratio ? formatPercent : formatNumber;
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
          row[s.id] = s.line.values[index] ?? null;
        }
        return row;
      }),
    [data?.buckets, series],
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

      <LineInputs graph={graph} onChange={onChange} />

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
          <DataTable rows={rows} series={series} format={format} withYear={withYear} />
        ) : (
          rows.length > 0 && (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={rows} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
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
                    dot={({ cx, cy, index }: DotProps) => <IsolatedDot key={`dot-${index}`} cx={cx} cy={cy} index={index} color={s.color} values={s.line.values} />}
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
      </div>
    </div>
  );
}

type DotProps = { cx?: number; cy?: number; index?: number };

// A value with no value on either side draws no line: show it as a dot, so
// a thresholded ratio line's lone days are not lost.
function IsolatedDot({ cx, cy, index, color, values }: DotProps & { color: string; values: (number | null)[] }) {
  if (index === undefined || cx === undefined || cy === undefined || values[index] === null) {
    return <g key={`dot-${index}`} />;
  }
  const alone = (values[index - 1] ?? null) === null && (values[index + 1] ?? null) === null;
  return alone ? <circle key={`dot-${index}`} cx={cx} cy={cy} r={2.5} fill={color} /> : <g key={`dot-${index}`} />;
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
}: {
  rows: Record<string, string | number | null>[];
  series: Series[];
  format: (value: number) => string;
  withYear: boolean;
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
              <td className="p-1.5 whitespace-nowrap">{formatDay(String(row.bucket), withYear)}</td>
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

// Quick inputs for the values a viewer changes most: each line's parameters,
// such as a latency threshold, and a ratio line's least denominator.
function LineInputs({ graph, onChange }: { graph: SeriesGraph; onChange: (graph: SeriesGraph) => void }) {
  const update = (index: number, line: SeriesLine) =>
    onChange({ ...graph, lines: graph.lines.map((l, i) => (i === index ? line : l)) });
  const inputs = graph.lines.flatMap((line, index) => [
    ...line.parameters.map((parameter, p) => (
      <NumberInput
        key={`${line.label}-${parameter.id}`}
        label={graph.lines.length > 1 ? `${line.label} ${parameter.id}` : parameter.id}
        title={`${parameter.id}: a value of ${parameter.metric} used in this line's conditions`}
        value={parameter.value}
        onCommit={(value) =>
          update(index, {
            ...line,
            parameters: line.parameters.map((x, i) => (i === p ? { ...x, value } : x)),
          })
        }
      />
    )),
    ...(RATIO_AGGREGATES.includes(line.aggregate)
      ? [
          <NumberInput
            key={`${line.label}-min`}
            label={graph.lines.length > 1 ? `${line.label} min denominator` : "min denominator"}
            title="The least denominator a bucket needs to show a value: the entries in it for a share, the distinct values in the bucket before for retention"
            value={line.min_denominator ?? 1}
            min={1}
            onCommit={(value) =>
              update(index, { ...line, min_denominator: Math.max(1, Math.round(value)) })
            }
          />,
        ]
      : []),
  ]);
  if (inputs.length === 0) {
    return null;
  }
  return <div className="mb-2 flex flex-wrap gap-2">{inputs}</div>;
}

function NumberInput({
  label,
  title,
  value,
  min,
  onCommit,
}: {
  label: string;
  title: string;
  value: number;
  min?: number;
  onCommit: (value: number) => void;
}) {
  const [text, setText] = useState(String(value));
  const [seen, setSeen] = useState(value);
  if (seen !== value) {
    setSeen(value);
    setText(String(value));
  }
  const commit = () => {
    const number = Number(text);
    if (text.trim() !== "" && Number.isFinite(number) && number !== value) {
      onCommit(number);
    } else {
      setText(String(value));
    }
  };
  return (
    <label title={title} className="flex items-center gap-1 rounded bg-gray-100 px-2 py-1 text-xs text-gray-700">
      {label}
      <input
        type="number"
        value={text}
        min={min}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && commit()}
        className="w-20 rounded border border-gray-300 bg-white px-1 py-0.5 text-right tabular-nums"
      />
    </label>
  );
}
