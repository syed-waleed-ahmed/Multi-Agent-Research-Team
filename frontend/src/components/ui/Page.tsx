import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

/** The width and the margins of a screen of the workspace. */
export function Page({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return (
    <div className={cn("mx-auto space-y-8 px-4 py-6 sm:px-6 lg:px-10 lg:py-9", wide ? "max-w-7xl" : "max-w-5xl")}>
      {children}
    </div>
  );
}
