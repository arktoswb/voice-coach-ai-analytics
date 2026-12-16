"use client";

import { ChevronDown, ChevronUp, Download, Eye, Loader2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  downloadPost,
  getJson,
  postJson,
  type Conversation,
  type Dashboard,
  type EntitySchema,
  type LogEntry,
  type LogsResponse,
  type LogsView as View,
} from "@/lib/api";
import { messageHistory, systemPrompt } from "@/lib/conversation";
import { formatValue } from "@/lib/format";
import { useBackend } from "@/lib/useBackend";
import { useFeed } from "@/lib/useFeed";
import { usePost } from "@/lib/usePost";
import { useViewQuery } from "@/lib/useViewQuery";
import { readLogs, writeLogs, type LogsState } from "@/lib/viewState";

import { Frame } from "../Frame";
import { Chips, FilterHelp, Section, SliceHelp, TimeFilters } from "../Panel";
import { ResetButton } from "../ResetButton";
import { Loading } from "../table/TableView";
import { JsonPopup, TextPopup } from "./JsonPopup";
import { SessionTimeline } from "./SessionTimeline";

type Group = NonNullable<LogsResponse["entry_groups"]>[number];

export function LogsView({ dashboard, view }: { dashboard: Dashboard; view: View }) {
  const read = useCallback((query: URLSearchParams) => readLogs(view, query), [view]);
  const write = useCallback((state: LogsState) => writeLogs(view, state), [view]);
  const { state, setState, reset, customized } = useViewQuery(read, write);
  const { dataVersion } = useFeed();
  const { data: schema } = useBackend<EntitySchema>(`/analytics/${view.entity}/schema`, dataVersion);
  const path = `/analytics/${view.entity}/logs`;
  const body = useMemo(
    () => ({ filters: [...view.filters, ...state.filters], groups: state.groups }),
    [view, state],
  );
  const { data, error, loading } = usePost<LogsResponse>(path, body, dataVersion);
  // Pages loaded after the first, dropped when the first page is reloaded:
  // for other filters or groups, or new data. A page still on its way then
  // is cancelled, so it cannot land on the new results.
  const [more, setMore] = useState<LogsResponse[]>([]);
  const [loadingMore, setLoadingMore] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const conversation = schema?.conversation ?? null;
  const [moreError, setMoreError] = useState<string | null>(null);
  const moreRequest = useRef<AbortController | null>(null);
  useEffect(() => {
    moreRequest.current?.abort();
    moreRequest.current = null;
    setMore([]);
    setLoadingMore(false);
    setMoreError(null);
  }, [data]);
  useEffect(() => () => moreRequest.current?.abort(), []);

  const pages = data ? [data, ...more] : [];
  const entries = pages.flatMap((page) => page.entries ?? []);
  const groups = pages.flatMap((page) => page.entry_groups ?? []);
  const last = pages[pages.length - 1];
  const total = data ? (state.groups.length ? (data.total_groups ?? 0) : data.total_entries) : 0;
  const shown = state.groups.length ? groups.length : entries.length;
  const timeline = view.timeline && state.groups.length > 0 ? view.timeline : null;
  // In a group, its entries share the group's fields, which the group shows:
  // their lines leave them out. A group by a condition, whose entries'
  // values may differ, is no column name and stays.
  const entryColumns = state.columns.filter((c) => !state.groups.includes(c));
  const timeField = schema?.time_field ?? "";

  const loadMore = async () => {
    // While the first page reloads, the pages shown belong to the request
    // before: no next page of them.
    if (!last || loading || moreRequest.current) {
      return;
    }
    const controller = new AbortController();
    moreRequest.current = controller;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const page = await postJson<LogsResponse>(
        path,
        { ...body, offset: last.offset + last.limit },
        controller.signal,
      );
      if (!controller.signal.aborted) {
        setMore((previous) => [...previous, page]);
      }
    } catch (failure) {
      if (!controller.signal.aborted) {
        setMoreError(failure instanceof Error ? failure.message : String(failure));
      }
    } finally {
      if (moreRequest.current === controller) {
        moreRequest.current = null;
        setLoadingMore(false);
      }
    }
  };

  const panel = (
    <>
      <Section title="Filters" defaultOpen>
        <Chips
          title="filters"
          items={state.filters}
          locked={view.filters}
          onChange={(filters) => setState({ ...state, filters })}
          placeholder="e.g. event:in:screen_viewed"
          color="blue"
          help={<FilterHelp />}
        />
        {schema && <TimeFilters timeField={schema.time_field} filters={state.filters} onChange={(filters) => setState({ ...state, filters })} />}
      </Section>
      <Section title="Groups" defaultOpen>
        <Chips
          title="groups"
          items={state.groups}
          onChange={(groups) => setState({ ...state, groups })}
          placeholder="e.g. session_id"
          color="green"
          suggestions={(data?.group_options ?? []).map((o) => ({
            value: o.field,
            hint: o.kind === "number" ? `numbers from ${o.min} to ${o.max}` : `${o.values} values`,
          }))}
          help={<SliceHelp what="group" />}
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
          suggestions={[...(schema?.fields.metadata.map((f) => f.field) ?? []), ...(schema?.fields.metrics ?? [])].map((f) => ({ value: f }))}
        />
        <p className="text-gray-300">The fields shown on each entry&apos;s line.</p>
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
      <div className="p-4">
        {error && <p className="py-2 text-center text-xs text-red-600">{error}</p>}
        {!data && loading && <Loading />}
        {data && (
          <div className={loading ? "opacity-60 transition-opacity" : "transition-opacity"}>
            <div className="mb-2 flex items-center justify-between gap-2 text-xs text-gray-600">
              <span className="flex items-center gap-2">
                {state.groups.length
                  ? `${total} groups of ${data.total_entries} entries, the newest first`
                  : `${data.total_entries} entries, the newest first`}
                {loading && <Loader2 size={12} className="animate-spin" />}
              </span>
              {data.total_entries > 0 && (
                <button
                  onClick={() =>
                    void downloadPost(`${path}/csv`, { filters: body.filters }, `${view.id}.csv`).catch((failure: unknown) =>
                      setDownloadError(failure instanceof Error ? failure.message : String(failure)),
                    )
                  }
                  title="Every entry the filters keep, with all its fields, as CSV"
                  className="inline-flex items-center gap-1 rounded bg-green-50 px-2.5 py-1.5 text-gray-700 transition-colors hover:bg-green-200"
                >
                  <Download size={12} />
                  Download logs
                </button>
              )}
            </div>
            {downloadError && <p className="mb-2 text-xs text-red-600">Download failed: {downloadError}</p>}
            {total === 0 && <p className="py-4 text-center text-gray-600">No entries match.</p>}
            {timeline
              ? groups.map((group, index) => (
                  <SessionTimeline
                    key={JSON.stringify(group.key)}
                    group={group}
                    timeline={timeline}
                    columns={entryColumns}
                    timeField={timeField}
                    units={schema?.units ?? {}}
                    entity={view.entity}
                    defaultOpen={index === 0}
                  />
                ))
              : state.groups.length
                ? groups.map((group) => (
                    <GroupCard key={JSON.stringify(group.key)} group={group} columns={entryColumns} timeField={timeField} entity={view.entity} conversation={conversation} />
                  ))
                : entries.map((entry) => (
                    <EntryCard key={entry.name} entry={entry} columns={state.columns} timeField={timeField} entity={view.entity} conversation={conversation} />
                  ))}
            {shown < total && (
              <button
                onClick={() => void loadMore()}
                disabled={loadingMore || loading}
                className="mt-2 w-full rounded-lg border border-gray-300 bg-white py-2 text-sm text-gray-700 hover:bg-gray-50 disabled:opacity-60"
              >
                {loadingMore ? "Loading" : `Load more (${shown} of ${total} shown)`}
              </button>
            )}
            {moreError && <p className="mt-1 text-center text-xs text-red-600">{moreError}</p>}
          </div>
        )}
      </div>
    </Frame>
  );
}

