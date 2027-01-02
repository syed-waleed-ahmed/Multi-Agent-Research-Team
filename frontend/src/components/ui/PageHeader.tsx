import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  /** One sentence, if the title does not say enough. */
  children?: ReactNode;
  actions?: ReactNode;
}

export function PageHeader({ title, children, actions }: PageHeaderProps) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className="text-[1.75rem] leading-tight font-extrabold tracking-[-0.02em] text-balance wrap-break-word">{title}</h1>
        {children && <p className="mt-1.5 max-w-[65ch] text-[0.9375rem] leading-6 text-pretty text-fg-muted">{children}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}
