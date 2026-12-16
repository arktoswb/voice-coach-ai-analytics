"use client";

import { Dialog } from "../Dialog";

export function JsonPopup({ title, value, onClose }: { title: string; value: unknown; onClose: () => void }) {
  return (
    <Dialog title={title} onClose={onClose}>
      <pre className="overflow-auto rounded bg-gray-50 p-3 text-[11px]">{JSON.stringify(value, null, 2)}</pre>
    </Dialog>
  );
}

// Long text, such as a prompt or a message history, wrapped.
export function TextPopup({ title, text, onClose }: { title: string; text: string; onClose: () => void }) {
  return (
    <Dialog title={title} onClose={onClose}>
      <pre className="overflow-auto rounded bg-gray-50 p-3 text-[11px] whitespace-pre-wrap">{text}</pre>
    </Dialog>
  );
}
