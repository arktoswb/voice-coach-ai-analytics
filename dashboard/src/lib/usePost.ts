"use client";

import { useEffect, useState } from "react";

import { postJson } from "./api";

// POSTs body to path again whenever the body or the data version changes.
// The last answer stays shown while the next one loads; only the latest
// request may set the result.
export function usePost<T>(
  path: string,
  body: unknown,
  dataVersion: string | null,
): { data: T | null; error: string | null; loading: boolean } {
  const key = JSON.stringify([path, body]);
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>({
    data: null,
    error: null,
    loading: true,
  });

  useEffect(() => {
    if (dataVersion === null) {
      return;
    }
    const controller = new AbortController();
    setState((previous) => ({ ...previous, loading: true }));
    postJson<T>(path, body, controller.signal)
      .then((data) => setState({ data, error: null, loading: false }))
      .catch((error: unknown) => {
        if (!controller.signal.aborted) {
          const message = error instanceof Error ? error.message : String(error);
          setState((previous) => ({ ...previous, error: message, loading: false }));
        }
      });
    return () => controller.abort();
    // key stands for path and body.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, dataVersion]);

  return state;
}
