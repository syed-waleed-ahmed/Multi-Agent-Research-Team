import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

/** The width and the margins of a screen of the workspace. Every screen starts at the same edge. */
export function Page({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return (
    <div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-10 lg:py-9">
      <div className={cn("space-y-8", !wide && "max-w-[59rem]")}>{children}</div>
    </div>
  );
}
