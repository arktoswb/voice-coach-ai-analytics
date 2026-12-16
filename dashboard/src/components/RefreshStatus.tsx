"use client";

import { RefreshCw } from "lucide-react";

import { formatAgo, formatTime } from "@/lib/format";
import { useFeed } from "@/lib/useFeed";

// How fresh the data is: when the last pull read the feed to its end, and
// why the last pull failed, if it did. One line each, cut short when narrow.
export function Freshness({ className = "" }: { className?: string }) {
  const { feed, error, now } = useFeed();
  const lastPull = feed?.last_pull_at;
  const problem = error ?? feed?.last_error;
  return (
    <div className={`min-w-0 text-xs leading-tight text-gray-600 ${className}`}>
      <div className="truncate" title={lastPull ? formatTime(lastPull) : undefined}>
        {/* Narrow, shorter, so how long ago still fits. */}
        <span className="lg:hidden">{lastPull ? `Refreshed ${formatAgo(lastPull, now, true)}` : "Not pulled yet"}</span>
        <span className="hidden lg:inline">
          {lastPull ? `Data refreshed ${formatAgo(lastPull, now)}` : "Data not pulled yet"}
        </span>
      </div>
      {problem && (
        <div className="truncate text-red-600 lg:max-w-64" title={problem}>
          Last pull failed: {problem}
        </div>
      )}
    </div>
  );
}

// Pulls the service's changes now, then reloads the view.
export function RefreshButton({ className = "" }: { className?: string }) {
  const { refresh, refreshing } = useFeed();
  return (
    <button
      onClick={() => void refresh()}
      disabled={refreshing}
      title="Pull the service's changes now, then reload this view"
      className={`inline-flex shrink-0 items-center gap-1.5 rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs whitespace-nowrap text-gray-700 hover:bg-gray-50 disabled:opacity-60 ${className}`}
    >
      <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />
      {refreshing ? "Refreshing" : "Refresh"}
    </button>
  );
}
