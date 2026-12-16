"use client";

import { RotateCcw } from "lucide-react";

// Back to the view as configured: its filters, graphs, slices, groups,
// columns, sorting and days.
export function ResetButton({ onReset }: { onReset: () => void }) {
  return (
    <button
      onClick={onReset}
      title="Drop your changes to this view: back to its configured filters, graphs, slices, groups, columns, sorting and days"
      className="inline-flex items-center gap-1.5 rounded-md border border-gray-300 bg-white px-2.5 py-1.5 text-xs whitespace-nowrap text-gray-700 hover:bg-gray-50"
    >
      <RotateCcw size={14} />
      Reset view
    </button>
  );
}
