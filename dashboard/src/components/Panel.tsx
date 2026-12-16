"use client";

import { ChevronDown, ChevronUp, Info, Lock, Plus, X } from "lucide-react";
import { useId, useState } from "react";

// A collapsible section of the control panel.
export function Section({
  title,
  defaultOpen = false,
  children,
}: {
  title: string;
  defaultOpen?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="mb-3 overflow-hidden rounded-lg bg-gray-700">
      <button
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between p-2 text-white hover:bg-gray-600"
      >
        <span className="text-sm font-medium">{title}</span>
        {open ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
      </button>
      {open && <div className="space-y-3 p-3 text-xs">{children}</div>}
    </div>
  );
}

const THEMES = {
  // Filters.
  blue: { item: "bg-blue-950", hover: "hover:bg-blue-800" },
  // Slices, groups and columns.
  green: { item: "bg-green-900", hover: "hover:bg-green-800" },
};

export type Suggestion = { value: string; hint?: string };

// A list of conditions or fields a viewer adds to and removes from, with
// suggestions to add with one click. Locked items always apply and cannot be
// removed, such as a view's own filters.
export function Chips({
  title,
  items,
  locked = [],
  onChange,
  placeholder,
  color,
  suggestions = [],
  help,
  ordered = false,
}: {
  title: string;
  items: string[];
  locked?: string[];
  onChange: (items: string[]) => void;
  placeholder: string;
  color: keyof typeof THEMES;
  suggestions?: Suggestion[];
  help?: React.ReactNode;
  // Items can be moved, as columns.
  ordered?: boolean;
}) {
  const [input, setInput] = useState("");
  const [showHelp, setShowHelp] = useState(false);
  const listId = useId();
  const theme = THEMES[color];
  const add = (value: string) => {
    const found = value.trim();
    if (found && !items.includes(found)) {
      onChange([...items, found]);
    }
    setInput("");
  };
  const move = (index: number, by: number) => {
    const next = [...items];
    const [item] = next.splice(index, 1);
    next.splice(index + by, 0, item);
    onChange(next);
  };
  const offered = suggestions.filter((s) => !items.includes(s.value));
  return (
    <div className="space-y-2">
      {(locked.length > 0 || items.length > 0) && (
        <div className="flex flex-wrap gap-1">
          {locked.map((item) => (
            <span
              key={`locked-${item}`}
              title="Always applied by this view"
              className="inline-flex items-center gap-1 rounded-full bg-gray-600 px-2 py-1 text-gray-200"
            >
              <Lock size={10} />
              {item}
            </span>
          ))}
          {items.map((item, index) => (
            <span
              key={item}
              className={`inline-flex items-center gap-1 rounded-full px-2 py-1 ${theme.item}`}
            >
              <button
                onClick={() => onChange(items.filter((i) => i !== item))}
                className="text-red-400 hover:text-red-300"
                aria-label={`Remove ${item}`}
              >
                <X size={10} />
              </button>
              {ordered && index > 0 && (
                <button
                  onClick={() => move(index, -1)}
                  className="text-gray-300 hover:text-white"
                  aria-label={`Move ${item} earlier`}
                >
                  <ChevronUp size={10} className="-rotate-90" />
                </button>
              )}
              <span className="break-all">{item}</span>
            </span>
          ))}
        </div>
      )}
      <div className="flex gap-1">
        <input
          value={input}
          list={listId}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && add(input)}
          placeholder={placeholder}
          className="min-w-0 flex-1 rounded border border-gray-600 bg-gray-800 p-1.5 text-white placeholder-gray-400"
        />
        <datalist id={listId}>
          {offered.map((s) => (
            <option key={s.value} value={s.value} />
          ))}
        </datalist>
        <button
          onClick={() => add(input)}
          className="flex items-center rounded bg-blue-600 px-2 text-white hover:bg-blue-500"
          aria-label={`Add to ${title}`}
        >
          <Plus size={12} />
        </button>
      </div>
      {help && (
        <div>
          <button
            onClick={() => setShowHelp(!showHelp)}
            className="flex items-center gap-1 text-blue-400 hover:text-blue-300"
          >
            <Info size={12} />
            Syntax help
          </button>
          {showHelp && <div className="mt-2 rounded bg-gray-600 p-2">{help}</div>}
        </div>
      )}
      {offered.length > 0 && (
        <div>
          <div className="mb-1 font-medium text-gray-300">Suggestions</div>
          <div className="flex max-h-40 flex-wrap gap-1 overflow-y-auto">
            {offered.map((s) => (
              <button
                key={s.value}
                title={s.hint}
                onClick={() => add(s.value)}
                className={`rounded-full px-2 py-1 ${theme.item} ${theme.hover}`}
              >
                {s.value}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export function FilterHelp() {
  return (
    <div className="space-y-1 text-gray-200">
      <p className="font-medium">
        Format: <u>field:operator:value</u>
      </p>
      <p>in, not_in: agent:in:create,remake</p>
      <p>range: latency_ms:range:1000:5000, latency_ms:range:1000:, latency_ms:range::5000</p>
      <p>time: time_server:range:(2026-12-01T00:00):</p>
      <p>a field alone: the entries that have it, such as user_id</p>
    </div>
  );
}

export function SliceHelp({ what }: { what: string }) {
  return (
    <div className="space-y-1 text-gray-200">
      <p>A field: one {what} per value, such as agent</p>
      <p>A condition: one {what} for the entries that match it and one for the rest, such as latency_ms:range:5000:</p>
    </div>
  );
}

// Quick filters on the entity's time field, from a time back to now.
const TIME_FILTERS = [
  { label: "last day", hours: 24 },
  { label: "last week", hours: 24 * 7 },
  { label: "last month", hours: 24 * 30 },
  { label: "last year", hours: 24 * 365 },
];

export function TimeFilters({
  timeField,
  filters,
  onChange,
}: {
  timeField: string;
  filters: string[];
  onChange: (filters: string[]) => void;
}) {
  const choose = (hours: number) => {
    const since = new Date(Date.now() - hours * 3_600_000).toISOString().slice(0, 16);
    const others = filters.filter((f) => !f.startsWith(`${timeField}:range:(`));
    onChange([...others, `${timeField}:range:(${since}):`]);
  };
  return (
    <div>
      <div className="mb-1 font-medium text-gray-300">Time</div>
      <div className="flex flex-wrap gap-1">
        {TIME_FILTERS.map(({ label, hours }) => (
          <button
            key={label}
            onClick={() => choose(hours)}
            className="rounded-full bg-blue-950 px-2 py-1 hover:bg-blue-800"
          >
            {label}
          </button>
        ))}
      </div>
    </div>
  );
}
