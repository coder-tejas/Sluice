"use client";
import { useCallback, useMemo, useState } from "react";
import { flexRender, getCoreRowModel, getFilteredRowModel, getPaginationRowModel, getSortedRowModel, useReactTable, type ColumnDef, type SortingState } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronsUpDown, Download, Search, Trash2 } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { StatusBadge } from "@/components/shared/status-badge";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { apiFetch, errorMessageOf } from "@/lib/api/client";
import { queryKeys } from "@/lib/api/hooks";
import type { Artifact, ArtifactDownload } from "@/lib/types";
import { formatBytes, formatDate, truncateMiddle } from "@/lib/utils";

export function ArtifactsTable({ artifacts, onOpen }: { artifacts: Artifact[]; onOpen: (artifact: Artifact) => void }) {
  const [sorting, setSorting] = useState<SortingState>([{ id: "created_at", desc: true }]);
  const [filter, setFilter] = useState("");
  const [status, setStatus] = useState("all");
  const [downloading, setDownloading] = useState<number | null>(null);
  const queryClient = useQueryClient();
  const filtered = useMemo(() => status === "all" ? artifacts : artifacts.filter((artifact) => artifact.status === status), [artifacts, status]);
  const download = useCallback(async function download(artifact: Artifact) {
    setDownloading(artifact.id);
    try {
      const result = await apiFetch<ArtifactDownload>(`/v1/artifacts/${artifact.id}/download`);
      const urls = result.files.map((file) => (file as { url?: string }).url).filter(Boolean) as string[];
      if (!urls.length) throw new Error("No download URL was returned");
      urls.forEach((url) => window.open(url, "_blank", "noopener,noreferrer"));
      toast.success("Download authorization issued", { description: `Signed URLs expire in ${Math.round(result.expires_in / 60)} minutes.` });
    } catch (error) { toast.error("Download failed", { description: errorMessageOf(error) }); }
    finally { setDownloading(null); }
  }, []);
  const remove = useCallback(async function remove(artifact: Artifact) {
    try {
      await apiFetch<void>(`/v1/artifacts/${artifact.id}`, { method: "DELETE" });
      await queryClient.invalidateQueries({ queryKey: queryKeys.artifacts });
      toast.success("Artifact deleted");
    } catch (error) { toast.error("Could not delete artifact", { description: errorMessageOf(error) }); }
  }, [queryClient]);
  const columns = useMemo<ColumnDef<Artifact>[]>(() => [
    { accessorKey: "name", header: "Artifact", cell: ({ row }) => <button onClick={() => onOpen(row.original)} className="group block min-w-[180px] text-left"><div className="font-medium group-hover:text-primary">{row.original.name}</div><div className="mono mt-0.5 text-[10px] text-muted-foreground">#{row.original.id} · {row.original.kind}</div></button> },
    { accessorKey: "status", header: "Status", cell: ({ getValue }) => <StatusBadge status={String(getValue())} /> },
    { accessorKey: "artifact_format", header: "Format", cell: ({ getValue }) => <Badge variant="secondary">{String(getValue())}</Badge> },
    { accessorKey: "size_bytes", header: "Size", cell: ({ getValue }) => <span className="whitespace-nowrap text-xs">{formatBytes(getValue() as number)}</span> },
    { accessorKey: "sha256", header: "SHA-256", enableSorting: false, cell: ({ getValue }) => { const value = getValue() as string | null; return <span className="mono text-[10px] text-muted-foreground" title={value ?? undefined}>{value ? truncateMiddle(value, 14, 6) : "—"}</span>; } },
    { accessorKey: "created_at", header: "Created", cell: ({ getValue }) => <span className="whitespace-nowrap text-xs text-muted-foreground">{formatDate(getValue() as string)}</span> },
    { id: "actions", header: "", enableSorting: false, cell: ({ row }) => <div className="flex justify-end gap-1"><Button variant="ghost" size="icon-sm" onClick={() => download(row.original)} loading={downloading === row.original.id} disabled={row.original.status !== "ready"} aria-label={`Download ${row.original.name}`}><Download /></Button><ConfirmDialog trigger={<Button variant="ghost" size="icon-sm" aria-label={`Delete ${row.original.name}`}><Trash2 /></Button>} title="Delete this artifact?" description="Deletion is blocked while a model version references this artifact. Objects are removed from storage." confirmLabel="Delete artifact" destructive onConfirm={() => remove(row.original)} /></div> },
  ], [downloading, onOpen, download, remove]);
  const table = useReactTable({ data: filtered, columns, state: { sorting, globalFilter: filter }, onSortingChange: setSorting, onGlobalFilterChange: setFilter, getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(), getFilteredRowModel: getFilteredRowModel(), getPaginationRowModel: getPaginationRowModel(), initialState: { pagination: { pageSize: 12 } } });
  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-1 items-center gap-2"><div className="relative w-full max-w-xs"><Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" /><Input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="Filter artifacts…" className="h-8 pl-8 text-xs" aria-label="Filter artifacts" /></div><Select value={status} onValueChange={setStatus}><SelectTrigger className="h-8 w-[142px] text-xs"><SelectValue /></SelectTrigger><SelectContent><SelectItem value="all">All statuses</SelectItem><SelectItem value="ready">Ready</SelectItem><SelectItem value="uploading">Uploading</SelectItem><SelectItem value="verifying">Verifying</SelectItem><SelectItem value="failed">Failed</SelectItem><SelectItem value="pending">Pending</SelectItem><SelectItem value="deleting">Deleting</SelectItem></SelectContent></Select></div>
        <div className="text-2xs text-muted-foreground">{table.getFilteredRowModel().rows.length} artifacts</div>
      </div>
      <div className="overflow-hidden rounded-lg border bg-card"><Table><TableHeader>{table.getHeaderGroups().map((group) => <TableRow key={group.id}>{group.headers.map((header) => <TableHead key={header.id}><button className="inline-flex items-center gap-1 hover:text-foreground" onClick={header.column.getToggleSortingHandler()} disabled={!header.column.getCanSort()}>{flexRender(header.column.columnDef.header, header.getContext())}{header.column.getCanSort() ? (header.column.getIsSorted() === "asc" ? <ArrowUp className="size-3" /> : header.column.getIsSorted() === "desc" ? <ArrowDown className="size-3" /> : <ChevronsUpDown className="size-3 opacity-40" />) : null}</button></TableHead>)}</TableRow>)}</TableHeader><TableBody>{table.getRowModel().rows.length ? table.getRowModel().rows.map((row) => <TableRow key={row.id}>{row.getVisibleCells().map((cell) => <TableCell key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</TableCell>)}</TableRow>) : <TableRow><TableCell colSpan={columns.length} className="h-28 text-center text-xs text-muted-foreground">No artifacts match these filters.</TableCell></TableRow>}</TableBody></Table></div>
      <div className="flex items-center justify-between"><div className="text-2xs text-muted-foreground">Page {table.getState().pagination.pageIndex + 1} of {Math.max(1, table.getPageCount())}</div><div className="flex gap-1"><Button variant="outline" size="sm" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()}>Previous</Button><Button variant="outline" size="sm" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()}>Next</Button></div></div>
    </div>
  );
}
