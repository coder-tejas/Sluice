"use client";
import { useMemo, useState } from "react";
import Link from "next/link";
import { flexRender, getCoreRowModel, getFilteredRowModel, getPaginationRowModel, getSortedRowModel, useReactTable, type ColumnDef, type SortingState } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronsUpDown, Search } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Model } from "@/lib/types";
import { formatDate } from "@/lib/utils";

export function ModelsTable({ models }: { models: Model[] }) {
  const [sorting, setSorting] = useState<SortingState>([{ id: "created_at", desc: true }]);
  const [filter, setFilter] = useState("");
  const columns = useMemo<ColumnDef<Model>[]>(() => [
    { accessorKey: "name", header: "Model", cell: ({ row }) => <Link href={`/models/${row.original.slug}`} className="group block min-w-[180px]"><div className="font-medium group-hover:text-primary">{row.original.name}</div><div className="mono mt-0.5 text-[10px] text-muted-foreground">{row.original.slug}</div></Link> },
    { accessorKey: "model_type", header: "Type", cell: ({ getValue }) => <Badge variant="outline">{String(getValue())}</Badge> },
    { accessorKey: "task", header: "Task", cell: ({ getValue }) => <span className="text-xs text-muted-foreground">{String(getValue())}</span> },
    { accessorKey: "description", header: "Description", enableSorting: false, cell: ({ getValue }) => <span className="line-clamp-1 max-w-[320px] text-xs text-muted-foreground">{(getValue() as string | null) || "—"}</span> },
    { accessorKey: "created_at", header: "Registered", cell: ({ getValue }) => <span className="whitespace-nowrap text-xs text-muted-foreground">{formatDate(getValue() as string)}</span> },
  ], []);
  const table = useReactTable({ data: models, columns, state: { sorting, globalFilter: filter }, onSortingChange: setSorting, onGlobalFilterChange: setFilter, getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(), getFilteredRowModel: getFilteredRowModel(), getPaginationRowModel: getPaginationRowModel(), initialState: { pagination: { pageSize: 15 } } });
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-3">
        <div className="relative w-full max-w-xs"><Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" /><Input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter models…" className="h-8 pl-8 text-xs" aria-label="Filter models" /></div>
        <div className="text-2xs text-muted-foreground">{table.getFilteredRowModel().rows.length} of {models.length}</div>
      </div>
      <div className="overflow-hidden rounded-lg border bg-card">
        <Table><TableHeader>{table.getHeaderGroups().map((group) => <TableRow key={group.id}>{group.headers.map((header) => <TableHead key={header.id}><button className="inline-flex items-center gap-1 hover:text-foreground" onClick={header.column.getToggleSortingHandler()} disabled={!header.column.getCanSort()}>{flexRender(header.column.columnDef.header, header.getContext())}{header.column.getCanSort() ? (header.column.getIsSorted() === "asc" ? <ArrowUp className="size-3" /> : header.column.getIsSorted() === "desc" ? <ArrowDown className="size-3" /> : <ChevronsUpDown className="size-3 opacity-40" />) : null}</button></TableHead>)}</TableRow>)}</TableHeader>
          <TableBody>{table.getRowModel().rows.length ? table.getRowModel().rows.map((row) => <TableRow key={row.id}>{row.getVisibleCells().map((cell) => <TableCell key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</TableCell>)}</TableRow>) : <TableRow><TableCell colSpan={columns.length} className="h-28 text-center text-xs text-muted-foreground">No models match this filter.</TableCell></TableRow>}</TableBody></Table>
      </div>
      <div className="flex items-center justify-between"><div className="text-2xs text-muted-foreground">Page {table.getState().pagination.pageIndex + 1} of {Math.max(1, table.getPageCount())}</div><div className="flex gap-1"><Button variant="outline" size="sm" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}>Previous</Button><Button variant="outline" size="sm" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}>Next</Button></div></div>
    </div>
  );
}
