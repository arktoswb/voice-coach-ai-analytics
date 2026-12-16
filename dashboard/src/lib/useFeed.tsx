"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

import { getJson, postJson, type FeedResponse, type PullResponse } from "./api";
import { useDashboards } from "./useDashboards";

type FeedContextValue = {
  feed: FeedResponse | null;
  // Changes whenever the analytics data does; views reload on a change.
  dataVersion: string | null;
  // Pull the feed now, then reload the view.
  refresh: () => Promise<void>;
  refreshing: boolean;
  error: string | null;
  // The time now, updated every poll, for "N minutes ago".
  now: number;
};

const FeedContext = createContext<FeedContextValue | null>(null);

// Reads GET /feed every feed_poll_seconds, from configs/system/dashboard_server.json.
export function FeedProvider({ children }: { children: React.ReactNode }) {
  const { data: dashboards } = useDashboards();
  const [feed, setFeed] = useState<FeedResponse | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  // A version bumped by the refresh button, so a view reloads even when the
  // pull changed nothing.
  const [refreshCount, setRefreshCount] = useState(0);
  const pollSeconds = dashboards?.feed_poll_seconds;
  const mounted = useRef(true);

  const load = useCallback(async () => {
    try {
      const found = await getJson<FeedResponse>("/feed");
      if (mounted.current) {
        setFeed(found);
        setError(null);
      }
    } catch (failure) {
      if (mounted.current) {
        setError(failure instanceof Error ? failure.message : String(failure));
      }
    }
    if (mounted.current) {
      setNow(Date.now());
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    void load();
    if (!pollSeconds) {
      return;
    }
    const timer = setInterval(() => void load(), pollSeconds * 1000);
    return () => {
      mounted.current = false;
      clearInterval(timer);
    };
  }, [load, pollSeconds]);

  const refresh = useCallback(async () => {
    setRefreshing(true);
    try {
      const result = await postJson<PullResponse>("/feed/pull", {});
      setError(result.error);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
    }
    await load();
    setRefreshCount((count) => count + 1);
    setRefreshing(false);
  }, [load]);

  const dataVersion = feed ? `${feed.data_version}/${refreshCount}` : null;
  return (
    <FeedContext.Provider value={{ feed, dataVersion, refresh, refreshing, error, now }}>
      {children}
    </FeedContext.Provider>
  );
}

export function useFeed(): FeedContextValue {
  const found = useContext(FeedContext);
  if (!found) {
    throw new Error("useFeed needs a FeedProvider");
  }
  return found;
}
