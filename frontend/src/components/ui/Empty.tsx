import type { ReactNode } from "react";

interface EmptyProps {
  title: string;
  children?: ReactNode;
  actions?: ReactNode;
}

/** Why a list is empty, and what would fill it. */
export function Empty({ title, children, actions }: EmptyProps) {
  return (
    <div className="rounded-[3px] border border-dashed border-line-strong px-5 py-8 sm:px-8">
      <p className="font-semibold">{title}</p>
      {children && <p className="mt-1 max-w-[60ch] text-sm leading-6 text-fg-muted">{children}</p>}
      {actions && <div className="mt-4 flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}
