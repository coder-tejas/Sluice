import { notFound } from "next/navigation";
import { DeploymentDetail } from "@/components/deployments/deployment-detail";
export default async function DeploymentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const deploymentId = Number(id);
  if (!Number.isInteger(deploymentId) || deploymentId <= 0) notFound();
  return <DeploymentDetail id={deploymentId} />;
}
