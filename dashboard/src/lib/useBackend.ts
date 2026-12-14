"use client";

import { useEffect, useState } from "react";

import { getJson } from "./api";

export type Loaded<T> = {
  data: T | null;
  error: string | null;
  loading: boolean;
};

type State<T> = Loaded<T> & { path: string };

// Reads a backend path, and again every refreshSeconds when given.
//
// Only the latest request for the current path may set the result: when the
// path changes, or a refresh starts before the last one answered, earlier
// requests are aborted and their answers ignored. Data of another path is
// never returned.
export function useBackend<T>(path: string, refreshSeconds?: number): Loaded<T> {
  const [state, setState] = useState<State<T>>({ path, data: null, error: null, loading: true });

  useEffect(() => {
    let current: AbortController | null = null;

    const load = async () => {
      current?.abort();
      const controller = new AbortController();
      current = controller;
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
    const timer = refreshSeconds ? setInterval(() => void load(), refreshSeconds * 1000) : undefined;
    return () => {
      current?.abort();
      clearInterval(timer);
    };
  }, [path, refreshSeconds]);

  if (state.path !== path) {
    return { data: null, error: null, loading: true };
  }
  return { data: state.data, error: state.error, loading: state.loading };
}
