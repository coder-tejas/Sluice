import { PlannedModule } from "@/components/shared/planned-module";
import { plannedModuleMeta } from "@/lib/navigation";
export default function Page() {
  const meta = plannedModuleMeta["/evaluations"];
  return <PlannedModule {...meta} />;
}
