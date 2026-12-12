"use client";

import { useCallback, useEffect, useState } from "react";

import { getJson } from "./api";

export type Loaded<T> = {
  data: T | null;
  error: string | null;
  loading: boolean;
};

// Reads a backend path, and again every refreshSeconds when given.
export function useBackend<T>(path: string, refreshSeconds?: number): Loaded<T> {
  const [state, setState] = useState<Loaded<T>>({ data: null, error: null, loading: true });

  const load = useCallback(async () => {
    try {
      const data = await getJson<T>(path);
      setState({ data, error: null, loading: false });
    } catch (error) {
      setState((previous) => ({
        data: previous.data,
        error: error instanceof Error ? error.message : String(error),
        loading: false,
      }));
    }
  }, [path]);

  useEffect(() => {
    void load();
    if (!refreshSeconds) {
      return;
    }
    const timer = setInterval(() => void load(), refreshSeconds * 1000);
    return () => clearInterval(timer);
  }, [load, refreshSeconds]);

  return state;
}
