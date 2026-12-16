"use client";

import { Plus, X } from "lucide-react";
import { useEffect, useId, useState } from "react";

import {
  AGGREGATES,
  DISTINCT_AGGREGATES,
  NUMBER_AGGREGATES,
  RATIO_AGGREGATES,
  type Aggregate,
  type EntitySchema,
  type SeriesGraph,
  type SeriesLine,
} from "@/lib/api";

const AGGREGATE_HELP: Record<Aggregate, string> = {
  count: "the number of entries",
  sum: "the sum of a number field",
  mean: "the mean of a number field",
  min: "the least value of a number field",
  max: "the greatest value of a number field",
  percentile: "a percentile of a number field, such as 50 for the median",
  share: "the share of the entries that match the match conditions",
  distinct: "the number of different values of a field, such as users",
  returning: "the values of a field also seen in the bucket before",
  retention: "returning divided by the bucket before's distinct values",
};

export function newLine(label: string): SeriesLine {
  return {
    label,
    aggregate: "count",
    field: null,
    filters: [],
    slice_field: null,
    min_denominator: null,
    percentile: null,
    match: [],
    parameters: [],
  };
}

// What is wrong with a graph, in the backend's rules, so a viewer fixes it
// before it is sent.
export function graphProblems(graph: SeriesGraph): string[] {
  const problems: string[] = [];
  if (!graph.title.trim()) {
    problems.push("The graph needs a title.");
  }
  if (graph.lines.length === 0) {
    problems.push("The graph needs a line.");
  }
  const labels = graph.lines.map((line) => line.label.trim());
  if (new Set(labels).size !== labels.length) {
    problems.push("Line labels must differ.");
  }
  for (const line of graph.lines) {
    const name = line.label.trim() || "A line";
    if (!line.label.trim()) {
      problems.push("Every line needs a label.");
    }
    if (NUMBER_AGGREGATES.includes(line.aggregate) && !line.field) {
      problems.push(`${name}: ${line.aggregate} needs a field.`);
    }
    if (line.aggregate === "share" && line.match.length === 0) {
      problems.push(`${name}: share needs a match condition.`);
    }
    if (line.aggregate === "percentile" && line.percentile === null) {
      problems.push(`${name}: percentile needs a percentile.`);
    }
    const conditions = [...line.filters, ...line.match].join(" ");
    for (const parameter of line.parameters) {
      if (!conditions.includes(`{${parameter.id}}`)) {
        problems.push(`${name}: parameter ${parameter.id} is not used in a condition.`);
      }
    }
  }
  return problems;
}

// A line as the backend takes it: only the settings its aggregate has.
function tidy(line: SeriesLine): SeriesLine {
  const a = line.aggregate;
  return {
    ...line,
    label: line.label.trim(),
    field: a === "count" || a === "share" ? null : line.field || null,
    percentile: a === "percentile" ? line.percentile : null,
    match: a === "share" ? line.match : [],
    min_denominator: RATIO_AGGREGATES.includes(a) ? line.min_denominator : null,
    slice_field: line.slice_field || null,
  };
}

