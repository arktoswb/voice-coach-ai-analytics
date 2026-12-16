"use client";

import { Suspense } from "react";

import { DashboardsProvider } from "@/lib/useDashboards";
import { FeedProvider } from "@/lib/useFeed";

// What every page shares: the menu from the backend, and how fresh the data
// is. Pages read their state from the URL's query, which needs Suspense.
export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <DashboardsProvider>
      <FeedProvider>
        <Suspense>{children}</Suspense>
      </FeedProvider>
    </DashboardsProvider>
  );
}
