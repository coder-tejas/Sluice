"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronRight } from "lucide-react";
import { pageTitles } from "@/lib/navigation";
import { titleCase } from "@/lib/utils";
export function Breadcrumbs() {
  const pathname = usePathname();
  const segments = pathname.split("/").filter(Boolean);
  const crumbs = segments.map((segment, index) => {
    const href = `/${segments.slice(0, index + 1).join("/")}`;
    return { href, label: pageTitles[href] ?? titleCase(decodeURIComponent(segment)) };
  });
  return (
    <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1 text-xs">
      <Link href="/" className="shrink-0 text-muted-foreground transition-colors hover:text-foreground">Sluice</Link>
      {crumbs.map((crumb, index) => (
        <span key={crumb.href} className="flex min-w-0 items-center gap-1">
          <ChevronRight className="size-3 shrink-0 text-muted-foreground/50" aria-hidden />
          {index === crumbs.length - 1 ? <span className="truncate font-medium" aria-current="page">{crumb.label}</span> : <Link href={crumb.href} className="truncate text-muted-foreground hover:text-foreground">{crumb.label}</Link>}
        </span>
      ))}
    </nav>
  );
}
