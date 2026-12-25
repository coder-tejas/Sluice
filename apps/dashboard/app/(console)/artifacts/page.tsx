import { Suspense } from "react";
import { ArtifactsView } from "@/components/artifacts/artifacts-view";
import { Skeleton } from "@/components/ui/skeleton";
export default function ArtifactsPage() {
  return <Suspense fallback={<div className="space-y-4"><Skeleton className="h-12 w-64" /><Skeleton className="h-24 w-full" /></div>}><ArtifactsView /></Suspense>;
}
