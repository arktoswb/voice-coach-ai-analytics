"use client";

import { useEffect, useState } from "react";

import { getJson } from "./api";

export type Loaded<T> = {
  data: T | null;
  error: string | null;
  loading: boolean;
};

type State<T> = Loaded<T> & { path: string };

// Reads a backend path, and again whenever version changes, such as the
// data version from GET /feed, for an answer computed from the analytics
// data. A version of null waits for the first one. While it reloads, the
// path's last answer stays.
//
// Only the latest request for the current path may set the result: when the
// path or the version changes before the last request answered, it is
// aborted and its answer ignored. Data of another path is never returned.
export function useBackend<T>(path: string, version?: string | null): Loaded<T> {
  const [state, setState] = useState<State<T>>({ path, data: null, error: null, loading: true });

  useEffect(() => {
    if (version === null) {
      return;
    }
    const controller = new AbortController();

    const load = async () => {
      try {
        const data = await getJson<T>(path, controller.signal);
        if (!controller.signal.aborted) {
          setState({ path, data, error: null, loading: false });
        }
      } catch (error) {
        if (controller.signal.aborted) {
          return;
        }
        const message = error instanceof Error ? error.message : String(error);
        // A failed refresh keeps the data this path already has.
        setState((previous) => ({
          path,
          data: previous.path === path ? previous.data : null,
          error: message,
          loading: false,
        }));
      }
    };

    void load();
    return () => controller.abort();
  }, [path, version]);

  if (state.path !== path) {
    return { data: null, error: null, loading: true };
  }
  return { data: state.data, error: state.error, loading: state.loading };
}
