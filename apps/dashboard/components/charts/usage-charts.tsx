"use client";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartTooltip } from "@/components/charts/chart-tooltip";
import type { Bucket } from "@/lib/format";
import { formatNumber } from "@/lib/utils";

const axis = { stroke: "hsl(var(--muted-foreground))", fontSize: 10, tickLine: false, axisLine: false };
const grid = { stroke: "hsl(var(--border))", strokeDasharray: "3 3", vertical: false };

export function RequestsChart({ data }: { data: Bucket[] }) {
  return <ResponsiveContainer width="100%" height={220}><BarChart data={data} margin={{ top: 8, right: 4, left: -20, bottom: 0 }} barGap={1}><CartesianGrid {...grid} /><XAxis dataKey="label" {...axis} /><YAxis {...axis} allowDecimals={false} /><Tooltip content={(props) => <ChartTooltip {...props} />} cursor={{ fill: "hsl(var(--muted) / .4)" }} /><Bar dataKey="successes" name="Successful" stackId="a" fill="hsl(var(--primary))" radius={[2, 2, 0, 0]} /><Bar dataKey="failures" name="Failed" stackId="a" fill="hsl(var(--destructive))" radius={[2, 2, 0, 0]} /></BarChart></ResponsiveContainer>;
}
export function LatencyChart({ data }: { data: Bucket[] }) {
  return <ResponsiveContainer width="100%" height={220}><LineChart data={data} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}><CartesianGrid {...grid} /><XAxis dataKey="label" {...axis} /><YAxis {...axis} width={48} tickFormatter={(value) => `${value}ms`} /><Tooltip content={(props) => <ChartTooltip {...props} formatValue={(value) => `${formatNumber(value)} ms`} />} /><Line dataKey="p50" name="P50" stroke="hsl(var(--primary))" strokeWidth={1.8} dot={false} /><Line dataKey="p95" name="P95" stroke="hsl(var(--warning))" strokeWidth={1.5} dot={false} /><Line dataKey="p99" name="P99" stroke="hsl(var(--destructive))" strokeWidth={1.2} strokeDasharray="4 3" dot={false} /></LineChart></ResponsiveContainer>;
}
export function TokenChart({ data }: { data: Bucket[] }) {
  return <ResponsiveContainer width="100%" height={200}><AreaChart data={data} margin={{ top: 8, right: 4, left: -20, bottom: 0 }}><defs><linearGradient id="tokenFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="hsl(var(--primary))" stopOpacity={0.28} /><stop offset="100%" stopColor="hsl(var(--primary))" stopOpacity={0.02} /></linearGradient></defs><CartesianGrid {...grid} /><XAxis dataKey="label" {...axis} /><YAxis {...axis} /><Tooltip content={(props) => <ChartTooltip {...props} formatValue={(value) => formatNumber(value)} />} /><Area type="monotone" dataKey="tokens" name="Tokens" stroke="hsl(var(--primary))" strokeWidth={1.8} fill="url(#tokenFill)" /></AreaChart></ResponsiveContainer>;
}
