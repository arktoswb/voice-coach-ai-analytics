"use client";

import { X } from "lucide-react";
import { useEffect, useId, useRef } from "react";

// A modal dialog, on the browser's own <dialog>: opened with showModal(), it
// makes the page behind it inert, so focus and Tab stay inside, closes on
// Escape, and is announced by its title. Focus moves into it on open, and
// back to where it was on close. A click on the backdrop closes it too,
// unless closeOnBackdrop is false, as for a form a stray click would lose.
export function Dialog({
  title,
  onClose,
  className = "max-w-4xl",
  closeOnBackdrop = true,
  children,
}: {
  title: string;
  onClose: () => void;
  // The panel's width.
  className?: string;
  closeOnBackdrop?: boolean;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialog?.showModal();
    return () => {
      dialog?.close();
      opener?.focus();
    };
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      // Escape: close through the owner, which unmounts the dialog.
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      // The dialog itself is the target only outside its panel: the backdrop.
      onClick={(event) => closeOnBackdrop && event.target === ref.current && onClose()}
      className={`m-auto max-h-[90vh] w-[95vw] overflow-hidden rounded-lg bg-white p-0 text-gray-900 backdrop:bg-black/50 ${className}`}
    >
      <div className="custom-scrollbar max-h-[90vh] overflow-auto p-6">
        <div className="mb-4 flex items-center justify-between gap-2">
          <h3 id={titleId} className="text-lg font-semibold break-all">
            {title}
          </h3>
          <button onClick={onClose} className="rounded p-1 text-gray-500 hover:bg-gray-100 hover:text-gray-700" aria-label="Close">
            <X size={16} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}
