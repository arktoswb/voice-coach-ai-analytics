"use client";

import { ChevronDown, ChevronRight, ChevronUp, Eye, Play } from "lucide-react";
import { useState } from "react";

import type { LogEntry, LogsResponse, Timeline } from "@/lib/api";
import { formatClock, formatDuration, formatOffset, formatTime, formatValue } from "@/lib/format";
import { playSession } from "@/lib/replay";
import { useDashboards } from "@/lib/useDashboards";

import { Fields, SummaryButtons } from "./LogsView";
import { JsonPopup } from "./JsonPopup";

type Group = NonNullable<LogsResponse["entry_groups"]>[number];

function timeOf(entry: LogEntry, timeField: string): number | null {
  const value = entry.metadata[timeField];
  // An unreadable time is no time: an entry without one has no offset.
  const time = typeof value === "string" ? new Date(value).getTime() : NaN;
  return Number.isNaN(time) ? null : time;
}

function valueOf(entry: LogEntry, field: string): unknown {
  return field in entry.metadata ? entry.metadata[field] : entry.metrics[field];
}

// The value of a header field: the one the group's entries share, or, when
// only some entries have it, as a visit that began before login, the one
// value all of those entries agree on.
function headerValue(group: Group, entries: LogEntry[], field: string): unknown {
  const shared = group.summary.metadata[field]?.value;
  if (shared !== undefined && shared !== null && shared !== "") {
    return shared;
  }
  const found = new Set(
    entries.map((e) => valueOf(e, field)).filter((v) => v !== undefined && v !== null && v !== "").map((v) => String(v)),
  );
  return found.size === 1 ? [...found][0] : undefined;
}

// An inline value, in its unit: a duration in ms reads as one.
function inlineValue(value: unknown, unit: string | undefined): string {
  return unit === "ms" && typeof value === "number" ? formatDuration(value) : formatValue(value);
}

// The values of the path fields in time order, a value repeated in a row
// shown once: the screens a visit went through.
function pathOf(entries: LogEntry[], fields: string[]): string[] {
  const path: string[] = [];
  for (const entry of entries) {
    for (const field of fields) {
      const value = valueOf(entry, field);
      if (value !== undefined && value !== null && value !== "" && path[path.length - 1] !== String(value)) {
        path.push(String(value));
      }
    }
  }
  return path;
}

// One group of a logs view, such as a telemetry session, as a timeline: a
// header with the fields its entries share, such as user and client, when
// it began and how long it lasted, the path it took, and its entries oldest
// first, each at its time since the first.
export function SessionTimeline({
  group,
  timeline,
  columns,
  timeField,
  units,
  defaultOpen,
}: {
  group: Group;
  timeline: Timeline;
  columns: string[];
  timeField: string;
  units: Record<string, string>;
  entity: string;
  defaultOpen: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const [playError, setPlayError] = useState<string | null>(null);
  const replayUrl = useDashboards().data?.replay_page_url;
  const sessionId = timeline.replay_session_field ? group.key[timeline.replay_session_field] : null;
  const entries = [...group.entries].reverse();
  const times = entries.map((e) => timeOf(e, timeField)).filter((t): t is number => t !== null);
  const start = times.length ? Math.min(...times) : null;
  const end = times.length ? Math.max(...times) : null;
  const path = pathOf(entries, timeline.path);
  const header = timeline.header
    .map((field) => ({ field, value: headerValue(group, entries, field) }))
    .filter(({ value }) => value !== undefined && value !== null && value !== "");
  const key = Object.values(group.key).map((v) => formatValue(v)).join(", ");
  const pathFields = new Set(timeline.path);

  return (
    <div className="mb-3 rounded-lg border border-gray-300 bg-white">
      <div className="flex items-start gap-2 p-3">
        <button className="flex min-w-0 flex-1 items-start gap-2 text-left" onClick={() => setOpen(!open)}>
        {open ? <ChevronUp size={16} className="mt-0.5 shrink-0" /> : <ChevronDown size={16} className="mt-0.5 shrink-0" />}
        <div className="min-w-0 flex-1 space-y-1.5">
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className="font-semibold">{start !== null ? formatTime(new Date(start).toISOString()) : key}</span>
            {start !== null && end !== null && (
              <span className="text-sm text-gray-600">
                {formatDuration(end - start)}, {entries.length} event{entries.length === 1 ? "" : "s"}
              </span>
            )}
            <span className="text-xs text-gray-400" title={Object.keys(group.key).join(", ")}>
              {key}
            </span>
          </div>
          {header.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {header.map(({ field, value }) => (
                <span key={field} title={field} className="rounded bg-gray-100 px-1.5 py-0.5 text-xs text-gray-700">
                  {formatValue(value)}
                </span>
              ))}
            </div>
          )}
          {path.length > 0 && (
            <div className="flex flex-wrap items-center gap-0.5 text-xs" title={`Path: ${timeline.path.join(", ")}`}>
              {path.map((step, index) => (
                <span key={index} className="flex items-center gap-0.5">
                  {index > 0 && <ChevronRight size={12} className="text-gray-400" />}
                  <span className="rounded-full bg-blue-50 px-2 py-0.5 text-blue-800">{step}</span>
                </span>
              ))}
            </div>
          )}
        </div>
        </button>
        {replayUrl && typeof sessionId === "string" && sessionId !== "" && (
          <button
            onClick={() => {
              setPlayError(null);
              playSession(replayUrl, sessionId, setPlayError);
            }}
            title="Replay this session in the app, in a new window"
            className="inline-flex shrink-0 items-center gap-1 rounded bg-green-50 px-2.5 py-1.5 text-xs text-gray-700 transition-colors hover:bg-green-200"
          >
            <Play size={12} />
            Play
          </button>
        )}
        <SummaryButtons summary={group.summary} />
      </div>
      {playError && <p className="px-3 pb-2 text-xs text-red-600">Replay: {playError}</p>}
      {open && (
        <ol className="border-t border-gray-200 py-1">
          {entries.map((entry) => (
            <TimelineRow
              key={entry.name}
              entry={entry}
              start={start}
              timeField={timeField}
              columns={columns.filter((c) => c !== timeField && !pathFields.has(c))}
              pathFields={timeline.path}
              inlinePrefixes={timeline.inline_prefixes}
              units={units}
            />
          ))}
        </ol>
      )}
    </div>
  );
}

