import { AlertTriangle, CheckCircle2, Circle, Clock3, Loader2, MinusCircle, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { titleCase } from "@/lib/utils";

const statusMap: Record<string, { variant: "success" | "warning" | "danger" | "info" | "outline"; icon: typeof Circle; label?: string }> = {
  ready: { variant: "success", icon: CheckCircle2 },
  success: { variant: "success", icon: CheckCircle2 },
  active: { variant: "success", icon: CheckCircle2 },
  healthy: { variant: "success", icon: CheckCircle2 },
  complete: { variant: "success", icon: CheckCircle2 },
  starting: { variant: "info", icon: Loader2 },
  uploading: { variant: "info", icon: Loader2 },
  verifying: { variant: "warning", icon: Loader2 },
  pending: { variant: "warning", icon: Clock3 },
  stopping: { variant: "warning", icon: Loader2 },
  stopped: { variant: "outline", icon: MinusCircle },
  failed: { variant: "danger", icon: XCircle },
  error: { variant: "danger", icon: XCircle },
  revoked: { variant: "outline", icon: XCircle },
  timeout: { variant: "warning", icon: Clock3 },
  upstream_error: { variant: "danger", icon: AlertTriangle },
  internal_error: { variant: "danger", icon: AlertTriangle },
  client_disconnect: { variant: "warning", icon: MinusCircle },
  unavailable: { variant: "outline", icon: Circle },
  incomplete: { variant: "warning", icon: AlertTriangle },
  deleting: { variant: "warning", icon: Loader2 },
  expired: { variant: "outline", icon: Clock3 },
};

export function StatusBadge({ status, label, className }: { status: string; label?: string; className?: string }) {
  const config = statusMap[status] ?? { variant: "outline" as const, icon: Circle };
  const Icon = config.icon;
  const spinning = ["starting", "uploading", "verifying", "stopping", "deleting"].includes(status);
  return (
    <Badge variant={config.variant} className={className}>
      <Icon className={`size-3 ${spinning ? "animate-spin" : ""}`} aria-hidden />
      <span>{label ?? config.label ?? titleCase(status)}</span>
    </Badge>
  );
}
