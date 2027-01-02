import { ChevronDown } from "lucide-react";
import type { ComponentPropsWithRef } from "react";
import { cn } from "../../lib/cn";

/** A native select that looks like the other controls. */
export function Select({ className, children, ...props }: ComponentPropsWithRef<"select">) {
  return (
    <span className={cn("relative inline-flex min-w-0", className)}>
      <select
        {...props}
        className={cn(
          "h-10 w-full min-w-0 appearance-none truncate rounded-md border border-line-strong bg-surface pr-9 pl-3 text-sm text-fg",
          "focus:border-accent-line focus:outline-2 focus:outline-offset-0 focus:outline-ring",
          "disabled:cursor-not-allowed disabled:opacity-60",
        )}
      >
        {children}
      </select>
      <ChevronDown aria-hidden="true" className="pointer-events-none absolute top-3 right-3 size-4 text-fg-muted" />
    </span>
  );
}
