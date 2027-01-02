import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

interface DisclosureProps {
  title: string;
  /** What is inside, in a few words, so that it need not be opened to know. */
  summary?: ReactNode;
  children: ReactNode;
  open?: boolean;
  className?: string;
}

/** Settings that most visitors leave alone, behind one line that says how they stand. */
export function Disclosure({ title, summary, children, open, className }: DisclosureProps) {
  return (
    <details open={open} className={cn("group rounded-md border border-line-strong", className)}>
      <summary className="flex cursor-pointer list-none items-start gap-2 rounded-md px-4 py-3 text-sm hover:bg-surface-muted [&::-webkit-details-marker]:hidden">
        <ChevronRight
          aria-hidden="true"
          className="mt-0.5 size-4 shrink-0 text-fg-muted transition-transform group-open:rotate-90"
        />
        <span className="min-w-0 flex-1 leading-5">
          <span className="font-semibold">{title}</span>
          {summary && <span className="text-fg-muted">: {summary}</span>}
        </span>
      </summary>
      <div className="border-t border-line px-4 py-5">{children}</div>
    </details>
  );
}
