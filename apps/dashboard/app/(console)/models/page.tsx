"use client";
import { Boxes } from "lucide-react";
import { PageHeader } from "@/components/shared/page-header";
import { EmptyState } from "@/components/shared/empty-state";
import { ErrorState } from "@/components/shared/error-state";
import { Skeleton } from "@/components/ui/skeleton";
import { ModelForm } from "@/components/models/model-form";
import { ModelsTable } from "@/components/models/models-table";
import { useModels } from "@/lib/api/hooks";
export default function ModelsPage() {
  const models = useModels();
  return (
    <div className="space-y-6">
      <PageHeader eyebrow="Platform" title="Models" description="Every registered model and its immutable versions. Models become deployable only through a verified artifact-backed version." actions={<ModelForm />} />
      {models.isError ? <ErrorState error={models.error} onRetry={() => models.refetch()} /> : models.isLoading ? <div className="space-y-2"><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" /><Skeleton className="h-10 w-full" /></div> : models.data?.length ? <ModelsTable models={models.data} /> : <EmptyState icon={Boxes} title="No models registered" description="Register a model to create its registry entry. Add a version with a verified artifact before creating a deployment." action={<ModelForm />} />}
    </div>
  );
}
