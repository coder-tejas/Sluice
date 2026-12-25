import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-2xs font-medium leading-4", {
  variants: {
    variant: {
      default: "border-transparent bg-primary/10 text-primary",
      secondary: "border-transparent bg-secondary text-secondary-foreground",
      outline: "border-border text-muted-foreground",
      success: "border-success/25 bg-success/10 text-success dark:text-emerald-300",
      warning: "border-warning/30 bg-warning/10 text-warning dark:text-amber-300",
      danger: "border-destructive/25 bg-destructive/10 text-destructive dark:text-red-300",
      info: "border-info/25 bg-info/10 text-info dark:text-sky-300",
    },
  },
  defaultVariants: { variant: "default" },
});

export interface BadgeProps extends React.HTMLAttributes<HTMLDivElement>, VariantProps<typeof badgeVariants> {}
export function Badge({ className, variant, ...props }: BadgeProps) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />;
}