function TimelineRow({
  entry,
  start,
  timeField,
  columns,
  pathFields,
  inlinePrefixes,
  units,
}: {
  entry: LogEntry;
  start: number | null;
  timeField: string;
  columns: string[];
  pathFields: string[];
  inlinePrefixes: string[];
  units: Record<string, string>;
}) {
  const [open, setOpen] = useState(false);
  const [json, setJson] = useState(false);
  const time = timeOf(entry, timeField);
  const [main, ...rest] = columns;
  const steps = pathFields.map((field) => valueOf(entry, field)).filter((v) => v !== undefined && v !== null && v !== "");
  const inline = [...Object.entries(entry.metadata), ...Object.entries(entry.metrics)].filter(
    ([name, value]) => inlinePrefixes.some((prefix) => name.startsWith(prefix)) && value !== null && value !== "",
  );
  return (
    <li className="group border-l-2 border-transparent hover:border-blue-400 hover:bg-gray-50">
      <button className="flex w-full items-baseline gap-3 px-3 py-1 text-left text-xs" onClick={() => setOpen(!open)}>
        <span
          className="w-16 shrink-0 text-right text-gray-500 tabular-nums"
          title={time !== null ? formatClock(new Date(time).toISOString()) : undefined}
        >
          {time !== null && start !== null ? formatOffset(time - start) : ""}
        </span>
        <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2 gap-y-0.5">
          {main && <span className="font-medium text-gray-900">{formatValue(valueOf(entry, main))}</span>}
          {rest.map((column) => {
            const value = valueOf(entry, column);
            if (value === undefined || value === null || value === "") {
              return null;
            }
            return (
              <span key={column} title={column} className="rounded bg-gray-100 px-1.5 text-gray-600">
                {formatValue(value)}
              </span>
            );
          })}
          {steps.length > 0 && (
            <span className="flex items-center gap-0.5 text-blue-800" title={pathFields.join(", ")}>
              {steps.map((step, index) => (
                <span key={index} className="flex items-center gap-0.5">
                  {index > 0 && <ChevronRight size={10} className="text-gray-400" />}
                  {String(step)}
                </span>
              ))}
            </span>
          )}
          {inline.map(([name, value]) => (
            <span key={name} className="text-gray-500">
              {name.replace(/^[^/]*\//, "")}=<span className="text-gray-800">{inlineValue(value, units[name])}</span>
            </span>
          ))}
        </span>
      </button>
      {open && (
        <div className="space-y-2 px-3 pb-2 pl-22">
          <div className="flex justify-end">
            <button onClick={() => setJson(true)} className="flex items-center gap-1 text-xs text-blue-600 hover:text-blue-800">
              <Eye size={12} />
              View JSON
            </button>
          </div>
          <Fields title="Metadata" values={entry.metadata} />
          <Fields title="Metrics" values={entry.metrics} />
        </div>
      )}
      {json && <JsonPopup title={entry.name} value={entry} onClose={() => setJson(false)} />}
    </li>
  );
}
