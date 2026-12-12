"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import type { DashboardsResponse } from "@/lib/api";
import { useBackend } from "@/lib/useBackend";

// No page of its own: opens the first dashboard in the menu.
export default function Home() {
  const router = useRouter();
  const { data, error } = useBackend<DashboardsResponse>("/dashboards");
  const first = data?.dashboards[0];

  useEffect(() => {
    if (first) {
      router.replace(`/dashboards/${first.id}`);
    }
  }, [first, router]);

  return error ? <p className="text-sm text-rose-700">{error}</p> : null;
}
