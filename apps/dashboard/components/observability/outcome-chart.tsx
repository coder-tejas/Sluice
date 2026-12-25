"use client";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ChartTooltip } from "@/components/charts/chart-tooltip";
const axis = { stroke: "hsl(var(--muted-foreground))", fontSize: 10, tickLine: false, axisLine: false };
export function OutcomeChart({ data }: { data: Array<{ outcome: string; count: number }> }) {
  return <ResponsiveContainer width="100%" height={220}><BarChart data={data} layout="vertical" margin={{ top: 4, right: 16, left: 20, bottom: 0 }}><CartesianGrid stroke="hsl(var(--border))" strokeDasharray="3 3" horizontal={false} /><XAxis type="number" {...axis} allowDecimals={false} /><YAxis type="category" dataKey="outcome" {...axis} width={90} /><Tooltip content={(props) => <ChartTooltip {...props} />} cursor={{ fill: "hsl(var(--muted) / .4)" }} /><Bar dataKey="count" name="Requests" fill="hsl(var(--primary))" radius={[0, 2, 2, 0]} /></BarChart></ResponsiveContainer>;
}
