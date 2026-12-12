"use client";

import { useParams } from "next/navigation";

import { OpenFirstView } from "@/components/OpenFirstView";

export default function DashboardPage() {
  const { dashboard } = useParams<{ dashboard: string }>();
  return <OpenFirstView dashboardId={dashboard} />;
}