export function GraphEditor({
  graph,
  schema,
  onSave,
  onClose,
}: {
  graph: SeriesGraph;
  schema: EntitySchema | null;
  onSave: (graph: SeriesGraph) => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState<SeriesGraph>(graph);
  const tidied = { ...draft, title: draft.title.trim(), lines: draft.lines.map(tidy) };
  const problems = graphProblems(tidied);
  const fieldsId = useId();
  const numbersId = useId();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const setLine = (index: number, line: SeriesLine) =>
    setDraft({ ...draft, lines: draft.lines.map((l, i) => (i === index ? line : l)) });

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div className="custom-scrollbar max-h-[90vh] w-full max-w-4xl overflow-auto rounded-lg bg-white p-6">
        <datalist id={fieldsId}>
          {schema?.fields.metadata.map((f) => <option key={f.field} value={f.field} />)}
          {schema?.fields.metrics.map((f) => <option key={f} value={f} />)}
        </datalist>
        <datalist id={numbersId}>
          {schema?.fields.metrics.map((f) => <option key={f} value={f} />)}
        </datalist>
        <h3 className="mb-4 text-lg font-semibold">Configure graph</h3>
        <div className="mb-4 grid gap-3 sm:grid-cols-[1fr_auto]">
          <Field label="Title">
            <input
              value={draft.title}
              onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              className="w-full rounded border p-2 text-sm"
            />
          </Field>
          <Field label="Per">
            <select
              value={draft.granularity}
              onChange={(e) => setDraft({ ...draft, granularity: e.target.value as SeriesGraph["granularity"] })}
              className="rounded border p-2 text-sm"
            >
              <option value="day">day</option>
              <option value="week">week, Monday to Sunday</option>
            </select>
          </Field>
          <div className="sm:col-span-2">
            <Field label="Description">
              <textarea
                value={draft.description}
                onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                rows={2}
                className="w-full rounded border p-2 text-sm"
              />
            </Field>
          </div>
        </div>

        {draft.lines.map((line, index) => (
          <LineEditor
            key={index}
            line={line}
            schema={schema}
            fieldsId={fieldsId}
            numbersId={numbersId}
            onChange={(next) => setLine(index, next)}
            onRemove={() => setDraft({ ...draft, lines: draft.lines.filter((_, i) => i !== index) })}
          />
        ))}
        <button
          onClick={() => setDraft({ ...draft, lines: [...draft.lines, newLine(`Line ${draft.lines.length + 1}`)] })}
          className="mb-4 w-full rounded-lg border-2 border-dashed border-gray-300 py-2 text-gray-600 hover:border-gray-400 hover:text-gray-800"
        >
          + Add line
        </button>

        {problems.length > 0 && (
          <ul className="mb-3 list-disc pl-5 text-sm text-red-600">
            {problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        )}
        <div className="flex justify-end gap-2">
          <button onClick={onClose} className="rounded bg-gray-200 px-4 py-2 text-gray-700 hover:bg-gray-300">
            Cancel
          </button>
          <button
            onClick={() => onSave(tidied)}
            disabled={problems.length > 0}
            className="rounded bg-blue-600 px-4 py-2 text-white hover:bg-blue-700 disabled:opacity-50"
          >
            Apply
          </button>
        </div>
      </div>
    </div>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-gray-500">{hint}</span>}
    </label>
  );
}

function LineEditor({
  line,
  schema,
  fieldsId,
  numbersId,
  onChange,
  onRemove,
}: {
  line: SeriesLine;
  schema: EntitySchema | null;
  fieldsId: string;
  numbersId: string;
  onChange: (line: SeriesLine) => void;
  onRemove: () => void;
}) {
  const a = line.aggregate;
  const takesField = a !== "count" && a !== "share";
  return (
    <div className="mb-4 rounded-lg border border-gray-300 bg-gray-50 p-4">
      <div className="mb-3 flex items-center justify-between">
        <h4 className="font-medium">Line</h4>
        <button onClick={onRemove} className="text-red-500 hover:text-red-700" aria-label="Remove line">
          <X size={16} />
        </button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Label">
          <input value={line.label} onChange={(e) => onChange({ ...line, label: e.target.value })} className="w-full rounded border bg-white p-1.5 text-sm" />
        </Field>
        <Field label="Aggregate" hint={AGGREGATE_HELP[a]}>
          <select
            value={a}
            onChange={(e) => onChange({ ...line, aggregate: e.target.value as Aggregate })}
            className="w-full rounded border bg-white p-1.5 text-sm"
          >
            {AGGREGATES.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </Field>
        {takesField && (
          <Field
            label="Field"
            hint={DISTINCT_AGGREGATES.includes(a) ? `Empty: ${schema?.distinct_field ?? "the entity's distinct field"}` : undefined}
          >
            <input
              value={line.field ?? ""}
              list={NUMBER_AGGREGATES.includes(a) ? numbersId : fieldsId}
              onChange={(e) => onChange({ ...line, field: e.target.value || null })}
              className="w-full rounded border bg-white p-1.5 text-sm"
            />
          </Field>
        )}
        {a === "percentile" && (
          <Field label="Percentile" hint="From 0 to 100: 50 is the median">
            <input
              type="number"
              min={0}
              max={100}
              value={line.percentile ?? ""}
              onChange={(e) => onChange({ ...line, percentile: e.target.value === "" ? null : Number(e.target.value) })}
              className="w-full rounded border bg-white p-1.5 text-sm"
            />
          </Field>
        )}
        {RATIO_AGGREGATES.includes(a) && (
          <Field
            label="Min denominator"
            hint={a === "share" ? "A bucket with fewer entries shows no value" : "A bucket whose bucket before had fewer values shows no value"}
          >
            <input
              type="number"
              min={1}
              value={line.min_denominator ?? 1}
              onChange={(e) => onChange({ ...line, min_denominator: Math.max(1, Math.round(Number(e.target.value) || 1)) })}
              className="w-full rounded border bg-white p-1.5 text-sm"
            />
          </Field>
        )}
        <Field label="Slice by" hint="One line per value of this field, the most frequent first">
          <input
            value={line.slice_field ?? ""}
            list={fieldsId}
            onChange={(e) => onChange({ ...line, slice_field: e.target.value || null })}
            className="w-full rounded border bg-white p-1.5 text-sm"
          />
        </Field>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Conditions
          label="Filters"
          hint="This line's entries, such as agent:in:create"
          items={line.filters}
          fieldsId={fieldsId}
          onChange={(filters) => onChange({ ...line, filters })}
        />
        {a === "share" && (
          <Conditions
            label="Match"
            hint="The entries counted in the share, such as latency_ms:range:5000:"
            items={line.match}
            fieldsId={fieldsId}
            onChange={(match) => onChange({ ...line, match })}
          />
        )}
      </div>
      <Parameters line={line} onChange={onChange} />
    </div>
  );
}

function Conditions({
  label,
  hint,
  items,
  fieldsId,
  onChange,
}: {
  label: string;
  hint: string;
  items: string[];
  fieldsId: string;
  onChange: (items: string[]) => void;
}) {
  const [input, setInput] = useState("");
  const add = () => {
    if (input.trim() && !items.includes(input.trim())) {
      onChange([...items, input.trim()]);
    }
    setInput("");
  };
  return (
    <div>
      <span className="mb-1 block text-sm font-medium">{label}</span>
      <div className="mb-1 flex flex-wrap gap-1">
        {items.map((item) => (
          <span key={item} className="inline-flex items-center gap-1 rounded-full bg-blue-200 px-2 py-1 text-xs text-gray-800">
            <button onClick={() => onChange(items.filter((i) => i !== item))} className="text-red-500" aria-label={`Remove ${item}`}>
              <X size={10} />
            </button>
            {item}
          </span>
        ))}
      </div>
      <div className="flex gap-1">
        <input
          value={input}
          list={fieldsId}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && add()}
          placeholder="field:operator:value"
          className="min-w-0 flex-1 rounded border bg-white p-1.5 text-xs"
        />
        <button onClick={add} className="rounded bg-blue-500 px-2 text-white hover:bg-blue-600" aria-label={`Add to ${label}`}>
          <Plus size={12} />
        </button>
      </div>
      <span className="mt-1 block text-xs text-gray-500">{hint}</span>
    </div>
  );
}

// Values a viewer changes on the graph card without opening this editor,
// used in the line's conditions as {id}.
function Parameters({ line, onChange }: { line: SeriesLine; onChange: (line: SeriesLine) => void }) {
  const set = (index: number, update: Partial<SeriesLine["parameters"][number]>) =>
    onChange({ ...line, parameters: line.parameters.map((p, i) => (i === index ? { ...p, ...update } : p)) });
  return (
    <div className="mt-3">
      <span className="mb-1 block text-sm font-medium">Parameters</span>
      <p className="mb-1 text-xs text-gray-500">
        A value shown on the graph to change quickly, such as a threshold. Write it in a condition on its metric as {"{id}"}, such as
        latency_ms:range:{"{slow_ms}"}:.
      </p>
      {line.parameters.map((parameter, index) => (
        <div key={index} className="mb-1 flex flex-wrap items-center gap-2 text-xs">
          <input value={parameter.id} onChange={(e) => set(index, { id: e.target.value })} placeholder="id" className="w-32 rounded border bg-white p-1" />
          <input value={parameter.metric} onChange={(e) => set(index, { metric: e.target.value })} placeholder="metric" className="w-40 rounded border bg-white p-1" />
          <input
            type="number"
            value={parameter.value}
            onChange={(e) => set(index, { value: Number(e.target.value) })}
            className="w-24 rounded border bg-white p-1"
          />
          <button onClick={() => onChange({ ...line, parameters: line.parameters.filter((_, i) => i !== index) })} className="text-red-500" aria-label="Remove parameter">
            <X size={12} />
          </button>
        </div>
      ))}
      <button
        onClick={() => onChange({ ...line, parameters: [...line.parameters, { id: `value_${line.parameters.length + 1}`, metric: "", value: 0 }] })}
        className="text-xs text-blue-600 hover:text-blue-800"
      >
        + Add parameter
      </button>
    </div>
  );
}
