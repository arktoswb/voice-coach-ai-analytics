"use client";

import { X } from "lucide-react";
import { useEffect } from "react";

export function JsonPopup({ title, value, onClose }: { title: string; value: unknown; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50" onClick={onClose}>
      <div
        className="custom-scrollbar max-h-[80vh] w-[95vw] max-w-4xl overflow-auto rounded-lg bg-white p-4 sm:w-[80vw]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-sm font-semibold">{title}</h3>
          <button onClick={onClose} className="text-gray-500 hover:text-gray-700" aria-label="Close">
            <X size={16} />
          </button>
        </div>
        <pre className="overflow-auto rounded bg-gray-50 p-3 text-[11px]">{JSON.stringify(value, null, 2)}</pre>
      </div>
    </div>
  );
}
