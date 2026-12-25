"use client";
import dynamic from "next/dynamic";
import { Skeleton } from "@/components/ui/skeleton";
const loading = () => <Skeleton className="h-[220px] w-full" />;
export const RequestsChart = dynamic(() => import("@/components/charts/usage-charts").then((module) => module.RequestsChart), { ssr: false, loading });
export const LatencyChart = dynamic(() => import("@/components/charts/usage-charts").then((module) => module.LatencyChart), { ssr: false, loading });
export const TokenChart = dynamic(() => import("@/components/charts/usage-charts").then((module) => module.TokenChart), { ssr: false, loading });
export const OutcomeChart = dynamic(() => import("@/components/observability/outcome-chart").then((module) => module.OutcomeChart), { ssr: false, loading });