function GroupCard({
  group,
  columns,
  timeField,
  entity,
  conversation,
}: {
  group: Group;
  columns: string[];
  timeField: string;
  entity: string;
  conversation: Conversation | null;
}) {
  const [open, setOpen] = useState(true);
  return (
    <div className="mb-3 rounded-lg border border-gray-300 bg-gray-100 p-3">
      <div className="flex items-start justify-between gap-2">
        <button className="flex flex-1 items-start gap-2 text-left text-xs" onClick={() => setOpen(!open)}>
          {open ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          <div>
            {Object.entries(group.key).map(([name, value]) => (
              <div key={name}>
                <b className="text-green-700">{name}:</b> {value === null ? <i>none</i> : formatValue(value)}
              </div>
            ))}
            <div className="text-gray-600">
              {group.entries.length} entries
              {range(group.summary.metadata[timeField])}
            </div>
          </div>
        </button>
        <SummaryButtons summary={group.summary} />
      </div>
      {open && (
        <div className="mt-2 ml-4">
          {group.entries.map((entry) => (
            <EntryCard key={entry.name} entry={entry} columns={columns} timeField={timeField} entity={entity} conversation={conversation} />
          ))}
        </div>
      )}
    </div>
  );
}

function range(cell: { value?: unknown; min?: unknown; max?: unknown } | undefined): string {
  if (!cell) {
    return "";
  }
  if (cell.min !== undefined) {
    return `, ${formatValue(cell.min)} to ${formatValue(cell.max)}`;
  }
  return cell.value !== undefined ? `, ${formatValue(cell.value)}` : "";
}

// One entry: its time and columns on one line, all its fields when opened,
// and its details, read from the backend the first time it is opened.
export function EntryCard({
  entry,
  columns,
  timeField,
  entity,
  conversation,
}: {
  entry: LogEntry;
  columns: string[];
  timeField: string;
  entity: string;
  conversation: Conversation | null;
}) {
  const [open, setOpen] = useState(false);
  // The entry with its details, and the entry it was read for: a refresh
  // brings a new entry, whose details are read again.
  const [full, setFull] = useState<{ for: LogEntry; entry: LogEntry } | null>(null);
  const [detailsError, setDetailsError] = useState<string | null>(null);
  const [json, setJson] = useState(false);
  const current = full?.for === entry ? full.entry : null;
  const [text, setText] = useState<{ title: string; text: string } | null>(null);
  const history = messageHistory(conversation, current?.details);
  const system = systemPrompt(conversation, current?.details);

  useEffect(() => {
    if (!open || current) {
      return;
    }
    // Aborted when the entry changes or the card closes: an answer for the
    // entry before is never shown.
    const controller = new AbortController();
    setDetailsError(null);
    getJson<LogEntry>(`/analytics/${entity}/logs/${encodeURI(entry.name)}`, controller.signal)
      .then((found) => setFull({ for: entry, entry: found }))
      .catch((failure: unknown) => {
        if (!controller.signal.aborted) {
          setDetailsError(failure instanceof Error ? failure.message : String(failure));
        }
      });
    return () => controller.abort();
  }, [open, current, entry, entity]);

  const toggle = () => setOpen(!open);
  const shown = current ?? entry;
  const time = entry.metadata[timeField];
  return (
    <div className="mb-2 rounded-lg border border-gray-200 bg-white p-3 text-gray-900">
      <button className="flex w-full items-start gap-2 text-left" onClick={toggle}>
        {open ? <ChevronUp size={16} className="mt-0.5 shrink-0" /> : <ChevronDown size={16} className="mt-0.5 shrink-0" />}
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
          {time !== undefined && <span className="font-medium">{formatValue(time)}</span>}
          {columns
            .filter((c) => c !== timeField)
            .map((column) => {
              const value = column in entry.metadata ? entry.metadata[column] : entry.metrics[column];
              if (value === undefined || value === null || value === "") {
                return null;
              }
              return (
                <span key={column} className="max-w-xl truncate text-xs text-gray-700" title={`${column}: ${formatValue(value)}`}>
                  <span className="text-gray-500">{column}:</span> {formatValue(value)}
                </span>
              );
            })}
        </div>
      </button>
      {open && (
        <div className="mt-3 space-y-3">
          <div className="flex flex-wrap justify-end gap-3">
            {history && <ViewButton label="View Message History" onClick={() => setText({ title: "Message History", text: history })} />}
            {system && <ViewButton label="View System Prompt" onClick={() => setText({ title: "System Prompt", text: system })} />}
            <ViewButton label="View JSON" onClick={() => setJson(true)} />
          </div>
          <Fields title="Metadata" values={shown.metadata} />
          <Fields title="Metrics" values={shown.metrics} />
          {!current && !detailsError && <p className="text-xs text-gray-500">Loading details</p>}
          {detailsError && <p className="text-xs text-red-600">Details could not be read: {detailsError}</p>}
          {current?.details && Object.keys(current.details).length > 0 && <Details values={current.details} />}
        </div>
      )}
      {json && <JsonPopup title={entry.name} value={current ?? shown} onClose={() => setJson(false)} />}
      {text && <TextPopup title={text.title} text={text.text} onClose={() => setText(null)} />}
    </div>
  );
}

function ViewButton({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button onClick={onClick} className="flex items-center gap-1 text-xs text-blue-600 hover:text-blue-800">
      <Eye size={12} />
      {label}
    </button>
  );
}

// A group's summary, as the source shows it: its metadata, the values its
// entries share and the ranges of times and numbers, and its metrics, each
// with mean, min, max, sum, n, median and p95.
export function SummaryButtons({ summary }: { summary: Group["summary"] }) {
  const [shown, setShown] = useState<"metadata" | "metrics" | null>(null);
  return (
    <div className="flex shrink-0 flex-col items-end gap-1">
      <ViewButton label="Aggregated Metadata JSON" onClick={() => setShown("metadata")} />
      <ViewButton label="Aggregated Metrics JSON" onClick={() => setShown("metrics")} />
      {shown && (
        <JsonPopup
          title={shown === "metadata" ? "Aggregated Metadata" : "Aggregated Metrics"}
          value={summary[shown]}
          onClose={() => setShown(null)}
        />
      )}
    </div>
  );
}

export function Fields({ title, values }: { title: string; values: Record<string, unknown> }) {
  const entries = Object.entries(values).filter(([, value]) => value !== null && value !== "");
  if (entries.length === 0) {
    return null;
  }
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold">{title}</h4>
      <div className="space-y-1 rounded bg-gray-50 p-2">
        {entries.map(([key, value]) => (
          <div key={key} className="text-xs break-words">
            <span className="font-medium">{key}:</span> {formatValue(value)}
          </div>
        ))}
      </div>
    </div>
  );
}

// Long values, such as an agent's input and output, pretty printed.
function Details({ values }: { values: Record<string, unknown> }) {
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold">Details</h4>
      <div className="space-y-2">
        {Object.entries(values).map(([key, value]) => (
          <div key={key}>
            <div className="text-xs font-medium">{key}</div>
            <pre className="custom-scrollbar max-h-80 overflow-auto rounded bg-gray-50 p-2 text-[11px] whitespace-pre-wrap">
              {pretty(value)}
            </pre>
          </div>
        ))}
      </div>
    </div>
  );
}

function pretty(value: unknown): string {
  if (typeof value === "string") {
    try {
      return JSON.stringify(JSON.parse(value), null, 2);
    } catch {
      return value;
    }
  }
  return JSON.stringify(value, null, 2);
}
