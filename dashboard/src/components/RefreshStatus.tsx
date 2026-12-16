"use client";

import { RefreshCw } from "lucide-react";

import { formatAgo, formatTime } from "@/lib/format";
import { useFeed } from "@/lib/useFeed";

// How fresh the data is, from the last pull that read the feed to its end,
// and a button that pulls now, then reloads the view.
export function RefreshStatus() {
  const { feed, refresh, refreshing, error, now } = useFeed();
  const lastPull = feed?.last_pull_at;
  const problem = error ?? feed?.last_error;
  return (
    <div className="flex items-center gap-2 text-xs text-gray-600">
      <div className="text-right leading-tight">
        <div title={lastPull ? formatTime(lastPull) : undefined}>
          {lastPull ? `Data refreshed ${formatAgo(lastPull, now)}` : "Data not pulled yet"}
        </div>
        {problem && (
          <div className="max-w-64 truncate text-red-600" title={problem}>
            Last pull failed: {problem}
          </div>
        )}
      </div>
      <button
        onClick={() => void refresh()}
        disabled={refreshing}
        title="Pull the service's changes now, then reload this view"
        className="inline-flex items-center gap-1.5 rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-gray-700 hover:bg-gray-50 disabled:opacity-60"
      >
        <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} />
        {refreshing ? "Refreshing" : "Refresh"}
      </button>
    </div>
  );
}
