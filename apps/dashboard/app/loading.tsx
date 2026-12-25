import { Skeleton } from "@/components/ui/skeleton";
export default function Loading() { return <div className="space-y-4 p-6"><Skeleton className="h-8 w-56" /><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{Array.from({ length: 4 }).map((_, index) => <Skeleton key={index} className="h-24 w-full" />)}</div><Skeleton className="h-72 w-full" /></div>; }
