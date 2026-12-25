import Link from "next/link";
import { Button } from "@/components/ui/button";
export default function NotFound() {
  return <div className="grid min-h-screen place-items-center p-6"><div className="text-center"><div className="mono text-2xs uppercase tracking-[0.2em] text-muted-foreground">404 · Not found</div><h1 className="mt-3 text-2xl font-semibold">This resource does not exist.</h1><p className="mt-2 text-sm text-muted-foreground">The page may have moved, or the registry object was deleted.</p><Button asChild className="mt-5"><Link href="/">Return to overview</Link></Button></div></div>;
}
